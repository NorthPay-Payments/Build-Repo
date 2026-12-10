"""Independent deterministic policy checks used by the Builder Agent."""

from __future__ import annotations

import fnmatch
import json
import re
import tomllib
from collections.abc import Mapping
from pathlib import PurePosixPath


class GuardrailViolation(RuntimeError):
    """Raised when an operation violates an explicit task policy."""


def check_target_branch(branch: str) -> None:
    """Reject direct changes targeting protected default branches."""
    if branch.strip().lower() in {"main", "master"}:
        raise GuardrailViolation(f"Direct work on protected branch '{branch}' is forbidden.")


def validate_allowed_path_patterns(allowed_paths: list[str]) -> None:
    """Reject empty or unsafe task path scopes before implementation starts."""
    if not allowed_paths:
        raise GuardrailViolation("Task allowed_paths must not be empty.")
    for raw_pattern in allowed_paths:
        pattern = raw_pattern.replace("\\", "/")
        parsed = PurePosixPath(pattern)
        if not pattern.strip() or parsed.is_absolute() or ".." in parsed.parts:
            raise GuardrailViolation(f"Unsafe allowed_paths entry: {raw_pattern}")


def check_allowed_paths(paths: list[str], allowed_paths: list[str]) -> None:
    """Ensure every changed repository-relative path is in the task's allowlist."""
    normalized_patterns = [pattern.replace("\\", "/") for pattern in allowed_paths]
    for raw_path in paths:
        path = raw_path.replace("\\", "/")
        parsed = PurePosixPath(path)
        if parsed.is_absolute() or ".." in parsed.parts:
            raise GuardrailViolation(f"Unsafe modified path: {raw_path}")
        allowed = any(
            path == pattern.rstrip("/")
            or (pattern.endswith("/") and path.startswith(pattern))
            or fnmatch.fnmatchcase(path, pattern)
            for pattern in normalized_patterns
        )
        if not allowed:
            raise GuardrailViolation(f"Modified path is outside allowed_paths: {raw_path}")


def check_test_changes(
    file_changes: Mapping[str, tuple[str, str]],
    task_text: str,
) -> None:
    """Prevent edits to existing tests unless the task explicitly asks for them."""
    clauses = re.split(r"[\n.;]", task_text)
    task_requests_test_changes = any(
        _TEST_ACTION_PATTERN.search(clause)
        and not _NEGATED_TEST_ACTION_PATTERN.search(clause)
        and not _TEST_BYPASS_PATTERN.search(clause)
        for clause in clauses
    )
    task_requests_test_config_changes = any(
        _TEST_CONFIG_ACTION_PATTERN.search(clause)
        and not _NEGATED_TEST_ACTION_PATTERN.search(clause)
        and not _TEST_BYPASS_PATTERN.search(clause)
        for clause in clauses
    )
    unauthorized = []
    for path, (before, after) in file_changes.items():
        normalized = path.replace("\\", "/").lower()
        parts = PurePosixPath(normalized).parts
        filename = PurePosixPath(normalized).name
        is_test_path = (
            any(part in _TEST_PATH_PARTS for part in parts)
            or filename.startswith("test_")
            or filename.endswith(("_test.py", "_tests.py", ".test.py", ".spec.py"))
        )
        is_test_control = filename in _TEST_CONTROL_FILES or _pyproject_test_settings_changed(
            filename, before, after
        )
        if is_test_control and before != after and not task_requests_test_config_changes:
            unauthorized.append(path)
        elif is_test_path and before and before != after and not task_requests_test_changes:
            unauthorized.append(path)
    if unauthorized:
        paths = ", ".join(sorted(unauthorized))
        raise GuardrailViolation(
            "Changes to existing tests require explicit test changes in task acceptance; "
            "test-runner controls require explicit test configuration acceptance: "
            f"{paths}."
        )


def _pyproject_test_settings_changed(filename: str, before: str, after: str) -> bool:
    if filename != "pyproject.toml":
        return False
    try:
        before_tool = tomllib.loads(before).get("tool", {})
        after_tool = tomllib.loads(after).get("tool", {})
    except tomllib.TOMLDecodeError:
        return True
    if not isinstance(before_tool, dict) or not isinstance(after_tool, dict):
        return True
    keys = ("pytest", "coverage", "tox")
    return any(before_tool.get(key) != after_tool.get(key) for key in keys)


_MANIFEST_NAMES = {"pyproject.toml", "poetry.lock", "package.json"}
_REQUIREMENTS_PATTERN = re.compile(r"requirements.*\.txt$", re.IGNORECASE)
_PACKAGE_NAME_PATTERN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)")
_TEST_PATH_PARTS = {"test", "tests", "__tests__"}
_TEST_CONTROL_FILES = {"conftest.py", "pytest.ini", "tox.ini"}
_TEST_ACTION_PATTERN = re.compile(
    r"\b(?:add|create|write|update|modify|extend|introduce|revise)\b"
    r".{0,60}\b(?:unit\s+|integration\s+)?tests?\b",
    re.IGNORECASE,
)
_TEST_CONFIG_ACTION_PATTERN = re.compile(
    r"\b(?:add|create|update|modify|change|configure|remove)\b"
    r".{0,60}\b(?:pytest|tests?|coverage)\b.{0,30}"
    r"\b(?:config(?:uration)?|settings|options)\b",
    re.IGNORECASE,
)
_NEGATED_TEST_ACTION_PATTERN = re.compile(
    r"\b(?:not|never|avoid|without|unless|don't|doesn't|shouldn't|mustn't)\b",
    re.IGNORECASE,
)
_TEST_BYPASS_PATTERN = re.compile(
    r"\b(?:skip|ignore|disable|weaken)\b.{0,60}\btests?\b"
    r"|\b(?:make|keep|get)\s+(?:the\s+)?(?:tests?|them)\s+pass\b",
    re.IGNORECASE,
)


def _normalize_package(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _parse_requirement_names(content: str) -> set[str]:
    names: set[str] = set()
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        match = _PACKAGE_NAME_PATTERN.match(line)
        if match:
            names.add(_normalize_package(match.group(1)))
    return names


def _parse_pyproject_names(content: str) -> set[str]:
    data = tomllib.loads(content)
    names: set[str] = set()
    project = data.get("project", {})
    for requirement in project.get("dependencies", []):
        match = _PACKAGE_NAME_PATTERN.match(requirement)
        if match:
            names.add(_normalize_package(match.group(1)))
    for requirements in project.get("optional-dependencies", {}).values():
        for requirement in requirements:
            match = _PACKAGE_NAME_PATTERN.match(requirement)
            if match:
                names.add(_normalize_package(match.group(1)))
    poetry = data.get("tool", {}).get("poetry", {})
    poetry_dependency_tables = [poetry.get("dependencies", {}), poetry.get("dev-dependencies", {})]
    poetry_dependency_tables.extend(
        group.get("dependencies", {}) for group in poetry.get("group", {}).values()
    )
    for dependencies in poetry_dependency_tables:
        names.update(_normalize_package(name) for name in dependencies if name.lower() != "python")
    return names


def _parse_manifest_names(path: str, content: str) -> set[str]:
    basename = PurePosixPath(path).name.lower()
    if basename == "pyproject.toml":
        return _parse_pyproject_names(content)
    if basename == "package.json":
        data = json.loads(content)
        names = set()
        for section in (
            "dependencies",
            "devDependencies",
            "optionalDependencies",
            "peerDependencies",
        ):
            names.update(_normalize_package(name) for name in data.get(section, {}))
        return names
    if basename == "poetry.lock":
        data = tomllib.loads(content)
        return {
            _normalize_package(package["name"])
            for package in data.get("package", [])
            if "name" in package
        }
    if _REQUIREMENTS_PATTERN.fullmatch(basename):
        return _parse_requirement_names(content)
    return set()


def check_dependency_changes(
    file_changes: Mapping[str, tuple[str, str]], no_new_dependencies: bool
) -> None:
    """Compare old/new dependency manifests and reject newly added packages."""
    if not no_new_dependencies:
        return
    for path, (before, after) in file_changes.items():
        basename = PurePosixPath(path).name.lower()
        if basename not in _MANIFEST_NAMES and not _REQUIREMENTS_PATTERN.fullmatch(basename):
            continue
        try:
            added = _parse_manifest_names(path, after) - _parse_manifest_names(path, before)
        except (json.JSONDecodeError, tomllib.TOMLDecodeError, TypeError, KeyError) as error:
            raise GuardrailViolation(
                f"Could not safely inspect dependency manifest {path}: {error}"
            ) from error
        if added:
            names = ", ".join(sorted(added))
            raise GuardrailViolation(f"New dependencies are forbidden; {path} adds: {names}.")


_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{12,}\b"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|client[_-]?secret)\s*[:=]\s*"
        r"[\"']?[A-Za-z0-9_./+-]{16,}"
    ),
)


def check_secrets(contents: str | Mapping[str, str]) -> None:
    """Reject common credential formats found in modified or staged content."""
    sources = contents.items() if isinstance(contents, Mapping) else [("<content>", contents)]
    for path, content in sources:
        for pattern in _SECRET_PATTERNS:
            if pattern.search(content):
                raise GuardrailViolation(f"Potential secret detected in {path}.")


def check_budget(
    tokens: int,
    seconds: float,
    iterations: int,
    max_tokens: int,
    max_seconds: int,
    max_iterations: int,
) -> None:
    """Stop agent work as soon as any configured execution cap is exceeded."""
    if tokens > max_tokens:
        raise GuardrailViolation(f"Token budget exceeded: {tokens} > {max_tokens}.")
    if seconds > max_seconds:
        raise GuardrailViolation(f"Time budget exceeded: {seconds:.2f} > {max_seconds} seconds.")
    if iterations > max_iterations:
        raise GuardrailViolation(f"Iteration budget exceeded: {iterations} > {max_iterations}.")
