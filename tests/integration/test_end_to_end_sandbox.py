import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from builder_agent.agent import BuilderAgent
from builder_agent.approval import ApprovalContext
from builder_agent.contracts import validate_result_envelope, validate_task_envelope
from builder_agent.llm_client import FileEdit, GenerationResponse, MockLLMClient


def _git(repository: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _create_northpay_repo(repo_path: Path) -> Path:
    repo_path.mkdir(parents=True, exist_ok=True)
    _git(repo_path, "init", "-b", "main")
    _git(repo_path, "config", "user.name", "NorthPay Test")
    _git(repo_path, "config", "user.email", "northpay-test@example.invalid")

    (repo_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npythonpath = ["src"]\ntestpaths = ["tests"]\n',
        encoding="utf-8",
    )
    package_dir = repo_path / "src" / "northpay"
    package_dir.mkdir(parents=True, exist_ok=True)
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    (package_dir / "payments.py").write_text(
        "def get_captured_amount(payment_id: str) -> int:\n    return 1000\n",
        encoding="utf-8",
    )
    (package_dir / "refunds.py").write_text(
        "def process_refund(amount: int, captured_amount: int) -> tuple[bool, int]:\n"
        "    if amount <= 0:\n"
        "        return False, 400\n"
        "    return True, 201\n",
        encoding="utf-8",
    )

    tests_dir = repo_path / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / "test_api.py").write_text(
        "from northpay.refunds import process_refund\n\n\n"
        "def test_rejects_non_positive_refund() -> None:\n"
        "    assert process_refund(0, 1000) == (False, 400)\n",
        encoding="utf-8",
    )

    _git(repo_path, "add", ".")
    _git(repo_path, "commit", "-m", "Initial NorthPay starter repository")
    return repo_path


def _approval_context(ticket_id: str = "NP-101") -> ApprovalContext:
    return ApprovalContext(
        approved=True,
        approved_by="gate1-reviewer",
        approved_at="2026-12-10T00:00:00Z",
        plan_id=f"plan-{ticket_id.lower()}",
        approved_ticket_ids=frozenset({ticket_id}),
    )


def _task_envelope(
    *,
    run_id: str = "run-0101",
    task_id: str = "t-001",
    branch: str = "np-101/partial-refunds",
    allowed_paths: list[str] | None = None,
    max_iterations: int = 2,
) -> dict[str, object]:
    envelope: dict[str, object] = {
        "contract_version": "0.1",
        "run_id": run_id,
        "task_id": task_id,
        "agent": "builder",
        "type": "implement_task",
        "inputs": {
            "ticket_id": "NP-101",
            "task_spec": {
                "id": "T2.1",
                "title": "Enforce captured balance limit on partial refunds",
                "description": (
                    "Update process_refund in src/northpay/refunds.py to return (False, 422) "
                    "when amount exceeds captured_amount, and add unit tests in "
                    "tests/test_refunds.py."
                ),
                "acceptance": [
                    "WHEN refund amount exceeds captured_amount THE SYSTEM SHALL return 422.",
                    "Existing tests MUST remain untouched and passing.",
                ],
            },
            "repo_ref": {
                "branch": branch,
                "base": "main",
            },
        },
        "constraints": {
            "max_iterations": max_iterations,
            "no_new_dependencies": True,
            "allowed_paths": allowed_paths or ["src/northpay/refunds.py", "tests/test_refunds.py"],
        },
        "budget": {
            "max_tokens": 50000,
            "max_seconds": 120,
        },
    }
    if allowed_paths == ["src/northpay/refunds.py"]:
        spec = envelope["inputs"]["task_spec"]
        spec["description"] = (
            "Update process_refund in src/northpay/refunds.py to reject a refund "
            "that exceeds captured_amount. Do not modify other files."
        )
        spec["acceptance"] = [
            "Reject refund amounts exceeding captured_amount; change only the assigned file."
        ]
    validate_task_envelope(envelope)
    return envelope


def _serialize_result(result: object) -> dict[str, object]:
    if hasattr(result, "to_dict"):
        return result.to_dict()
    return asdict(result)


def test_end_to_end_np101_partial_refund_on_fresh_clone(tmp_path: Path) -> None:
    repo = _create_northpay_repo(tmp_path / "northpay-starter")
    initial_main_sha = _git(repo, "rev-parse", "main")

    response = GenerationResponse(
        patch="",
        file_edits=(
            FileEdit(
                path="src/northpay/refunds.py",
                action="write",
                content=(
                    "def process_refund(amount: int, captured_amount: int) -> tuple[bool, int]:\n"
                    "    if amount <= 0:\n"
                    "        return False, 400\n"
                    "    if amount > captured_amount:\n"
                    "        return False, 422\n"
                    "    return True, 201\n"
                ),
            ),
            FileEdit(
                path="tests/test_refunds.py",
                action="write",
                content=(
                    "from northpay.refunds import process_refund\n\n\n"
                    "def test_rejects_refund_exceeding_captured_amount() -> None:\n"
                    "    assert process_refund(1500, 1000) == (False, 422)\n\n\n"
                    "def test_accepts_valid_partial_refund() -> None:\n"
                    "    assert process_refund(400, 1000) == (True, 201)\n"
                ),
            ),
        ),
        tokens=1250,
    )

    agent = BuilderAgent(
        MockLLMClient([response]),
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        format_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"),
        approval_context=_approval_context("NP-101"),
    )
    result = agent.run(_task_envelope())
    payload = _serialize_result(result)
    validate_result_envelope(payload)

    assert result.status == "succeeded", result.errors
    assert result.outputs.branch == "np-101/partial-refunds"
    assert result.outputs.commit is not None
    assert len(result.outputs.commit) == 40
    assert result.errors == []

    # Source repository main branch and working tree must remain completely untouched.
    assert _git(repo, "rev-parse", "main") == initial_main_sha
    assert _git(repo, "status", "--porcelain", "--", ":!sandbox_runs") == ""

    artifacts_by_type = {artifact.type: artifact.uri for artifact in result.artifacts}
    expected_types = {
        "patch",
        "git_bundle",
        "context_report",
        "check_report",
        "implementation_report",
        "audit_report",
        "audit_report_markdown",
    }
    assert expected_types.issubset(artifacts_by_type.keys())

    for uri in artifacts_by_type.values():
        artifact_path = Path(uri) if Path(uri).is_absolute() else repo / uri
        assert artifact_path.is_file(), f"Missing artifact file: {artifact_path}"

    patch_uri = artifacts_by_type["patch"]
    patch_path = Path(patch_uri) if Path(patch_uri).is_absolute() else repo / patch_uri
    patch_text = patch_path.read_text(encoding="utf-8")
    assert "src/northpay/refunds.py" in patch_text
    assert "tests/test_refunds.py" in patch_text
    assert "tests/test_api.py" not in patch_text

    bundle_uri = artifacts_by_type["git_bundle"]
    bundle_path = Path(bundle_uri) if Path(bundle_uri).is_absolute() else repo / bundle_uri
    _git(repo, "bundle", "verify", str(bundle_path))


def test_end_to_end_blocks_out_of_scope_edit_and_emits_audit_artifacts(
    tmp_path: Path,
) -> None:
    repo = _create_northpay_repo(tmp_path / "northpay-scope")

    out_of_scope_response = GenerationResponse(
        patch="",
        file_edits=(
            FileEdit(
                path="src/northpay/payments.py",
                action="write",
                content="def get_captured_amount(payment_id: str) -> int:\n    return 0\n",
            ),
        ),
        tokens=400,
    )

    agent = BuilderAgent(
        MockLLMClient([out_of_scope_response]),
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        format_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"),
        approval_context=_approval_context("NP-101"),
    )
    result = agent.run(
        _task_envelope(
            run_id="run-0102",
            task_id="t-002",
            branch="np-101/scope-check",
            allowed_paths=["src/northpay/refunds.py"],
        )
    )
    validate_result_envelope(_serialize_result(result))

    assert result.status == "blocked_by_guardrail"
    assert result.outputs.commit is None
    assert any("GUARDRAIL_PATH_VIOLATION" in err for err in result.errors)

    artifacts_by_type = {artifact.type: artifact.uri for artifact in result.artifacts}
    assert "audit_report" in artifacts_by_type
    assert "audit_report_markdown" in artifacts_by_type


def test_end_to_end_stops_cleanly_at_iteration_cap_when_tests_remain_red(
    tmp_path: Path,
) -> None:
    repo = _create_northpay_repo(tmp_path / "northpay-failing")

    buggy_response = GenerationResponse(
        patch="",
        file_edits=(
            FileEdit(
                path="src/northpay/refunds.py",
                action="write",
                content=(
                    "def process_refund(amount: int, captured_amount: int) -> tuple[bool, int]:\n"
                    "    if amount <= 0:\n"
                    "        return False, 400\n"
                    "    return True, 201\n"
                ),
            ),
            FileEdit(
                path="tests/test_refunds.py",
                action="write",
                content=(
                    "from northpay.refunds import process_refund\n\n\n"
                    "def test_rejects_refund_exceeding_captured_amount() -> None:\n"
                    "    assert process_refund(1500, 1000) == (False, 422)\n"
                ),
            ),
        ),
        tokens=500,
    )

    agent = BuilderAgent(
        MockLLMClient([buggy_response, buggy_response]),
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        format_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"),
        approval_context=_approval_context("NP-101"),
    )
    result = agent.run(
        _task_envelope(
            run_id="run-0103",
            task_id="t-003",
            branch="np-101/failing-repair",
            max_iterations=1,
        )
    )
    validate_result_envelope(_serialize_result(result))

    assert result.status == "failed", result.errors
    assert result.outputs.commit is None
    assert result.metrics.iterations == 1

    artifacts_by_type = {artifact.type: artifact.uri for artifact in result.artifacts}
    assert "audit_report" in artifacts_by_type
