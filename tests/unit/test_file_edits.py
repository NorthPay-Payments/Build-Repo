import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from builder_agent.agent import BuilderAgent
from builder_agent.approval import ApprovalContext
from builder_agent.contracts import validate_task_envelope
from builder_agent.guardrails import GuardrailViolation
from builder_agent.llm_client import (
    CachingLLMClient,
    FileEdit,
    GeminiLLMClient,
    GenerationResponse,
    MockLLMClient,
)
from builder_agent.sandbox import LocalSandbox


def _git(repository: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _repository(path: Path) -> Path:
    path.mkdir()
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.name", "File edits test")
    _git(path, "config", "user.email", "file-edits@example.invalid")
    (path / "src/northpay").mkdir(parents=True)
    (path / "src/northpay/refunds.py").write_text(
        "def validate_refund(amount: int, original: int) -> bool:\n    return amount > 0\n",
        encoding="utf-8",
    )
    (path / "src/northpay/obsolete.py").write_text("OLD = True\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "Initial files")
    return path


@dataclass
class _FakeUsage:
    total_token_count: int | None = 42


@dataclass
class _FakeResponse:
    text: str | None
    usage_metadata: _FakeUsage | None = None


class _FakeModels:
    def __init__(self, text: str) -> None:
        self._text = text
        self.last_contents: str | None = None

    def generate_content(self, *, model: str, contents: str) -> _FakeResponse:
        del model
        self.last_contents = contents
        return _FakeResponse(text=self._text, usage_metadata=_FakeUsage(total_token_count=42))


class _FakeClient:
    def __init__(self, text: str) -> None:
        self.models = _FakeModels(text)

    def close(self) -> None:
        pass


def _task(allowed_paths: list[str] | None = None) -> dict:
    return {
        "contract_version": "0.1",
        "run_id": "run-101",
        "task_id": "t-101",
        "agent": "builder",
        "type": "implement_task",
        "inputs": {
            "ticket_id": "NP-101",
            "task_spec": {
                "id": "T2.1",
                "title": "Validate partial refunds",
                "description": "Ensure refunds cannot exceed original payment.",
                "acceptance": ["WHEN amount > original THE SYSTEM SHALL return False."],
            },
            "repo_ref": {"branch": "np-101/refunds", "base": "main"},
        },
        "constraints": {
            "max_iterations": 2,
            "no_new_dependencies": True,
            "allowed_paths": allowed_paths or ["src/northpay/"],
        },
        "budget": {"max_tokens": 10000, "max_seconds": 60},
    }


def test_gemini_client_parses_fenced_whole_file_json():
    payload = (
        "```json\n"
        + json.dumps(
            {
                "files": [
                    {
                        "path": "src/northpay/refunds.py",
                        "action": "write",
                        "content": (
                            "def validate_refund(a: int, b: int) -> bool:\n"
                            "    return 0 < a <= b\n"
                        ),
                    },
                    {"path": "src/northpay/obsolete.py", "action": "delete", "content": None},
                ]
            }
        )
        + "\n```"
    )
    fake_client = _FakeClient(payload)
    client = GeminiLLMClient(
        api_key="test-key",
        model="gemini-3.5-flash-lite",
        client=fake_client,
    )
    task = validate_task_envelope(_task())

    response = client.generate(task, 1, "")

    assert response.patch == ""
    assert response.tokens == 42
    assert response.file_edits == (
        FileEdit(
            path="src/northpay/refunds.py",
            content="def validate_refund(a: int, b: int) -> bool:\n    return 0 < a <= b\n",
            action="write",
        ),
        FileEdit(path="src/northpay/obsolete.py", content=None, action="delete"),
    )
    assert fake_client.models.last_contents is not None
    assert "Leave existing test files" in fake_client.models.last_contents
    assert "new dedicated test file under tests/" in fake_client.models.last_contents
    assert "do not return unchanged existing files" in fake_client.models.last_contents


def test_caching_llm_client_round_trips_file_edits(tmp_path):
    expected = GenerationResponse(
        patch="",
        tokens=15,
        file_edits=(FileEdit(path="src/northpay/refunds.py", content="x = 1\n", action="write"),),
    )
    inner = MockLLMClient([expected])
    cached_client = CachingLLMClient(inner, cache_dir=tmp_path / "cache")
    task = validate_task_envelope(_task())

    first = cached_client.generate(task, 1, "")
    second = cached_client.generate(task, 1, "")

    assert first == expected
    assert second == expected
    assert inner.calls == 1


def test_sandbox_apply_file_edits_and_agent_commit_generate_valid_git_diff(tmp_path):
    repo = _repository(tmp_path / "source")
    response = GenerationResponse(
        tokens=25,
        file_edits=(
            FileEdit(
                path="src/northpay/refunds.py",
                content=(
                    "def validate_refund(amount: int, original: int) -> bool:\n"
                    "    return 0 < amount <= original\n"
                ),
                action="write",
            ),
            FileEdit(path="src/northpay/obsolete.py", action="delete"),
        ),
    )
    approval = ApprovalContext(
        approved=True,
        approved_by="reviewer",
        approved_at="2026-12-10T00:00:00Z",
        plan_id="plan-1",
        approved_ticket_ids=frozenset({"NP-101"}),
    )
    agent = BuilderAgent(
        MockLLMClient([response]),
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-c", "pass"),
        approval_context=approval,
    )

    result = agent.run(validate_task_envelope(_task()))

    assert result.status == "succeeded"
    assert result.outputs.commit is not None
    patch_artifact = next(item for item in result.artifacts if item.type == "patch")
    patch_text = (repo / patch_artifact.uri).read_text(encoding="utf-8")
    assert "diff --git a/src/northpay/refunds.py b/src/northpay/refunds.py" in patch_text
    assert "+    return 0 < amount <= original" in patch_text
    assert "deleted file mode" in patch_text


def test_sandbox_apply_file_edits_blocks_out_of_scope_and_dependencies_before_write(tmp_path):
    repo = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repo,
        branch="np-101/guardrail-check",
        base="main",
        run_id="run-102",
        allowed_paths=("src/northpay/", "pyproject.toml"),
        no_new_dependencies=True,
    )

    with sandbox:
        with pytest.raises(GuardrailViolation) as path_error:
            sandbox.apply_file_edits(
                [FileEdit(path="docs/unauthorized.md", content="blocked\n", action="write")]
            )
        assert path_error.value.code == "GUARDRAIL_PATH_VIOLATION"
        assert not (sandbox.worktree / "docs/unauthorized.md").exists()

        with pytest.raises(GuardrailViolation) as dep_error:
            sandbox.apply_file_edits(
                [
                    FileEdit(
                        path="pyproject.toml",
                        content='[project]\ndependencies = ["fastpay-utils"]\n',
                        action="write",
                    )
                ]
            )
        assert dep_error.value.code == "GUARDRAIL_DEPENDENCY_VIOLATION"
        assert not (sandbox.worktree / "pyproject.toml").exists()


def test_sandbox_apply_file_edits_skips_unchanged_and_trailing_newline_echoes(tmp_path):
    repo = _repository(tmp_path / "source")
    tests_dir = repo / "tests"
    tests_dir.mkdir()
    existing_test = "def test_health() -> None:\n    assert True\n"
    (tests_dir / "test_api.py").write_text(existing_test, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "Add existing API test")

    response = GenerationResponse(
        tokens=30,
        file_edits=(
            FileEdit(
                path="tests/test_api.py",
                content=existing_test.rstrip("\n"),
                action="write",
            ),
            FileEdit(
                path="src/northpay/refunds.py",
                content=(
                    "def validate_refund(amount: int, original: int) -> bool:\n"
                    "    return 0 < amount <= original\n"
                ),
                action="write",
            ),
        ),
    )
    approval = ApprovalContext(
        approved=True,
        approved_by="reviewer",
        approved_at="2026-12-10T00:00:00Z",
        plan_id="plan-1",
        approved_ticket_ids=frozenset({"NP-101"}),
    )
    agent = BuilderAgent(
        MockLLMClient([response]),
        repo_path=repo,
        lint_command=(sys.executable, "-c", "pass"),
        test_command=(sys.executable, "-c", "pass"),
        approval_context=approval,
    )

    result = agent.run(validate_task_envelope(_task(allowed_paths=["src/northpay/", "tests/"])))

    assert result.status == "succeeded"
    patch_artifact = next(item for item in result.artifacts if item.type == "patch")
    patch_text = (repo / patch_artifact.uri).read_text(encoding="utf-8")
    assert "diff --git a/src/northpay/refunds.py b/src/northpay/refunds.py" in patch_text
    assert "tests/test_api.py" not in patch_text
