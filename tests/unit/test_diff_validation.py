import subprocess
from pathlib import Path

import pytest

from builder_agent.guardrails import GuardrailViolation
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
    _git(path, "config", "user.name", "Diff test")
    _git(path, "config", "user.email", "diff-test@example.invalid")
    (path / "modified.py").write_text("value = 1\n", encoding="utf-8")
    (path / "deleted.py").write_text("removed = True\n", encoding="utf-8")
    (path / "old.py").write_text("renamed = True\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(
        path,
        "commit",
        "-m",
        "Initial files\n\nCo-authored-by: copilot-swe-agent[bot] "
        "<198982749+Copilot@users.noreply.github.com>",
    )
    return path


def test_final_diff_inventory_and_summary_include_all_change_types(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/diff-inventory",
        base="main",
        run_id="run-1",
        allowed_paths=("modified.py", "deleted.py", "old.py", "new.py", "added.py"),
    )

    with sandbox:
        worktree = sandbox.worktree
        assert worktree is not None
        (worktree / "modified.py").write_text("value = 2\n", encoding="utf-8")
        (worktree / "deleted.py").unlink()
        (worktree / "added.py").write_text("added = True\n", encoding="utf-8")
        _git(worktree, "mv", "old.py", "new.py")
        sandbox._planned_paths.update(
            {"modified.py", "deleted.py", "added.py", "old.py", "new.py"}
        )

        diff = sandbox.validate_final_diff()

        assert diff.added == ["added.py"]
        assert diff.modified == ["modified.py"]
        assert diff.deleted == ["deleted.py"]
        assert diff.renamed == [("old.py", "new.py")]
        assert diff.total_files_changed == 4
        assert diff.lines_inserted == 2
        assert diff.lines_deleted == 2
        assert diff.summary.startswith("4 file(s) changed, 2 insertion(s)(+), 2 deletion(s)(-)")
        assert "new.py" in diff.summary
        assert "+added = True" in diff.patch


@pytest.mark.parametrize(
    ("path", "contents", "planned", "allowed", "code"),
    [
        (
            "docs/unapproved.md",
            "not allowed\n",
            {"docs/unapproved.md"},
            ("src/",),
            "GUARDRAIL_PATH_VIOLATION",
        ),
        (
            "src/stray.py",
            "side effect\n",
            {"src/expected.py"},
            ("src/",),
            "GUARDRAIL_UNRELATED_CHANGE",
        ),
    ],
)
def test_final_diff_rejects_out_of_scope_and_unplanned_changes(
    tmp_path,
    path,
    contents,
    planned,
    allowed,
    code,
):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/reject-diff",
        base="main",
        run_id="run-1",
        allowed_paths=allowed,
    )

    with sandbox:
        target = sandbox.worktree / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(contents, encoding="utf-8")
        sandbox._planned_paths.update(planned)

        with pytest.raises(GuardrailViolation) as raised:
            sandbox.validate_final_diff()

        assert raised.value.code == code
        assert path in raised.value.unauthorized_paths


def test_final_diff_rechecks_dependency_and_secret_guardrails(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/dependency-diff",
        base="main",
        run_id="run-1",
        allowed_paths=("src/", "requirements.txt"),
    )

    with sandbox:
        target = sandbox.worktree / "requirements.txt"
        target.write_text("fastpay-utils==1.0\n", encoding="utf-8")
        sandbox._planned_paths.add("requirements.txt")

        with pytest.raises(GuardrailViolation) as raised:
            sandbox.validate_final_diff()

        assert raised.value.code == "GUARDRAIL_DEPENDENCY_VIOLATION"
        assert raised.value.details["paths"] == ["requirements.txt"]


def test_final_diff_reports_secrets_as_structured_diff_violations(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/secret-diff",
        base="main",
        run_id="run-1",
        allowed_paths=("src/",),
    )

    with sandbox:
        target = sandbox.worktree / "src/secret.py"
        target.parent.mkdir()
        target.write_text('api_key = "sk_test_1234567890123456"\n', encoding="utf-8")
        sandbox._planned_paths.add("src/secret.py")

        with pytest.raises(GuardrailViolation) as raised:
            sandbox.validate_final_diff()

        assert raised.value.code == "GUARDRAIL_DIFF_VIOLATION"
        assert raised.value.unauthorized_paths == ("src/secret.py",)


def test_empty_final_diff_cannot_be_finalized(tmp_path):
    repository = _repository(tmp_path / "source")
    sandbox = LocalSandbox(
        repository,
        branch="feature/empty-diff",
        base="main",
        run_id="run-1",
        allowed_paths=("src/",),
    )

    with sandbox:
        with pytest.raises(GuardrailViolation) as raised:
            sandbox.validate_final_diff()

        assert raised.value.code == "GUARDRAIL_DIFF_VIOLATION"
        assert raised.value.details["reason"] == "empty final diff"
