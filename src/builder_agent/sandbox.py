"""Temporary local Git workspace used to test and export agent changes."""

from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from builder_agent.guardrails import check_target_branch


@dataclass(frozen=True)
class CommandResult:
    command: tuple[str, ...]
    exit_code: int
    output: str
    tool_unavailable: bool = False

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


class LocalSandbox:
    """Clone a local repository, work on a safe branch, and export a patch."""

    def __init__(
        self,
        repo_path: str | Path,
        branch: str,
        base: str,
        run_id: str,
        lint_command: Sequence[str] | None = None,
        test_command: Sequence[str] | None = None,
        format_command: Sequence[str] | None = None,
    ) -> None:
        self.repo_path = Path(repo_path).resolve()
        self.branch = branch
        self.base = base
        self.run_id = run_id
        self.lint_command = tuple(lint_command) if lint_command is not None else None
        self.test_command = tuple(test_command) if test_command is not None else None
        self.format_command = tuple(format_command) if format_command is not None else None
        if (
            self.lint_command == ()
            or self.test_command == ()
            or self.format_command == ()
        ):
            raise ValueError("Configured development-tool commands must not be empty.")
        self._temporary_directory: tempfile.TemporaryDirectory | None = None
        self.worktree: Path | None = None
        self._environment: dict[str, str] | None = None

    def __enter__(self) -> LocalSandbox:
        if not self.repo_path.is_dir():
            raise RuntimeError(f"Repository path does not exist: {self.repo_path}")
        check_target_branch(self.branch)
        if self.branch == self.base:
            raise RuntimeError("Sandbox branch must differ from its base branch.")
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="builder-agent-")
        temporary_root = Path(self._temporary_directory.name)
        self.worktree = temporary_root / "repository"
        home = temporary_root / "home"
        try:
            home.mkdir()
            self._environment = self._sandbox_environment(home, temporary_root)
            clone = subprocess.run(
                [
                    "git",
                    "clone",
                    "--quiet",
                    "--no-hardlinks",
                    "--no-checkout",
                    str(self.repo_path),
                    str(self.worktree),
                ],
                text=True,
                capture_output=True,
                check=False,
                env=self._environment,
            )
            if clone.returncode:
                raise RuntimeError(f"Could not clone local repository: {clone.stderr.strip()}")
            self._git("check-ref-format", "--branch", self.branch)
            self._checkout_task_branch()
            self._remove_task_branch_upstream()
            self._git("remote", "remove", "origin")
            self._verify_task_branch()
        except Exception:
            self.close()
            raise
        return self

    def _checkout_task_branch(self) -> None:
        remote_branch = self._git(
            "for-each-ref",
            "--format=%(refname)",
            f"refs/remotes/origin/{self.branch}",
        ).strip()
        local_branches = self._git(
            "branch", "--list", "--format=%(refname:short)", self.branch
        ).splitlines()
        if self.branch in local_branches:
            self._git("checkout", "--quiet", self.branch)
        elif remote_branch:
            self._git(
                "checkout", "--quiet", "--no-track", "-b", self.branch, remote_branch
            )
        else:
            self._git("checkout", "--quiet", "--no-track", "-b", self.branch, self.base)

    def _remove_task_branch_upstream(self) -> None:
        upstream = self._git(
            "for-each-ref", "--format=%(upstream)", f"refs/heads/{self.branch}"
        ).strip()
        if upstream:
            self._git("branch", "--unset-upstream", self.branch)

    def _verify_task_branch(self) -> None:
        current_branch = self._git("symbolic-ref", "--quiet", "--short", "HEAD").strip()
        if current_branch != self.branch:
            raise RuntimeError(
                f"Expected task branch '{self.branch}', found '{current_branch}'."
            )

    @staticmethod
    def _sandbox_environment(home: Path, temporary_root: Path) -> dict[str, str]:
        """Pass only execution essentials, with user configuration isolated."""
        allowed_variables = {
            "PATH",
            "LANG",
            "LC_ALL",
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
        }
        environment = {
            name: value
            for name, value in os.environ.items()
            if name in allowed_variables
        }
        environment["PATH"] = environment.get("PATH", os.defpath)
        environment["HOME"] = str(home)
        environment["USERPROFILE"] = str(home)
        environment["TMPDIR"] = str(temporary_root)
        environment["TMP"] = str(temporary_root)
        environment["TEMP"] = str(temporary_root)
        environment["GIT_CONFIG_NOSYSTEM"] = "1"
        environment["GIT_CONFIG_GLOBAL"] = str(home / ".gitconfig")
        environment["GIT_TERMINAL_PROMPT"] = "0"
        return environment

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        del exc_type, exc_value, traceback
        self.close()

    def close(self) -> None:
        if self._temporary_directory is not None:
            self._temporary_directory.cleanup()
            self._temporary_directory = None
            self.worktree = None
            self._environment = None

    def _git(self, *args: str, input_text: str | None = None) -> str:
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        result = subprocess.run(
            ["git", *args],
            cwd=self.worktree,
            input=input_text,
            text=True,
            capture_output=True,
            check=False,
            env=self._environment,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
        return result.stdout

    def apply_patch(self, patch: str) -> None:
        if patch:
            self._verify_task_branch()
            self._git("apply", "--whitespace=nowarn", "-", input_text=patch)

    def run_checks(self) -> list[CommandResult]:
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        results: list[CommandResult] = []
        commands = [("linter", self.lint_command)]
        if self.format_command is not None:
            commands.append(("formatter", self.format_command))
        commands.append(("unit test framework", self.test_command))
        for tool_type, command in commands:
            if command is None:
                results.append(
                    CommandResult(
                        command=(tool_type,),
                        exit_code=127,
                        output=f"Required {tool_type} is not configured in the project.",
                        tool_unavailable=True,
                    )
                )
                continue
            try:
                completed = subprocess.run(
                    list(command),
                    cwd=self.worktree,
                    text=True,
                    capture_output=True,
                    check=False,
                    env=self._environment,
                )
                output = completed.stdout + completed.stderr
                results.append(CommandResult(command, completed.returncode, output))
            except FileNotFoundError as error:
                results.append(
                    CommandResult(
                        command,
                        127,
                        f"Required tool '{command[0]}' is unavailable: {error}",
                        tool_unavailable=True,
                    )
                )
        return results

    def modified_paths(self) -> list[str]:
        tracked = self._git("diff", "--name-only", "-z", self.base).split("\0")
        untracked = self._git("ls-files", "--others", "--exclude-standard", "-z").split("\0")
        return sorted({path for path in tracked + untracked if path})

    def file_changes(self, paths: list[str]) -> dict[str, tuple[str, str]]:
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        root = self.worktree.resolve()
        changes = {}
        for relative_path in paths:
            current_path = (root / relative_path).resolve()
            if not current_path.is_relative_to(root):
                raise RuntimeError(f"Modified path escapes sandbox: {relative_path}")
            try:
                current = current_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                current = ""
            previous_result = subprocess.run(
                ["git", "show", f"{self.base}:{relative_path}"],
                cwd=root,
                text=True,
                capture_output=True,
                check=False,
                env=self._environment,
            )
            previous = previous_result.stdout if previous_result.returncode == 0 else ""
            changes[relative_path] = (previous, current)
        return changes

    def commit(self, message: str) -> str:
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        self._verify_task_branch()
        self._git("config", "user.name", "NorthPay Builder Agent")
        self._git("config", "user.email", "builder-agent@northpay.invalid")
        self._git("add", "--all")
        status = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=self.worktree,
            check=False,
            env=self._environment,
        )
        if status.returncode == 0:
            raise RuntimeError("No changes to commit.")
        if status.returncode != 1:
            raise RuntimeError("Could not inspect staged changes.")
        self._git("commit", "--quiet", "-m", message)
        self._verify_task_branch()
        return self._git("rev-parse", "HEAD").strip()

    def export_patch(self, destination: str | Path) -> Path:
        patch = self._git("diff", "--binary", f"{self.base}...HEAD")
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(patch, encoding="utf-8")
        return target

    def export_bundle(self, destination: str | Path) -> Path:
        if self.worktree is None:
            raise RuntimeError("Sandbox has not been initialized.")
        self._verify_task_branch()
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        self._git("bundle", "create", str(target), self.branch)
        self._git("bundle", "verify", str(target))
        return target
