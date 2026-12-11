"""Temporary local Git workspace used to test and export agent changes."""

from __future__ import annotations

import ast
import os
import re
import stat
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from builder_agent.guardrails import (
    GuardrailViolation,
    check_allowed_paths,
    check_code_security,
    check_dependency_changes,
    check_dependency_install_command,
    check_secrets,
    check_target_branch,
    classify_dependency_file,
    normalize_approved_dependencies,
    validate_allowed_path_patterns,
)
from builder_agent.llm_client import FileEdit


@dataclass(frozen=True)
class CommandResult:
    command: tuple[str, ...]
    exit_code: int
    output: str
    tool_unavailable: bool = False

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


@dataclass(frozen=True)
class DiffFileStat:
    path: str
    insertions: int
    deletions: int


@dataclass
class DiffSummary:
    added: list[str]
    modified: list[str]
    deleted: list[str]
    renamed: list[tuple[str, str]]
    added_count: int
    modified_count: int
    deleted_count: int
    renamed_count: int
    total_files_changed: int
    lines_inserted: int
    lines_deleted: int
    files: list[DiffFileStat]
    summary: str
    patch: str

    def to_dict(self) -> dict[str, object]:
        return {
            "added": self.added,
            "modified": self.modified,
            "deleted": self.deleted,
            "renamed": [
                {"from": source, "to": destination} for source, destination in self.renamed
            ],
            "added_count": self.added_count,
            "modified_count": self.modified_count,
            "deleted_count": self.deleted_count,
            "renamed_count": self.renamed_count,
            "total_files_changed": self.total_files_changed,
            "lines_inserted": self.lines_inserted,
            "lines_deleted": self.lines_deleted,
            "files": [
                {
                    "path": item.path,
                    "insertions": item.insertions,
                    "deletions": item.deletions,
                }
                for item in self.files
            ],
            "summary": self.summary,
        }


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
        allowed_paths: Sequence[str] | None = None,
        no_new_dependencies: bool = True,
        approved_dependencies: Sequence[str] | None = None,
    ) -> None:
        self.repo_path = Path(repo_path).resolve()
        self.branch = branch
        self.base = base
        self.run_id = run_id
        self.lint_command = tuple(lint_command) if lint_command is not None else None
        self.test_command = tuple(test_command) if test_command is not None else None
        self.format_command = tuple(format_command) if format_command is not None else None
        self.allowed_paths = (
            validate_allowed_path_patterns(allowed_paths) if allowed_paths is not None else None
        )
        self.no_new_dependencies = no_new_dependencies is not False
        self.approved_dependencies = normalize_approved_dependencies(approved_dependencies)
        if self.lint_command == () or self.test_command == () or self.format_command == ():
            raise ValueError("Configured development-tool commands must not be empty.")
        self._temporary_directory: tempfile.TemporaryDirectory | None = None
        self.worktree: Path | None = None
        self._environment: dict[str, str] | None = None
        self.starting_head: str | None = None
        self._planned_paths: set[str] = set()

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
            self.starting_head = self._git("rev-parse", "HEAD").strip()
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
            self._git("checkout", "--quiet", "--no-track", "-b", self.branch, remote_branch)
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
            raise RuntimeError(f"Expected task branch '{self.branch}', found '{current_branch}'.")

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
            name: value for name, value in os.environ.items() if name in allowed_variables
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
            if self.allowed_paths is not None:
                if self.worktree is None:
                    raise RuntimeError("Sandbox has not been initialized.")
                check_allowed_paths(
                    self._patch_paths(patch),
                    self.allowed_paths,
                    root=str(self.worktree),
                )
                self._check_patch_symlink_targets(patch)
            self._check_patch_dependency_changes(patch)
            paths = self._patch_paths(patch)
            check_code_security(self._preview_dependency_changes(patch, paths, paths))
            self._git("apply", "--whitespace=nowarn", "-", input_text=patch)
            self._planned_paths.update(self._patch_paths(patch))

    @staticmethod
    def _normalize_edit_path(raw_path: str) -> str:
        if not isinstance(raw_path, str) or not raw_path.strip() or "\x00" in raw_path:
            raise ValueError("Edit path must be a non-empty string without null bytes.")
        normalized = raw_path.strip().replace("\\", "/")
        if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise ValueError("Edit path must be repository-relative.")
        parts = [part for part in normalized.split("/") if part not in {"", "."}]
        if not parts or ".." in parts:
            raise ValueError("Edit path must not traverse outside the repository.")
        return "/".join(parts)

    @staticmethod
    def _is_unchanged_text(existing: str, candidate: str) -> bool:
        if existing == candidate:
            return True
        return existing.replace("\r\n", "\n").rstrip("\n") == candidate.replace(
            "\r\n", "\n"
        ).rstrip("\n")

    def apply_file_edits(self, edits: Sequence[FileEdit]) -> None:
        if not edits:
            return
        self._verify_task_branch()
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        root = self.worktree.resolve()
        normalized_edits: list[tuple[str, str, str | None]] = []
        for edit in edits:
            if edit.action not in {"write", "delete"}:
                raise ValueError(f"Unsupported file edit action: {edit.action}")
            if edit.action == "write" and not isinstance(edit.content, str):
                raise ValueError(f"Write edit for {edit.path} must include string content.")
            try:
                normalized_path = self._normalize_edit_path(edit.path)
            except ValueError as error:
                raise GuardrailViolation(
                    f"Unsafe file edit path: {edit.path}",
                    code="GUARDRAIL_PATH_VIOLATION",
                    unauthorized_paths=(str(edit.path),),
                    allowed_paths=self.allowed_paths or (),
                ) from error
            normalized_edits.append((normalized_path, edit.action, edit.content))

        candidate_paths = [path for path, _, _ in normalized_edits]
        if self.allowed_paths is not None:
            check_allowed_paths(
                candidate_paths,
                self.allowed_paths,
                root=str(self.worktree),
            )

        for normalized_path, _, _ in normalized_edits:
            target = root / normalized_path
            if target.is_symlink() or any(
                parent.is_symlink()
                for parent in target.parents
                if parent != root and root in parent.parents
            ):
                raise GuardrailViolation(
                    f"Refusing to modify symlink path {normalized_path}.",
                    code="GUARDRAIL_PATH_VIOLATION",
                    unauthorized_paths=(normalized_path,),
                    allowed_paths=self.allowed_paths or (),
                )

        dependency_targets = {
            path for path in candidate_paths if classify_dependency_file(path) is not None
        }
        if dependency_targets:
            dependency_changes: dict[str, tuple[str, str]] = {}
            for path in sorted(dependency_targets):
                target = root / path
                before_text = target.read_text(encoding="utf-8") if target.is_file() else ""
                after_text = before_text
                for edit_path, action, content in normalized_edits:
                    if edit_path == path:
                        after_text = "" if action == "delete" else (content or "")
                dependency_changes[path] = (before_text, after_text)
            check_dependency_changes(
                dependency_changes,
                self.no_new_dependencies,
                self.approved_dependencies,
            )

        security_changes = {}
        for path, action, content in normalized_edits:
            target = root / path
            before = (
                security_changes[path][0]
                if path in security_changes
                else target.read_text(encoding="utf-8")
                if target.is_file()
                else ""
            )
            security_changes[path] = (before, "" if action == "delete" else content or "")
        check_code_security(security_changes)

        for normalized_path, action, content in normalized_edits:
            target = root / normalized_path
            if action == "delete":
                if target.is_symlink() or target.is_file():
                    target.unlink()
                elif target.exists():
                    raise ValueError(f"Refusing to delete non-file path: {normalized_path}")
            else:
                new_text = content or ""
                if target.is_file() and not target.is_symlink():
                    try:
                        existing_text = target.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError):
                        existing_text = None
                    if existing_text is not None and self._is_unchanged_text(
                        existing_text, new_text
                    ):
                        continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(new_text, encoding="utf-8")
            self._planned_paths.add(normalized_path)

    def _check_patch_dependency_changes(self, patch: str) -> None:
        paths = self._patch_paths(patch)
        dependency_paths = sorted(
            path for path in paths if classify_dependency_file(path) is not None
        )
        if not dependency_paths:
            return
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        try:
            changes = self._preview_dependency_changes(patch, paths, dependency_paths)
            check_dependency_changes(
                changes,
                self.no_new_dependencies,
                self.approved_dependencies,
            )
        except GuardrailViolation:
            raise
        except (OSError, RuntimeError, UnicodeDecodeError, ValueError) as error:
            raise GuardrailViolation(
                f"Could not safely preview dependency changes: {error}",
                code="GUARDRAIL_DEPENDENCY_VIOLATION",
                unauthorized_paths=dependency_paths,
                details={
                    "paths": dependency_paths,
                    "reason": str(error),
                },
            ) from error

    def _preview_dependency_changes(
        self,
        patch: str,
        paths: Sequence[str],
        dependency_paths: Sequence[str],
    ) -> dict[str, tuple[str, str]]:
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        root = self.worktree.resolve()
        with tempfile.TemporaryDirectory(prefix="builder-agent-dependency-preview-") as temp:
            preview = Path(temp)
            index_path = preview / "index"
            object_directory = preview / "objects"
            object_directory.mkdir()
            environment = self._environment.copy()
            environment["GIT_INDEX_FILE"] = str(index_path)
            environment["GIT_OBJECT_DIRECTORY"] = str(object_directory)
            environment["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(root / ".git/objects")
            self._preview_git(environment, "read-tree", "HEAD")

            for relative_path in paths:
                file_path = root / relative_path
                try:
                    file_stat = file_path.lstat()
                except FileNotFoundError:
                    self._preview_git(
                        environment,
                        "update-index",
                        "--force-remove",
                        "--",
                        relative_path,
                    )
                    continue
                if stat.S_ISLNK(file_stat.st_mode):
                    content = os.fsencode(os.readlink(file_path))
                    mode = "120000"
                elif stat.S_ISREG(file_stat.st_mode):
                    content = file_path.read_bytes()
                    mode = "100755" if file_stat.st_mode & 0o111 else "100644"
                else:
                    raise ValueError(f"Cannot safely preview non-file path {relative_path}.")
                object_id = (
                    self._preview_git(
                        environment,
                        "hash-object",
                        "-w",
                        "--stdin",
                        input_bytes=content,
                    )
                    .decode("ascii")
                    .strip()
                )
                self._preview_git(
                    environment,
                    "update-index",
                    "--add",
                    "--cacheinfo",
                    f"{mode},{object_id},{relative_path}",
                )

            before = {
                path: self._preview_index_content(environment, path) for path in dependency_paths
            }
            try:
                self._preview_git(
                    environment,
                    "apply",
                    "--cached",
                    "--whitespace=nowarn",
                    "-",
                    input_bytes=patch.encode(),
                )
            except RuntimeError as error:
                raise ValueError(f"Could not apply proposed dependency patch: {error}") from error
            after = {
                path: self._preview_index_content(environment, path) for path in dependency_paths
            }
        return {path: (before[path] or "", after[path] or "") for path in dependency_paths}

    def _preview_index_content(
        self,
        environment: dict[str, str],
        relative_path: str,
    ) -> str | None:
        result = subprocess.run(
            ["git", "show", f":{relative_path}"],
            cwd=self.worktree,
            capture_output=True,
            check=False,
            env=environment,
        )
        if result.returncode:
            return None
        return result.stdout.decode("utf-8")

    def _preview_git(
        self,
        environment: dict[str, str],
        *args: str,
        input_bytes: bytes | None = None,
    ) -> bytes:
        result = subprocess.run(
            ["git", *args],
            cwd=self.worktree,
            input=input_bytes,
            capture_output=True,
            check=False,
            env=environment,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip())
        return result.stdout

    def _patch_paths(self, patch: str) -> list[str]:
        """Read all proposed file paths without applying the patch."""
        paths: set[str] = set()
        in_header = False
        for line in patch.splitlines():
            if line.startswith("diff --git "):
                in_header = True
            elif line.startswith("@@") or line == "GIT binary patch":
                in_header = False
            if not in_header:
                continue
            for prefix in ("rename from ", "rename to ", "copy from ", "copy to "):
                if line.startswith(prefix):
                    paths.add(self._decode_patch_path(line[len(prefix) :]))
                    break
            else:
                if line.startswith("--- ") or line.startswith("+++ "):
                    raw_path = line[4:].split("\t", 1)[0]
                    decoded = self._decode_patch_path(raw_path)
                    if decoded != "/dev/null":
                        paths.add(decoded)

        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        result = subprocess.run(
            ["git", "apply", "--numstat", "-z", "-"],
            cwd=self.worktree,
            input=patch,
            text=True,
            capture_output=True,
            check=False,
            env=self._environment,
        )
        for record in result.stdout.split("\0"):
            fields = record.split("\t", 2)
            if len(fields) == 3 and fields[2]:
                paths.add(fields[2])
        return sorted(paths)

    def _check_patch_symlink_targets(self, patch: str) -> None:
        if self.worktree is None or self.allowed_paths is None:
            return
        section_paths: list[str] = []
        added_lines: list[str] = []
        new_mode: str | None = None
        in_hunk = False

        def verify_section() -> None:
            if not section_paths:
                return
            destination = section_paths[-1]
            destination_path = self.worktree / destination
            is_symlink = new_mode == "120000" or (
                new_mode is None and destination_path.is_symlink()
            )
            if not is_symlink or not added_lines:
                return
            target = "".join(added_lines)
            normalized_target = target.replace("\\", "/")
            if normalized_target.startswith("/") or re.match(r"^[A-Za-z]:", normalized_target):
                raise GuardrailViolation(
                    f"Symlink {destination} targets an absolute path.",
                    code="GUARDRAIL_PATH_VIOLATION",
                    unauthorized_paths=(destination,),
                    allowed_paths=self.allowed_paths,
                )
            root = self.worktree.resolve()
            try:
                target_path = (destination_path.parent / normalized_target).resolve()
            except (OSError, RuntimeError) as error:
                raise GuardrailViolation(
                    f"Symlink {destination} has an unsafe target.",
                    code="GUARDRAIL_PATH_VIOLATION",
                    unauthorized_paths=(destination,),
                    allowed_paths=self.allowed_paths,
                ) from error
            try:
                relative_target = target_path.relative_to(root).as_posix()
            except ValueError as error:
                raise GuardrailViolation(
                    f"Symlink {destination} targets outside the repository.",
                    code="GUARDRAIL_PATH_VIOLATION",
                    unauthorized_paths=(destination,),
                    allowed_paths=self.allowed_paths,
                ) from error
            try:
                check_allowed_paths(
                    [relative_target],
                    self.allowed_paths,
                    root=str(root),
                )
            except GuardrailViolation as error:
                raise GuardrailViolation(
                    f"Symlink {destination} targets a path outside allowed_paths.",
                    code="GUARDRAIL_PATH_VIOLATION",
                    unauthorized_paths=tuple(sorted({destination, *error.unauthorized_paths})),
                    allowed_paths=self.allowed_paths,
                ) from error

        for line in patch.splitlines():
            if line.startswith("diff --git "):
                verify_section()
                section_paths = []
                added_lines = []
                new_mode = None
                in_hunk = False
            elif line.startswith("new file mode ") or line.startswith("new mode "):
                new_mode = line.rsplit(" ", 1)[-1]
            elif line.startswith("+++ "):
                path = self._decode_patch_path(line[4:].split("\t", 1)[0])
                if path != "/dev/null":
                    section_paths.append(path)
            elif line.startswith("@@"):
                in_hunk = True
            elif line == "GIT binary patch":
                in_hunk = False
            elif in_hunk and line.startswith("+") and not line.startswith("+++"):
                added_lines.append(line[1:])
        verify_section()

    @staticmethod
    def _decode_patch_path(raw_path: str) -> str:
        if raw_path.startswith('"'):
            try:
                decoded = ast.literal_eval(raw_path)
            except (SyntaxError, ValueError) as error:
                raise RuntimeError(f"Could not safely parse patch path: {raw_path}") from error
            if not isinstance(decoded, str):
                raise RuntimeError(f"Could not safely parse patch path: {raw_path}")
            return decoded
        return raw_path[2:] if raw_path.startswith(("a/", "b/")) else raw_path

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
                check_dependency_install_command(
                    command,
                    self.no_new_dependencies,
                    self.approved_dependencies,
                )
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
        tracked = self._git("diff", "--name-only", "--no-renames", "-z", self.base).split("\0")
        untracked = self._git("ls-files", "--others", "--exclude-standard", "-z").split("\0")
        return sorted({path for path in tracked + untracked if path})

    def file_changes(self, paths: list[str]) -> dict[str, tuple[str, str]]:
        return self._file_changes(paths, self.base)

    def _file_changes(
        self,
        paths: list[str],
        base_ref: str,
    ) -> dict[str, tuple[str, str]]:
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
                ["git", "show", f"{base_ref}:{relative_path}"],
                cwd=root,
                text=True,
                capture_output=True,
                check=False,
                env=self._environment,
            )
            previous = previous_result.stdout if previous_result.returncode == 0 else ""
            changes[relative_path] = (previous, current)
        return changes

    def _diff_inventory(self) -> tuple[list[str], list[str], list[str], list[tuple[str, str]]]:
        if self.starting_head is None:
            raise RuntimeError("Sandbox starting HEAD has not been recorded.")
        # Porcelain status includes staged, unstaged, and untracked workspace changes.
        self._git("status", "--porcelain=v1", "--untracked-files=all")
        raw_status = self._git("diff", "--name-status", "-z", "--find-renames", self.starting_head)
        added: set[str] = set()
        modified: set[str] = set()
        deleted: set[str] = set()
        renamed: set[tuple[str, str]] = set()
        fields = raw_status.split("\0")
        index = 0
        while index < len(fields) and fields[index]:
            status = fields[index]
            index += 1
            if status.startswith(("R", "C")):
                if index + 1 >= len(fields):
                    raise RuntimeError("Could not parse Git rename inventory.")
                source, destination = fields[index : index + 2]
                index += 2
                if status.startswith("R"):
                    renamed.add((source, destination))
                else:
                    added.add(destination)
            else:
                if index >= len(fields):
                    raise RuntimeError("Could not parse Git change inventory.")
                path = fields[index]
                index += 1
                if status == "A":
                    added.add(path)
                elif status == "D":
                    deleted.add(path)
                else:
                    modified.add(path)

        untracked = self._git("ls-files", "--others", "--exclude-standard", "-z").split("\0")
        added.update(path for path in untracked if path)
        renamed_paths = {path for pair in renamed for path in pair}
        added.difference_update(renamed_paths)
        modified.difference_update(renamed_paths)
        deleted.difference_update(renamed_paths)
        return (
            sorted(added),
            sorted(modified),
            sorted(deleted),
            sorted(renamed),
        )

    def diff_inventory(self) -> dict[str, object]:
        """Return the current repository change categories without finalizing them."""
        added, modified, deleted, renamed = self._diff_inventory()
        return {
            "added": added,
            "modified": modified,
            "deleted": deleted,
            "renamed": [{"from": source, "to": destination} for source, destination in renamed],
        }

    def _numstat(self) -> dict[str, tuple[int, int]]:
        if self.starting_head is None:
            raise RuntimeError("Sandbox starting HEAD has not been recorded.")
        raw = self._git("diff", "--numstat", "-z", "--find-renames", self.starting_head).split("\0")
        stats: dict[str, tuple[int, int]] = {}
        index = 0
        while index < len(raw) and raw[index]:
            fields = raw[index].split("\t", 2)
            index += 1
            if len(fields) != 3:
                raise RuntimeError("Could not parse Git line-change statistics.")
            inserted = 0 if fields[0] == "-" else int(fields[0])
            deleted = 0 if fields[1] == "-" else int(fields[1])
            path = fields[2]
            if not path:
                if index + 1 >= len(raw):
                    raise RuntimeError("Could not parse Git rename statistics.")
                index += 1
                path = raw[index]
                index += 1
            stats[path] = (inserted, deleted)
        return stats

    @staticmethod
    def _check_final_secrets(changes: dict[str, tuple[str, str]]) -> None:
        for path, (_, current) in changes.items():
            try:
                check_secrets({path: current})
            except GuardrailViolation as error:
                raise GuardrailViolation(
                    str(error),
                    code="GUARDRAIL_DIFF_VIOLATION",
                    unauthorized_paths=(path,),
                    details={
                        "reason": "potential secret detected in the final diff",
                        "offending_paths": [path],
                    },
                ) from error

    def validate_final_diff(self) -> DiffSummary:
        """Validate all workspace changes and return the exact patch to be committed."""
        if self.worktree is None or self.starting_head is None:
            raise RuntimeError("Sandbox has not been initialized.")
        self._verify_task_branch()
        added, modified, deleted, renamed = self._diff_inventory()
        all_paths = sorted(
            set(added) | set(modified) | set(deleted) | {path for pair in renamed for path in pair}
        )
        if not all_paths:
            raise GuardrailViolation(
                "The final Git diff is empty; refusing to finalize a no-op implementation.",
                code="GUARDRAIL_DIFF_VIOLATION",
                details={"reason": "empty final diff", "offending_paths": []},
            )

        if self.allowed_paths is not None:
            check_allowed_paths(
                all_paths,
                self.allowed_paths,
                root=str(self.worktree),
            )

        changes = self._file_changes(all_paths, self.starting_head)
        check_dependency_changes(
            changes,
            self.no_new_dependencies,
            self.approved_dependencies,
        )
        check_code_security(changes)
        self._check_final_secrets(changes)
        unexpected = sorted(set(all_paths) - self._planned_paths)
        if unexpected:
            raise GuardrailViolation(
                "The final Git diff contains unplanned or side-effect changes: "
                f"{', '.join(unexpected)}.",
                code="GUARDRAIL_UNRELATED_CHANGE",
                unauthorized_paths=unexpected,
                details={"reason": "paths were not part of any accepted implementation patch"},
            )

        self._git("add", "--all")
        # Re-read the index after staging so the exported patch is exactly what Git commits.
        added, modified, deleted, renamed = self._diff_inventory()
        all_paths = sorted(
            set(added) | set(modified) | set(deleted) | {path for pair in renamed for path in pair}
        )
        if self.allowed_paths is not None:
            check_allowed_paths(all_paths, self.allowed_paths, root=str(self.worktree))
        changes = self._file_changes(all_paths, self.starting_head)
        check_dependency_changes(
            changes,
            self.no_new_dependencies,
            self.approved_dependencies,
        )
        check_code_security(changes)
        self._check_final_secrets(changes)
        unexpected = sorted(set(all_paths) - self._planned_paths)
        if unexpected:
            raise GuardrailViolation(
                "The staged Git diff contains unplanned or side-effect changes: "
                f"{', '.join(unexpected)}.",
                code="GUARDRAIL_UNRELATED_CHANGE",
                unauthorized_paths=unexpected,
                details={
                    "reason": "staged paths were not part of an accepted implementation patch"
                },
            )

        stats = self._numstat()
        files = [
            DiffFileStat(path, *stats.get(path, (0, 0)))
            for path in sorted(set(added) | set(modified) | set(deleted))
        ]
        files.extend(
            DiffFileStat(destination, *stats.get(destination, (0, 0))) for _, destination in renamed
        )
        files.sort(key=lambda item: item.path)
        changed_count = len(added) + len(modified) + len(deleted) + len(renamed)
        insertions = sum(item.insertions for item in files)
        deletions = sum(item.deletions for item in files)
        summary = (
            f"{changed_count} file(s) changed, {insertions} insertion(s)(+), "
            f"{deletions} deletion(s)(-)"
        )
        key_paths = sorted(
            set(added) | set(modified) | set(deleted) | {destination for _, destination in renamed}
        )
        if key_paths:
            summary += "; changed: " + ", ".join(key_paths)
        patch = self._git("diff", "--cached", "--binary", "--full-index", self.starting_head)
        return DiffSummary(
            added=added,
            modified=modified,
            deleted=deleted,
            renamed=renamed,
            added_count=len(added),
            modified_count=len(modified),
            deleted_count=len(deleted),
            renamed_count=len(renamed),
            total_files_changed=changed_count,
            lines_inserted=insertions,
            lines_deleted=deletions,
            files=files,
            summary=summary,
            patch=patch,
        )

    def commit(self, message: str, expected_diff: DiffSummary | None = None) -> str:
        if self.worktree is None or self._environment is None:
            raise RuntimeError("Sandbox has not been initialized.")
        self._verify_task_branch()
        final_diff = self.validate_final_diff()
        if expected_diff is not None and final_diff.patch != expected_diff.patch:
            raise GuardrailViolation(
                "The Git diff changed after final validation; refusing to commit.",
                code="GUARDRAIL_DIFF_VIOLATION",
                details={"reason": "final diff changed before commit"},
            )
        self._git("config", "user.name", "NorthPay Builder Agent")
        self._git("config", "user.email", "builder-agent@northpay.invalid")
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

    def export_patch(self, destination: str | Path, patch: str | None = None) -> Path:
        if patch is None:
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
