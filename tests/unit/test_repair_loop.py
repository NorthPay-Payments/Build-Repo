import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from builder_agent.agent import BuilderAgent
from builder_agent.approval import ApprovalContext
from builder_agent.contracts import serialize_result, validate_task_envelope
from builder_agent.llm_client import GenerationResponse, MockLLMClient
from builder_agent.sandbox import LocalSandbox

ROOT = Path(__file__).resolve().parents[2]
TASK_TEMPLATE = json.loads((ROOT / "fixtures/mock_inputs/np-101-task.json").read_text())
FIXING_PATCH = """\
diff --git a/src/northpay/refunds.py b/src/northpay/refunds.py
index 5ecf2d4..23aef0c 100644
--- a/src/northpay/refunds.py
+++ b/src/northpay/refunds.py
@@ -1,2 +1,2 @@
 def validate_refund(amount, original_amount):
-    return 0 < amount < original_amount
+    return 0 < amount <= original_amount
"""
WEAKENING_TEST_PATCH = """\
diff --git a/tests/test_refunds.py b/tests/test_refunds.py
--- a/tests/test_refunds.py
+++ b/tests/test_refunds.py
@@ -9 +9 @@
-    assert validate_refund(100, 100)
+    assert True
"""


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _repository(tmp_path: Path) -> Path:
    repo = tmp_path / "payments"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.invalid")
    source = repo / "src/northpay/refunds.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def validate_refund(amount, original_amount):\n    return 0 < amount < original_amount\n"
    )
    test_file = repo / "tests/test_refunds.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "import sys\n"
        "sys.path.insert(0, 'src')\n"
        "from northpay.refunds import validate_refund\n"
        "\n"
        "def test_refund_boundaries():\n"
        "    assert not validate_refund(0, 100)\n"
        "    assert not validate_refund(-1, 100)\n"
        "    assert not validate_refund(101, 100)\n"
        "    assert validate_refund(100, 100)\n"
    )
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    _git(repo, "add", ".")
    _git(
        repo,
        "commit",
        "-m",
        "Add initial refund implementation\n\nCo-authored-by: copilot-swe-agent[bot] "
        "<198982749+Copilot@users.noreply.github.com>",
    )
    return repo


def _task(max_iterations: int = 3) -> dict:
    payload = json.loads(json.dumps(TASK_TEMPLATE))
    payload["constraints"]["max_iterations"] = max_iterations
    return payload


def _approval(
    approved: bool = True,
    approved_ticket_ids: frozenset[str] = frozenset({"NP-101"}),
) -> ApprovalContext:
    return ApprovalContext(
        approved=approved,
        approved_by="test-reviewer",
        approved_at="2026-03-01T14:30:00Z",
        plan_id="plan-np-101-v1",
        approved_ticket_ids=approved_ticket_ids,
    )


def _audit_report(repo: Path, result):
    artifact = next(item for item in result.artifacts if item.type == "audit_report")
    markdown_artifact = next(
        item for item in result.artifacts if item.type == "audit_report_markdown"
    )
    return (
        json.loads((repo / artifact.uri).read_text(encoding="utf-8")),
        (repo / markdown_artifact.uri).read_text(encoding="utf-8"),
    )


def test_agent_repairs_failing_tests_and_succeeds(tmp_path, monkeypatch):
    repo = _repository(tmp_path)
    commit_messages = []
    original_commit = LocalSandbox.commit

    def record_commit_message(sandbox, message, **kwargs):
        commit_messages.append(message)
        return original_commit(sandbox, message, **kwargs)

    monkeypatch.setattr(LocalSandbox, "commit", record_commit_message)
    client = MockLLMClient(
        [
            GenerationResponse(patch="", tokens=2),
            GenerationResponse(patch=FIXING_PATCH, tokens=3),
        ]
    )
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-m", "pytest", "-q"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task()))

    assert result.status == "succeeded"
    assert result.metrics.iterations == 1
    assert client.calls == 2
    assert result.outputs.branch == _task()["inputs"]["repo_ref"]["branch"]
    assert result.outputs.commit is not None
    assert len(result.outputs.commit) >= 40
    assert commit_messages == [f"Implement {_task()['task_id']}: NP-101"]
    assert "1 file(s) changed" in result.outputs.summary
    assert "src/northpay/refunds.py" in result.outputs.summary
    patch_artifact = next(artifact for artifact in result.artifacts if artifact.type == "patch")
    patch = (repo / patch_artifact.uri).read_text()
    assert "+    return 0 < amount <= original_amount" in patch
    bundle_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "git_bundle"
    )
    bundle = subprocess.run(
        ["git", "bundle", "list-heads", str(repo / bundle_artifact.uri)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert f"{result.outputs.commit} refs/heads/{result.outputs.branch}" in bundle.stdout
    implementation_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    implementation_report = json.loads((repo / implementation_report_artifact.uri).read_text())
    assert implementation_report["task_id"] == _task()["task_id"]
    assert implementation_report["branch"] == result.outputs.branch
    assert implementation_report["commit"] == result.outputs.commit
    assert implementation_report["commit_message"] == commit_messages[0]
    assert implementation_report["assumptions_requiring_review"] == result.outputs.assumptions
    assert implementation_report["diff_summary"] == (
        "1 file(s) changed, 1 insertion(s)(+), 1 deletion(s)(-); "
        "changed: src/northpay/refunds.py"
    )
    assert implementation_report["validated_diff"]["modified"] == ["src/northpay/refunds.py"]
    assert implementation_report["validated_diff"]["total_files_changed"] == 1
    audit, audit_markdown = _audit_report(repo, result)
    assert audit["task_id"] == _task()["task_id"]
    assert audit["run_id"] == _task()["run_id"]
    assert audit["ticket_id"] == "NP-101"
    assert audit["task_branch"] == result.outputs.branch
    assert audit["base_branch"] == "main"
    assert audit["commit_hashes"] == [result.outputs.commit]
    assert audit["modified_files"]["modified"] == ["src/northpay/refunds.py"]
    assert "src/northpay/refunds.py" in audit["change_summary"]["diff_summary"]
    assert audit["linting_status"] == "Executed"
    assert any(item["passed"] for item in audit["lint_results"])
    assert audit["unit_test_status"] == "Executed"
    assert any(item["passed"] for item in audit["unit_test_results"])
    assert audit["repair_attempt_count"] == 1
    assert audit["repair_attempts"][1]["type"] == "repair"
    assert audit["assumptions"] == result.outputs.assumptions
    assert audit["scope_violations"] == []
    assert audit["final_execution_status"] == "succeeded"
    assert "Final execution status" in audit_markdown
    assert json.loads(serialize_result(result))["status"] == "succeeded"
    assert [(check["phase"], check["iteration"]) for check in implementation_report["checks"]] == [
        ("baseline", 0),
        ("baseline", 0),
        ("implementation", 1),
        ("implementation", 1),
        ("implementation", 2),
        ("implementation", 2),
    ]
    assert [item["classification"] for item in implementation_report["failure_analysis"]] == [
        "pre_existing_task_related",
        "resolved_baseline_failure",
    ]
    assert [
        (attempt["type"], attempt["repair_attempt"], attempt["outcome"])
        for attempt in implementation_report["attempts"]
    ] == [
        ("initial_implementation", 0, "checks_failed"),
        ("repair", 1, "succeeded"),
    ]
    assert len(implementation_report["failed_checks"]) == 2
    assert implementation_report["modified_files"] == [
        {"path": "src/northpay/refunds.py", "insertions": 1, "deletions": 1}
    ]
    check_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "check_report"
    )
    check_report = json.loads((repo / check_report_artifact.uri).read_text())
    assert any(not check["passed"] and check["iteration"] == 1 for check in check_report)
    assert any(check["phase"] == "baseline" for check in check_report)
    assert all(
        check["passed"] and check["exit_code"] == 0
        for check in check_report
        if check["iteration"] == 2
    )
    assert {
        (check["attempt_type"], check["repair_attempt"])
        for check in check_report
        if check["phase"] == "implementation"
    } == {("initial_implementation", 0), ("repair", 1)}
    assert all("command" in check and "output" in check for check in check_report)


def test_agent_stops_after_three_repair_attempts(tmp_path):
    repo = _repository(tmp_path)
    client = MockLLMClient([GenerationResponse(patch="", tokens=1) for _ in range(4)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-m", "pytest", "-q"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task(max_iterations=3)))

    assert result.status == "failed"
    assert result.metrics.iterations == 3
    assert client.calls == 4
    assert result.outputs.commit is None
    assert "repair limit" in result.outputs.summary
    assert "Repairs attempted: 3" in result.outputs.summary
    assert "Unresolved checks:" in result.outputs.summary
    assert "Failed check:" in result.errors[0]
    assert "tests/test_refunds.py::test_refund_boundaries" in result.errors[0]
    assert "AssertionError" in result.errors[0]
    report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    report = json.loads((repo / report_artifact.uri).read_text())
    assert report["status"] == "failed"
    assert [attempt["repair_attempt"] for attempt in report["attempts"]] == [0, 1, 2, 3]
    assert [attempt["type"] for attempt in report["attempts"]] == [
        "initial_implementation",
        "repair",
        "repair",
        "repair",
    ]
    assert report["attempts"][-1]["outcome"] == "repair_limit_reached"
    assert len(report["attempt_summary"]) == 4
    assert len(report["unresolved_checks"]) == 1
    assert report["unresolved_checks"][0]["phase"] == "implementation"
    assert len(report["unresolved_problems"]) == 1
    assert report["unresolved_problems"][0]["classification"] == ("pre_existing_task_related")
    assert "test_refund_boundaries" in report["unresolved_problems"][0]["root_cause"]
    audit, _ = _audit_report(repo, result)
    assert audit["commit_hashes"] == []
    assert audit["repair_attempt_count"] == 3
    assert audit["max_iterations"] == 3
    assert len(audit["repair_attempts"]) == 4
    assert any(not item["passed"] for item in audit["unit_test_results"])
    assert audit["unresolved_issues"]
    assert audit["final_execution_status"] == "failed"


def test_agent_rejects_prevalidated_task_with_more_than_three_repairs(tmp_path):
    repo = _repository(tmp_path)
    task = validate_task_envelope(_task())
    task = replace(
        task,
        constraints=replace(task.constraints, max_iterations=4),
    )
    client = MockLLMClient([GenerationResponse(patch=FIXING_PATCH, tokens=1)])
    agent = BuilderAgent(client, repo_path=repo, approval_context=_approval())

    result = agent.run(task)

    assert result.status == "blocked_by_guardrail"
    assert "integer from 0 to 3" in "\n".join(result.errors)
    assert client.calls == 0


def test_zero_repair_limit_still_allows_initial_implementation(tmp_path):
    repo = _repository(tmp_path)
    client = MockLLMClient([GenerationResponse(patch=FIXING_PATCH, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-m", "pytest", "-q"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task(max_iterations=0)))

    assert result.status == "succeeded"
    assert client.calls == 1
    assert result.metrics.iterations == 0


def test_agent_turns_budget_breach_into_guardrail_status(tmp_path):
    repo = _repository(tmp_path)
    payload = _task()
    payload["budget"]["max_tokens"] = 1
    client = MockLLMClient([GenerationResponse(patch="", tokens=2)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-m", "pytest", "-q"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(payload))

    assert result.status == "blocked_by_guardrail"
    assert client.calls == 1
    assert result.metrics.iterations == 0


def test_agent_reports_missing_development_tool(tmp_path):
    repo = _repository(tmp_path)
    client = MockLLMClient([GenerationResponse(patch="", tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=("missing-linter-command",),
        test_command=(sys.executable, "-c", "pass"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task()))

    assert result.status == "failed"
    assert "required project development tool is unavailable" in result.outputs.summary.lower()
    assert "missing-linter-command" in "\n".join(result.errors)
    assert "(exit 127)" in "\n".join(result.errors)
    assert client.calls == 0
    check_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "check_report"
    )
    check_report = json.loads((repo / check_report_artifact.uri).read_text())
    implementation_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    implementation_report = json.loads((repo / implementation_report_artifact.uri).read_text())
    assert check_report[0]["tool_unavailable"]
    assert check_report[0]["phase"] == "baseline"
    assert implementation_report["status"] == "failed"
    assert implementation_report["failed_checks"][0]["tool_unavailable"]


def test_agent_reports_failed_unit_tests_without_claiming_success(tmp_path):
    repo = _repository(tmp_path)
    client = MockLLMClient([GenerationResponse(patch=FIXING_PATCH, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(
            sys.executable,
            "-c",
            "print('unit failure output'); raise SystemExit(1)",
        ),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task(max_iterations=0)))

    assert result.status == "failed"
    assert result.outputs.commit is None
    assert "unit failure output" in "\n".join(result.errors)
    check_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "check_report"
    )
    check_report = json.loads((repo / check_report_artifact.uri).read_text())
    failed_test = next(
        check
        for check in check_report
        if not check["passed"] and check["phase"] == "implementation"
    )
    assert failed_test["command"][1:3] == [
        "-c",
        "print('unit failure output'); raise SystemExit(1)",
    ]
    assert "unit failure output" in failed_test["output"]
    implementation_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    implementation_report = json.loads((repo / implementation_report_artifact.uri).read_text())
    assert implementation_report["status"] == "failed"
    assert implementation_report["checks"] == check_report
    assert len(implementation_report["failed_checks"]) == 2
    assert implementation_report["failure_analysis"][-1]["classification"] == (
        "pre_existing_unrelated"
    )
    assert client.calls == 1


def test_agent_identifies_check_failure_introduced_by_implementation(tmp_path):
    repo = _repository(tmp_path)
    client = MockLLMClient([GenerationResponse(patch=FIXING_PATCH, tokens=1)])
    test_script = (
        "from pathlib import Path;"
        "source=Path('src/northpay/refunds.py').read_text();"
        "assert 'return 0 < amount < original_amount' in source"
    )
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-c", test_script),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task(max_iterations=0)))

    assert result.status == "failed"
    assert result.outputs.commit is None
    assert client.calls == 1
    implementation_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    implementation_report = json.loads((repo / implementation_report_artifact.uri).read_text())
    analysis = implementation_report["failure_analysis"][-1]
    assert analysis["classification"] == "likely_implementation_related"
    assert analysis["confidence"] == "moderate"
    assert "AssertionError" in analysis["root_cause"]


def test_agent_blocks_weakening_existing_tests(tmp_path):
    repo = _repository(tmp_path)
    client = MockLLMClient([GenerationResponse(patch=WEAKENING_TEST_PATCH, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-m", "pytest", "-q"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task()))

    assert result.status == "blocked_by_guardrail"
    assert "explicit test changes" in "\n".join(result.errors)
    assert client.calls == 1
    check_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "check_report"
    )
    check_report = json.loads((repo / check_report_artifact.uri).read_text())
    assert all(check["phase"] == "baseline" for check in check_report)
    implementation_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    implementation_report = json.loads((repo / implementation_report_artifact.uri).read_text())
    assert implementation_report["attempts"][-1]["outcome"] == "blocked_by_guardrail"


def test_agent_blocks_disallowed_patch_before_applying_or_committing(tmp_path):
    repo = _repository(tmp_path)
    original_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    payload = _task()
    unauthorized_patch = (
        "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/.github/workflows/ci.yml\n"
        "@@ -0,0 +1 @@\n"
        "+unauthorized\n"
    )

    class ScopeMutatingMock(MockLLMClient):
        def generate(self, task, iteration, previous_output):
            task.constraints.allowed_paths.append(".github/workflows/")
            return super().generate(task, iteration, previous_output)

    client = ScopeMutatingMock([GenerationResponse(patch=unauthorized_patch, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-c", "pass"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(payload))

    assert result.status == "blocked_by_guardrail"
    assert result.outputs.branch is None
    assert result.outputs.commit is None
    assert client.calls == 1
    error = json.loads(result.errors[0])
    assert error["code"] == "GUARDRAIL_PATH_VIOLATION"
    assert ".github/workflows/ci.yml" in error["unauthorized_paths"]
    assert error["allowed_paths"] == ["src/northpay/", "tests/"]
    assert not (repo / ".github/workflows/ci.yml").exists()
    current_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert current_commit == original_commit
    report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    report = json.loads((repo / report_artifact.uri).read_text())
    assert report["attempts"][-1]["guardrail"]["unauthorized_paths"] == [".github/workflows/ci.yml"]
    audit, _ = _audit_report(repo, result)
    assert audit["commit_hashes"] == []
    assert audit["final_execution_status"] == "blocked_by_guardrail"
    assert any(
        violation["code"] == "GUARDRAIL_PATH_VIOLATION"
        and violation["offending_paths"] == [".github/workflows/ci.yml"]
        for violation in audit["scope_violations"]
    )


def test_agent_rechecks_side_effect_paths_before_commit(tmp_path, monkeypatch):
    repo = _repository(tmp_path)
    original_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    original_run_checks = LocalSandbox.run_checks
    calls = 0

    def create_unauthorized_side_effect(sandbox):
        nonlocal calls
        calls += 1
        results = original_run_checks(sandbox)
        if calls == 2:
            side_effect = sandbox.worktree / "docs/side-effect.md"
            side_effect.parent.mkdir()
            side_effect.write_text("not authorized\n", encoding="utf-8")
        return results

    monkeypatch.setattr(LocalSandbox, "run_checks", create_unauthorized_side_effect)
    client = MockLLMClient([GenerationResponse(patch=FIXING_PATCH, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-c", "pass"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task()))

    assert result.status == "blocked_by_guardrail"
    assert result.outputs.branch is None
    assert result.outputs.commit is None
    error = json.loads(result.errors[0])
    assert error["code"] == "GUARDRAIL_PATH_VIOLATION"
    assert error["unauthorized_paths"] == ["docs/side-effect.md"]
    current_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert current_commit == original_commit
    assert not (repo / "docs/side-effect.md").exists()


def test_agent_blocks_unplanned_side_effect_inside_allowed_path(tmp_path, monkeypatch):
    repo = _repository(tmp_path)
    original_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    original_run_checks = LocalSandbox.run_checks
    calls = 0

    def create_unplanned_allowed_side_effect(sandbox):
        nonlocal calls
        calls += 1
        results = original_run_checks(sandbox)
        if calls == 2:
            side_effect = sandbox.worktree / "src/northpay/stray.py"
            side_effect.write_text("unplanned = True\n", encoding="utf-8")
        return results

    monkeypatch.setattr(LocalSandbox, "run_checks", create_unplanned_allowed_side_effect)
    client = MockLLMClient([GenerationResponse(patch=FIXING_PATCH, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-c", "pass"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task()))

    assert result.status == "blocked_by_guardrail"
    assert result.outputs.branch is None
    assert result.outputs.commit is None
    error = json.loads(result.errors[0])
    assert error["code"] == "GUARDRAIL_UNRELATED_CHANGE"
    assert error["unauthorized_paths"] == ["src/northpay/stray.py"]
    current_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert current_commit == original_commit


def test_agent_blocks_allowed_path_dependency_addition_before_commit(tmp_path):
    repo = _repository(tmp_path)
    original_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    payload = _task()
    payload["constraints"]["allowed_paths"] = ["src/northpay/", "pyproject.toml"]
    dependency_patch = (
        "diff --git a/pyproject.toml b/pyproject.toml\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/pyproject.toml\n"
        "@@ -0,0 +1,3 @@\n"
        "+[project]\n"
        '+name = "sample"\n'
        '+dependencies = ["fastpay-utils"]\n'
    )
    client = MockLLMClient([GenerationResponse(patch=dependency_patch, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-c", "pass"),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(payload))

    assert result.status == "blocked_by_guardrail"
    assert result.outputs.branch is None
    assert result.outputs.commit is None
    error = json.loads(result.errors[0])
    assert error["code"] == "GUARDRAIL_DEPENDENCY_VIOLATION"
    assert error["paths"] == ["pyproject.toml"]
    assert error["dependency_changes"][0]["package"] == "fastpay-utils"
    assert not (repo / "pyproject.toml").exists()
    current_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert current_commit == original_commit


def test_agent_does_not_retry_for_unrelated_existing_failure(tmp_path):
    repo = _repository(tmp_path)
    client = MockLLMClient([GenerationResponse(patch=FIXING_PATCH, tokens=1)])
    agent = BuilderAgent(
        client,
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(
            sys.executable,
            "-c",
            "print('legacy failure in tests/test_legacy.py'); raise SystemExit(1)",
        ),
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(_task()))

    assert result.status == "failed"
    assert client.calls == 1
    assert "no unrelated fixes were attempted" in result.outputs.summary
    implementation_report_artifact = next(
        artifact for artifact in result.artifacts if artifact.type == "implementation_report"
    )
    implementation_report = json.loads((repo / implementation_report_artifact.uri).read_text())
    assert implementation_report["failure_analysis"][-1]["classification"] == (
        "pre_existing_unrelated"
    )


def test_agent_rejects_missing_or_denied_approval_before_generation(tmp_path):
    repo = _repository(tmp_path)
    task = validate_task_envelope(_task())
    client = MockLLMClient()

    missing_approval = BuilderAgent(client, repo_path=repo).run(task)
    denied_approval = BuilderAgent(
        client,
        repo_path=repo,
        approval_context=_approval(approved=False),
    ).run(task)

    assert missing_approval.status == "blocked_by_guardrail"
    assert denied_approval.status == "blocked_by_guardrail"
    assert client.calls == 0


def test_agent_rejects_ticket_outside_approved_scope(tmp_path):
    repo = _repository(tmp_path)
    payload = _task()
    payload["inputs"]["ticket_id"] = "NP-999"
    client = MockLLMClient()
    agent = BuilderAgent(
        client,
        repo_path=repo,
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(payload))

    assert result.status == "blocked_by_guardrail"
    assert "not included in the approved plan" in result.errors[0]
    assert client.calls == 0


def test_agent_reports_context_conflict_before_generation(tmp_path):
    repo = _repository(tmp_path)
    payload = _task()
    payload["inputs"]["task_spec"]["description"] = (
        "Fix the existing implementation in `src/northpay/refunds.py`."
    )
    payload["constraints"]["allowed_paths"] = ["tests/"]
    client = MockLLMClient()
    agent = BuilderAgent(
        client,
        repo_path=repo,
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(payload))

    assert result.status == "needs_clarification"
    assert "outside the allowed_paths" in result.errors[0]
    assert client.calls == 0
    context_report = next(
        artifact for artifact in result.artifacts if artifact.type == "context_report"
    )
    report = json.loads((repo / context_report.uri).read_text(encoding="utf-8"))
    assert "src/northpay/refunds.py" in {item["path"] for item in report["relevant_files"]}
    audit, _ = _audit_report(repo, result)
    assert audit["commit_hashes"] == []
    assert audit["final_execution_status"] == "needs_clarification"
    assert audit["unresolved_issues"]


def test_agent_reports_missing_referenced_file_before_generation(tmp_path):
    repo = _repository(tmp_path)
    payload = _task()
    payload["inputs"]["task_spec"]["description"] = (
        "Modify the existing implementation in `src/northpay/missing.py`."
    )
    client = MockLLMClient()
    agent = BuilderAgent(
        client,
        repo_path=repo,
        approval_context=_approval(),
    )

    result = agent.run(validate_task_envelope(payload))

    assert result.status == "needs_clarification"
    assert "src/northpay/missing.py" in result.errors[0]
    assert client.calls == 0


@pytest.mark.parametrize(
    "incomplete_field", ["description", "allowed_paths", "missing_allowed_paths"]
)
def test_agent_rejects_incomplete_task_before_generation(tmp_path, incomplete_field):
    repo = _repository(tmp_path)
    payload = _task()
    if incomplete_field == "description":
        payload["inputs"]["task_spec"].pop("description")
    elif incomplete_field == "allowed_paths":
        payload["constraints"]["allowed_paths"] = []
    else:
        payload["constraints"].pop("allowed_paths")
    client = MockLLMClient()
    agent = BuilderAgent(
        client,
        repo_path=repo,
        approval_context=_approval(),
    )

    result = agent.run(payload)

    if incomplete_field != "description":
        assert result.status == "blocked_by_guardrail"
        assert json.loads(result.errors[0])["code"] == "GUARDRAIL_PATH_VIOLATION"
    else:
        assert result.status == "failed"
        assert "Invalid task-envelope-v0.1.json" in result.errors[0]
    assert client.calls == 0
