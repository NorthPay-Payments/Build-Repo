import subprocess
import sys
from pathlib import Path

import pytest

from builder_agent.sandbox import LocalSandbox


def _repository(path: Path) -> Path:
    path.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.name", "Sandbox test"],
        cwd=path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "sandbox-test@example.invalid"],
        cwd=path,
        check=True,
        capture_output=True,
    )
    (path / "source.py").write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=path, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=path,
        check=True,
        capture_output=True,
    )
    return path


def test_sandbox_scrubs_credentials_removes_remote_and_cleans_up(tmp_path, monkeypatch):
    repository = _repository(tmp_path / "source")
    original_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "production-secret")
    monkeypatch.setenv("PAYMENT_API_KEY", "production-payment-key")
    command = (
        sys.executable,
        "-c",
        "import os; print(os.getenv('AWS_SECRET_ACCESS_KEY', '')); "
        "print(os.getenv('PAYMENT_API_KEY', '')); print(os.environ['HOME'])",
    )
    sandbox = LocalSandbox(
        repository,
        branch="feature/isolated-work",
        base="main",
        run_id="run-1",
        lint_command=command,
        test_command=(sys.executable, "-c", "pass"),
    )

    with sandbox:
        worktree = sandbox.worktree
        assert worktree is not None
        result = sandbox.run_checks()[0]
        assert result.passed
        assert "production-secret" not in result.output
        assert "production-payment-key" not in result.output
        assert str(worktree.parent / "home") in result.output
        assert sandbox._git("remote") == ""
        (worktree / "source.py").write_text("value = 2\n", encoding="utf-8")
        current_branch = sandbox._git("branch", "--show-current").strip()
        assert current_branch == "feature/isolated-work"
        assert (
            sandbox._git(
                "for-each-ref",
                "--format=%(upstream)",
                "refs/heads/feature/isolated-work",
            ).strip()
            == ""
        )
        commit_hash = sandbox.commit("Implement isolated task")
        assert len(commit_hash) >= 40
        assert sandbox._git("branch", "--show-current").strip() == "feature/isolated-work"
        assert sandbox._git("rev-parse", "HEAD").strip() == commit_hash

    assert sandbox.worktree is None
    assert worktree is not None and not worktree.exists()
    current_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert current_commit == original_commit
    assert (repository / "source.py").read_text(encoding="utf-8") == "value = 1\n"


def test_sandbox_checks_out_existing_task_branch(tmp_path):
    repository = _repository(tmp_path / "source")
    task_branch = "feature/existing-task"
    subprocess.run(
        ["git", "checkout", "-b", task_branch],
        cwd=repository,
        check=True,
        capture_output=True,
    )
    (repository / "existing.py").write_text("existing = True\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repository, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "Create existing task branch"],
        cwd=repository,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "checkout", "main"],
        cwd=repository,
        check=True,
        capture_output=True,
    )
    sandbox = LocalSandbox(repository, branch=task_branch, base="main", run_id="run-1")

    with sandbox:
        assert sandbox._git("branch", "--show-current").strip() == task_branch
        assert (
            sandbox._git(
                "for-each-ref", "--format=%(upstream)", f"refs/heads/{task_branch}"
            ).strip()
            == ""
        )
        assert (sandbox.worktree / "existing.py").read_text(encoding="utf-8") == "existing = True\n"
        (sandbox.worktree / "new.py").write_text("new = True\n", encoding="utf-8")
        commit_hash = sandbox.commit("Continue existing task")
        assert len(commit_hash) >= 40
        assert sandbox._git("branch", "--show-current").strip() == task_branch


def test_sandbox_rejects_default_branch(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(repository, branch="main", base="main", run_id="run-1")

    with pytest.raises(RuntimeError, match="protected"):
        sandbox.__enter__()


def test_sandbox_rejects_branch_equal_to_base(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository, branch="feature/task", base="feature/task", run_id="run-1"
    )

    with pytest.raises(RuntimeError, match="must differ from its base branch"):
        sandbox.__enter__()


def test_sandbox_verifies_task_branch_before_applying_patch(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(repository, branch="feature/task", base="main", run_id="run-1")

    with sandbox:
        sandbox._git("checkout", "main")
        patch = (
            "diff --git a/source.py b/source.py\n"
            "--- a/source.py\n"
            "+++ b/source.py\n"
            "@@ -1 +1 @@\n"
            "-value = 1\n"
            "+value = 2\n"
        )
        with pytest.raises(RuntimeError, match="Expected task branch"):
            sandbox.apply_patch(patch)
        assert (sandbox.worktree / "source.py").read_text(encoding="utf-8") == "value = 1\n"


def test_sandbox_reports_missing_tool_without_installing_it(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/tool-check",
        base="main",
        run_id="run-1",
        lint_command=("missing-linter-command",),
        test_command=(sys.executable, "-c", "import sys; print('tests ran'); sys.exit(3)"),
    )

    with sandbox:
        lint_result, test_result = sandbox.run_checks()

    assert lint_result.exit_code == 127
    assert lint_result.tool_unavailable
    assert "Required tool 'missing-linter-command' is unavailable" in lint_result.output
    assert test_result.exit_code == 3
    assert "tests ran" in test_result.output
