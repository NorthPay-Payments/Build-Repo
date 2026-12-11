import subprocess
import sys
from pathlib import Path

import pytest

from builder_agent.guardrails import GuardrailViolation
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
        [
            "git",
            "commit",
            "-m",
            "Initial commit\n\nCo-authored-by: copilot-swe-agent[bot] "
            "<198982749+Copilot@users.noreply.github.com>",
        ],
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
        sandbox._planned_paths.add("source.py")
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
        [
            "git",
            "commit",
            "-m",
            "Create existing task branch\n\nCo-authored-by: copilot-swe-agent[bot] "
            "<198982749+Copilot@users.noreply.github.com>",
        ],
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
        sandbox._planned_paths.add("new.py")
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
    sandbox = LocalSandbox(repository, branch="feature/task", base="feature/task", run_id="run-1")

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


def test_sandbox_rejects_disallowed_patch_before_writing(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/scoped-work",
        base="main",
        run_id="run-1",
        allowed_paths=("src/", "source.py"),
    )
    patch = (
        "diff --git a/docs/unauthorized.md b/docs/unauthorized.md\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/docs/unauthorized.md\n"
        "@@ -0,0 +1 @@\n"
        "+not authorized\n"
    )

    with sandbox:
        with pytest.raises(GuardrailViolation) as raised:
            sandbox.apply_patch(patch)
        assert raised.value.unauthorized_paths == ("docs/unauthorized.md",)
        assert not (sandbox.worktree / "docs/unauthorized.md").exists()


def test_sandbox_checks_both_rename_paths_before_writing(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/scoped-rename",
        base="main",
        run_id="run-1",
        allowed_paths=("src/",),
    )
    patch = (
        "diff --git a/docs/old.py b/src/new.py\n"
        "similarity index 100%\n"
        "rename from docs/old.py\n"
        "rename to src/new.py\n"
    )

    with sandbox:
        with pytest.raises(GuardrailViolation) as raised:
            sandbox.apply_patch(patch)
        assert raised.value.unauthorized_paths == ("docs/old.py",)


def test_sandbox_rejects_new_symlink_escape_before_writing(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/scoped-symlink",
        base="main",
        run_id="run-1",
        allowed_paths=("src/",),
    )
    patch = (
        "diff --git a/src/linked.py b/src/linked.py\n"
        "new file mode 120000\n"
        "index 0000000..1111111\n"
        "--- /dev/null\n"
        "+++ b/src/linked.py\n"
        "@@ -0,0 +1 @@\n"
        "+../../outside.py\n"
    )

    with sandbox:
        with pytest.raises(GuardrailViolation) as raised:
            sandbox.apply_patch(patch)
        assert raised.value.code == "GUARDRAIL_PATH_VIOLATION"
        assert "src/linked.py" in raised.value.unauthorized_paths
        assert not (sandbox.worktree / "src/linked.py").exists()


def test_sandbox_commit_rechecks_side_effects_before_creating_commit(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/scoped-work",
        base="main",
        run_id="run-1",
        allowed_paths=("src/", "source.py"),
    )
    original_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    with sandbox:
        (sandbox.worktree / "source.py").write_text("value = 2\n", encoding="utf-8")
        sandbox._planned_paths.add("source.py")
        (sandbox.worktree / "docs").mkdir()
        (sandbox.worktree / "docs/side-effect.md").write_text("unauthorized\n")
        with pytest.raises(GuardrailViolation) as raised:
            sandbox.commit("Must not commit")
        assert raised.value.unauthorized_paths == ("docs/side-effect.md",)
        assert sandbox._git("rev-parse", "HEAD").strip() == original_commit

    current_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert current_commit == original_commit
    assert (repository / "docs/side-effect.md").exists() is False


def test_sandbox_commit_rejects_dependency_side_effect(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/dependency-side-effect",
        base="main",
        run_id="run-1",
        allowed_paths=("source.py", "pyproject.toml"),
        no_new_dependencies=True,
    )
    original_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    with sandbox:
        (sandbox.worktree / "source.py").write_text("value = 2\n", encoding="utf-8")
        sandbox._planned_paths.update(("source.py", "pyproject.toml"))
        (sandbox.worktree / "pyproject.toml").write_text(
            '[project]\nname = "sample"\ndependencies = ["fastpay-utils"]\n',
            encoding="utf-8",
        )
        with pytest.raises(GuardrailViolation) as raised:
            sandbox.commit("Must not commit dependency changes")
        assert raised.value.code == "GUARDRAIL_DEPENDENCY_VIOLATION"
        assert raised.value.details["dependency_changes"][0]["package"] == "fastpay-utils"
        assert sandbox._git("rev-parse", "HEAD").strip() == original_commit


def test_sandbox_blocks_install_commands_before_execution(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/no-install-command",
        base="main",
        run_id="run-1",
        lint_command=(sys.executable, "-m", "pip", "install", "fastpay-utils"),
        test_command=(sys.executable, "-c", "pass"),
    )

    with sandbox:
        with pytest.raises(GuardrailViolation) as raised:
            sandbox.run_checks()
        assert raised.value.code == "GUARDRAIL_DEPENDENCY_VIOLATION"
        assert raised.value.details["packages"] == ["fastpay-utils"]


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
