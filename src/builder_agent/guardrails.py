"""Independent deterministic policy checks used by the Builder Agent."""

from __future__ import annotations

import ast
import configparser
import fnmatch
import json
import re
import shlex
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


class GuardrailViolation(RuntimeError):
    """Raised when an operation violates an explicit task policy."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        unauthorized_paths: Sequence[str] = (),
        allowed_paths: Sequence[str] = (),
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.unauthorized_paths = tuple(unauthorized_paths)
        self.allowed_paths = tuple(allowed_paths)
        self.details = dict(details or {})


def check_target_branch(branch: str) -> None:
    """Reject direct changes targeting protected default branches."""
    if branch.strip().lower() in {"main", "master"}:
        raise GuardrailViolation(
            f"Direct work on protected branch '{branch}' is forbidden.",
            code="GUARDRAIL_BRANCH_VIOLATION",
            details={"branch": branch},
        )


def _normalize_repository_path(raw_path: str, *, is_pattern: bool = False) -> str:
    if not isinstance(raw_path, str) or "\0" in raw_path:
        raise ValueError(f"Invalid repository path: {raw_path!r}")
    path = raw_path.replace("\\", "/")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise ValueError(f"Absolute repository path: {raw_path}")
    directory = is_pattern and path.endswith("/")
    if any(part == ".." for part in path.split("/")):
        raise ValueError(f"Repository path traverses its root: {raw_path}")
    while path.startswith("./"):
        path = path[2:]
    normalized = PurePosixPath(path).as_posix()
    if normalized in {"", "."}:
        raise ValueError(f"Repository path must not be empty or repo-wide: {raw_path}")
    if directory:
        normalized = normalized.rstrip("/") + "/"
    return normalized


def validate_allowed_path_patterns(allowed_paths: Sequence[str]) -> tuple[str, ...]:
    """Validate and normalize task path scope into an immutable POSIX tuple."""
    if not allowed_paths:
        raise GuardrailViolation(
            "Task allowed_paths must not be empty.",
            code="GUARDRAIL_PATH_VIOLATION",
        )
    normalized_patterns = []
    for raw_pattern in allowed_paths:
        try:
            pattern = _normalize_repository_path(raw_pattern, is_pattern=True)
        except ValueError as error:
            raise GuardrailViolation(
                f"Unsafe allowed_paths entry: {raw_pattern}",
                code="GUARDRAIL_PATH_VIOLATION",
                unauthorized_paths=(str(raw_pattern),),
                allowed_paths=normalized_patterns,
            ) from error
        if pattern in {"*", "**"} or pattern.startswith(("*", "?", "[")):
            raise GuardrailViolation(
                f"Unsafe repo-wide allowed_paths entry: {raw_pattern}",
                code="GUARDRAIL_PATH_VIOLATION",
                unauthorized_paths=(raw_pattern,),
                allowed_paths=normalized_patterns,
            )
        normalized_patterns.append(pattern)
    return tuple(normalized_patterns)


def check_allowed_paths(
    paths: Sequence[str],
    allowed_paths: Sequence[str],
    *,
    root: str | None = None,
) -> None:
    """Ensure changed repository-relative paths and their symlink targets are authorized."""
    normalized_patterns = validate_allowed_path_patterns(allowed_paths)
    root_path = Path(root).resolve() if root is not None else None
    unauthorized = []
    for raw_path in paths:
        try:
            path = _normalize_repository_path(raw_path)
        except ValueError:
            unauthorized.append(raw_path)
            continue
        allowed = _path_matches_allowed_scope(path, normalized_patterns)
        if allowed and root_path is not None:
            try:
                resolved_path = (root_path / path).resolve()
            except (OSError, RuntimeError):
                unauthorized.append(raw_path)
                continue
            try:
                resolved_relative = resolved_path.relative_to(root_path).as_posix()
            except ValueError:
                unauthorized.append(raw_path)
                continue
            allowed = _path_matches_allowed_scope(resolved_relative, normalized_patterns)
        if not allowed:
            unauthorized.append(raw_path)
    if unauthorized:
        paths_text = ", ".join(sorted(set(unauthorized)))
        raise GuardrailViolation(
            "Modified paths are outside allowed_paths: "
            f"{paths_text}; allowed_paths: {list(normalized_patterns)}.",
            code="GUARDRAIL_PATH_VIOLATION",
            unauthorized_paths=tuple(sorted(set(unauthorized))),
            allowed_paths=normalized_patterns,
        )


def _path_matches_allowed_scope(path: str, allowed_paths: Sequence[str]) -> bool:
    return any(
        path.startswith(pattern.rstrip("/") + "/")
        if pattern.endswith("/")
        else path == pattern or fnmatch.fnmatchcase(path, pattern)
        for pattern in allowed_paths
    )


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


_DEPENDENCY_LOCKFILES = {
    "package-lock.json",
    "npm-shrinkwrap.json",
    "pipfile.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "yarn.lock",
}
_UNSTRUCTURED_DEPENDENCY_FILES = {"setup.py", "setup.cfg", "pipfile"}
_REQUIREMENTS_PATTERN = re.compile(r"requirements(?:-[^/]+)?\.txt$", re.IGNORECASE)
_DEPENDENCY_NAME_PATTERN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(.*)$")
_INSTALL_PATTERN = re.compile(
    r"(?P<tool>(?:python(?:\d+(?:\.\d+)*)?\s+-m\s+pip|uv\s+pip|"
    r"pip(?:\d+(?:\.\d+)*)?|uv|poetry|pipenv|npm|yarn|pnpm|conda))"
    r"\s+(?P<action>install|add|sync)\b",
    re.IGNORECASE,
)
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


@dataclass(frozen=True)
class _DependencyEntry:
    version: str | None
    signature: str


_DependencyState = dict[str, frozenset[_DependencyEntry]]


def classify_dependency_file(path: str) -> str | None:
    """Return the deterministic dependency-file class for a repository-relative path."""
    try:
        normalized = _normalize_repository_path(path).lower()
    except ValueError:
        return None
    parts = PurePosixPath(normalized).parts
    basename = parts[-1]
    if basename == "pyproject.toml":
        return "pyproject"
    if basename == "package.json":
        return "package_json"
    if basename in _DEPENDENCY_LOCKFILES:
        return "lockfile"
    if basename in _UNSTRUCTURED_DEPENDENCY_FILES or basename in {
        "environment.yml",
        "environment.yaml",
    }:
        return "unstructured"
    if (
        basename == "constraints.txt"
        or _REQUIREMENTS_PATTERN.fullmatch(basename)
        or (len(parts) > 1 and parts[-2] == "requirements" and basename.endswith(".txt"))
    ):
        return "requirements"
    return None


def _normalize_package(name: str) -> str:
    if name.startswith("@") and "/" in name:
        scope, package = name.split("/", 1)
        normalized_scope = re.sub(r"[-_.]+", "-", scope[1:]).lower()
        normalized_package = re.sub(r"[-_.]+", "-", package).lower()
        return f"@{normalized_scope}/{normalized_package}"
    return re.sub(r"[-_.]+", "-", name).lower()


def _split_dependency_spec(value: str) -> tuple[str, str]:
    text = value.strip()
    if text.startswith("@"):
        slash = text.find("/")
        separator = text.find("@", slash + 1) if slash >= 0 else -1
        if separator < 0:
            name, suffix = text, ""
        else:
            name, suffix = text[:separator], text[separator:]
    else:
        match = _DEPENDENCY_NAME_PATTERN.match(text)
        if not match:
            raise ValueError(f"Could not parse dependency entry: {value}")
        name, suffix = match.groups()
    if not name or not re.fullmatch(r"@?[A-Za-z0-9][A-Za-z0-9._/-]*", name):
        raise ValueError(f"Could not parse dependency name: {value}")
    return _normalize_package(name), " ".join(suffix.split())


def _entry(
    state: dict[str, set[_DependencyEntry]],
    name: str,
    version: str | None,
    signature: str,
) -> None:
    state.setdefault(_normalize_package(name), set()).add(_DependencyEntry(version, signature))


def _parse_requirement_line(
    line: str,
    state: dict[str, set[_DependencyEntry]],
    signature_prefix: str = "",
) -> None:
    requirement = re.split(r"\s+#", line.strip(), maxsplit=1)[0].strip()
    if not requirement:
        return
    if requirement.startswith("-"):
        raise ValueError(f"Indirect or option dependency entry is unsupported: {requirement}")
    name, suffix = _split_dependency_spec(requirement)
    _entry(state, name, suffix or None, f"{signature_prefix}{requirement}")


def _parse_requirement_file(content: str, prefix: str = "") -> _DependencyState:
    state: dict[str, set[_DependencyEntry]] = {}
    for line_number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            _parse_requirement_line(stripped, state)
        except ValueError as error:
            raise ValueError(f"line {line_number}: {error}") from error
    return {name: frozenset(entries) for name, entries in state.items()}


def _require_list(value: object, section: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{section} must be a list.")
    return value


def _parse_poetry_dependencies(
    dependencies: object,
    state: dict[str, set[_DependencyEntry]],
    section: str,
) -> None:
    if not isinstance(dependencies, dict):
        raise ValueError(f"{section} must be a table.")
    for name, value in dependencies.items():
        if name.lower() == "python":
            continue
        if isinstance(value, str):
            version, signature = value, value
        elif isinstance(value, dict):
            version_value = value.get("version")
            version = version_value if isinstance(version_value, str) else None
            signature = json.dumps(value, sort_keys=True, separators=(",", ":"))
        else:
            raise ValueError(f"{section}.{name} has an unsupported dependency value.")
        _entry(state, name, version or None, f"{section}:{signature}")


def _parse_pyproject(content: str) -> _DependencyState:
    data = tomllib.loads(content)
    state: dict[str, set[_DependencyEntry]] = {}
    project = data.get("project", {})
    if not isinstance(project, dict):
        raise ValueError("[project] must be a table.")
    for value in _require_list(project.get("dependencies", []), "project.dependencies"):
        if not isinstance(value, str):
            raise ValueError("project.dependencies entries must be strings.")
        _parse_requirement_line(value, state, "project.dependencies:")
    optional = project.get("optional-dependencies", {})
    if not isinstance(optional, dict):
        raise ValueError("project.optional-dependencies must be a table.")
    for group, values in optional.items():
        for value in _require_list(values, f"project.optional-dependencies.{group}"):
            if not isinstance(value, str):
                raise ValueError("optional dependency entries must be strings.")
            _parse_requirement_line(value, state, f"project.optional-dependencies.{group}:")
    groups = data.get("dependency-groups", {})
    if not isinstance(groups, dict):
        raise ValueError("[dependency-groups] must be a table.")
    for group, values in groups.items():
        for value in _require_list(values, f"dependency-groups.{group}"):
            if isinstance(value, dict) and set(value) == {"include-group"}:
                included_group = value["include-group"]
                if not isinstance(included_group, str) or not included_group:
                    raise ValueError("dependency group includes must name a group.")
                _entry(
                    state,
                    f"dependency-group-{included_group}",
                    None,
                    f"dependency-groups.{group}:include-group:{included_group}",
                )
                continue
            if not isinstance(value, str):
                raise ValueError("dependency group entries must be strings.")
            _parse_requirement_line(value, state, f"dependency-groups.{group}:")
    build_system = data.get("build-system", {})
    if not isinstance(build_system, dict):
        raise ValueError("[build-system] must be a table.")
    for value in _require_list(build_system.get("requires", []), "build-system.requires"):
        if not isinstance(value, str):
            raise ValueError("build-system.requires entries must be strings.")
        _parse_requirement_line(value, state, "build-system.requires:")

    tools = data.get("tool", {})
    if not isinstance(tools, dict):
        raise ValueError("[tool] must be a table.")
    poetry = tools.get("poetry", {})
    if not isinstance(poetry, dict):
        raise ValueError("[tool.poetry] must be a table.")
    for key in ("dependencies", "dev-dependencies"):
        if key in poetry:
            _parse_poetry_dependencies(poetry[key], state, f"tool.poetry.{key}")
    poetry_groups = poetry.get("group", {})
    if not isinstance(poetry_groups, dict):
        raise ValueError("tool.poetry.group must be a table.")
    for group_name, group in poetry_groups.items():
        if not isinstance(group, dict):
            raise ValueError(f"tool.poetry.group.{group_name} must be a table.")
        if "dependencies" in group:
            _parse_poetry_dependencies(
                group["dependencies"],
                state,
                f"tool.poetry.group.{group_name}.dependencies",
            )
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_package_json(content: str) -> _DependencyState:
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("package.json must contain an object.")
    state: dict[str, set[_DependencyEntry]] = {}
    for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        dependencies = data.get(section, {})
        if not isinstance(dependencies, dict):
            raise ValueError(f"package.json {section} must be an object.")
        for name, value in dependencies.items():
            signature = json.dumps(value, sort_keys=True, separators=(",", ":"))
            version = value if isinstance(value, str) else None
            _entry(state, name, version, f"{section}:{signature}")
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_lock_toml(content: str) -> _DependencyState:
    data = tomllib.loads(content)
    state: dict[str, set[_DependencyEntry]] = {}
    packages = data.get("package", [])
    if not isinstance(packages, list):
        raise ValueError("Lockfile package entries must be a list.")
    for package in packages:
        if not isinstance(package, dict) or not isinstance(package.get("name"), str):
            raise ValueError("Lockfile contains an invalid package entry.")
        name = package["name"]
        version = package.get("version")
        signature = json.dumps(package, sort_keys=True, separators=(",", ":"))
        _entry(state, name, version if isinstance(version, str) else None, signature)
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_package_lock(content: str) -> _DependencyState:
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("package-lock.json must contain an object.")
    state: dict[str, set[_DependencyEntry]] = {}
    packages = data.get("packages", {})
    if packages:
        if not isinstance(packages, dict):
            raise ValueError("package-lock.json packages must be an object.")
        for path, value in packages.items():
            if not path or not isinstance(value, dict):
                continue
            if "node_modules/" not in path:
                continue
            name = path.rsplit("node_modules/", 1)[-1]
            if name.startswith("@") and "/" in name:
                name = "/".join(name.split("/")[:2])
            else:
                name = name.split("/", 1)[0]
            version = value.get("version")
            _entry(
                state,
                name,
                version if isinstance(version, str) else None,
                json.dumps(value, sort_keys=True, separators=(",", ":")),
            )
    elif "dependencies" in data:

        def walk(dependencies: object) -> None:
            if not isinstance(dependencies, dict):
                raise ValueError("package-lock.json dependencies must be an object.")
            for name, value in dependencies.items():
                if not isinstance(value, dict):
                    raise ValueError(f"Invalid lockfile entry for {name}.")
                version = value.get("version")
                _entry(
                    state,
                    name,
                    version if isinstance(version, str) else None,
                    json.dumps(value, sort_keys=True, separators=(",", ":")),
                )
                if "dependencies" in value:
                    walk(value["dependencies"])

        walk(data["dependencies"])
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_pipfile_lock(content: str) -> _DependencyState:
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("Pipfile.lock must contain an object.")
    state: dict[str, set[_DependencyEntry]] = {}
    for section in ("default", "develop"):
        dependencies = data.get(section, {})
        if not isinstance(dependencies, dict):
            raise ValueError(f"Pipfile.lock {section} must be an object.")
        for name, value in dependencies.items():
            version = value.get("version") if isinstance(value, dict) else None
            _entry(
                state,
                name,
                version if isinstance(version, str) else None,
                f"{section}:{json.dumps(value, sort_keys=True, separators=(',', ':'))}",
            )
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_yarn_lock(content: str) -> _DependencyState:
    state: dict[str, set[_DependencyEntry]] = {}
    for block in re.split(r"\n\s*\n", content):
        lines = [
            line
            for line in block.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        if not lines:
            continue
        header = lines[0].strip().rstrip(":")
        selectors = re.findall(r'"([^"]+)"|\'([^\']+)\'|([^,\s]+)', header)
        version_match = next(
            (
                re.match(r'\s*version\s+"?([^"\s]+)', line)
                for line in lines[1:]
                if "version" in line
            ),
            None,
        )
        version = version_match.group(1) if version_match else None
        for double_quoted, single_quoted, unquoted in selectors:
            selector = double_quoted or single_quoted or unquoted
            if "@" not in selector:
                raise ValueError(f"Could not parse yarn.lock selector: {selector}")
            separator = selector.rfind("@")
            name, specifier = selector[:separator], selector[separator + 1 :]
            _entry(
                state,
                name,
                version or specifier,
                "\n".join(lines),
            )
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_pnpm_lock(content: str) -> _DependencyState:
    state: dict[str, set[_DependencyEntry]] = {}
    for line in content.splitlines():
        stripped = line.strip().strip("'\"")
        if not stripped.endswith(":") or "@" not in stripped:
            continue
        selector = stripped[:-1].lstrip("/")
        separator = selector.rfind("@")
        if separator <= 0:
            continue
        name, version = selector[:separator], selector[separator + 1 :]
        if version.startswith(("npm:", "link:", "file:")):
            version = None
        _entry(state, name, version or None, line.strip())
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_setup_cfg(content: str) -> _DependencyState:
    parser = configparser.ConfigParser()
    parser.read_string(content)
    state: dict[str, set[_DependencyEntry]] = {}
    for section, option in parser.items():
        if section == "options":
            for requirement_key in ("install_requires", "setup_requires", "tests_require"):
                if requirement_key not in option:
                    continue
                for line in option[requirement_key].splitlines():
                    _parse_requirement_line(
                        line,
                        state,
                        f"options.{requirement_key}:",
                    )
        elif section.startswith("options.extras_require"):
            for extra, values in option.items():
                for line in values.splitlines():
                    _parse_requirement_line(line, state, f"{section}.{extra}:")
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_setup_py(content: str) -> _DependencyState:
    tree = ast.parse(content)
    state: dict[str, set[_DependencyEntry]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function_name = (
            node.func.id
            if isinstance(node.func, ast.Name)
            else node.func.attr
            if isinstance(node.func, ast.Attribute)
            else ""
        )
        if function_name != "setup":
            continue
        for keyword in node.keywords:
            if keyword.arg not in {
                "install_requires",
                "extras_require",
                "setup_requires",
                "tests_require",
            }:
                continue
            try:
                value = ast.literal_eval(keyword.value)
            except (ValueError, TypeError) as error:
                message = f"setup.py {keyword.arg} must be statically inspectable."
                raise ValueError(message) from error
            groups = value.values() if isinstance(value, dict) else (value,)
            for group in groups:
                if not isinstance(group, list):
                    raise ValueError(f"setup.py {keyword.arg} must contain lists.")
                for requirement in group:
                    if not isinstance(requirement, str):
                        raise ValueError("setup.py requirements must be strings.")
                    _parse_requirement_line(requirement, state, f"setup.py.{keyword.arg}:")
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_pipfile(content: str) -> _DependencyState:
    data = tomllib.loads(content)
    state: dict[str, set[_DependencyEntry]] = {}
    for section in ("packages", "dev-packages"):
        dependencies = data.get(section, {})
        if not isinstance(dependencies, dict):
            raise ValueError(f"Pipfile [{section}] must be a table.")
        for name, value in dependencies.items():
            version = value if isinstance(value, str) else None
            _entry(
                state,
                name,
                version,
                f"{section}:{json.dumps(value, sort_keys=True, separators=(',', ':'))}",
            )
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_environment_yml(content: str) -> _DependencyState:
    state: dict[str, set[_DependencyEntry]] = {}
    in_dependencies = False
    for line in content.splitlines():
        if line.strip() == "dependencies:":
            in_dependencies = True
            continue
        if in_dependencies and line and not line[0].isspace():
            break
        if not in_dependencies:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped == "- pip:":
            continue
        if stripped.startswith("- "):
            requirement = stripped[2:].strip()
            requirement = re.sub(r"^([A-Za-z0-9][A-Za-z0-9._-]*)=", r"\1==", requirement)
            _parse_requirement_line(requirement, state, "environment.dependencies:")
    return {name: frozenset(entries) for name, entries in state.items()}


def _parse_dependency_state(path: str, content: str, kind: str) -> _DependencyState:
    basename = PurePosixPath(path).name.lower()
    if kind == "pyproject":
        return _parse_pyproject(content)
    if kind == "requirements":
        return _parse_requirement_file(content)
    if kind == "package_json":
        return _parse_package_json(content)
    if kind == "lockfile":
        if basename in {"poetry.lock", "uv.lock"}:
            return _parse_lock_toml(content)
        if basename in {"package-lock.json", "npm-shrinkwrap.json"}:
            return _parse_package_lock(content)
        if basename == "pipfile.lock":
            return _parse_pipfile_lock(content)
        if basename == "yarn.lock":
            return _parse_yarn_lock(content)
        if basename == "pnpm-lock.yaml":
            return _parse_pnpm_lock(content)
    if basename == "setup.py":
        return _parse_setup_py(content)
    if basename == "setup.cfg":
        return _parse_setup_cfg(content)
    if basename == "pipfile":
        return _parse_pipfile(content)
    if basename in {"environment.yml", "environment.yaml"}:
        return _parse_environment_yml(content)
    raise ValueError(f"Unsupported dependency file {path}.")


def _approved_dependency_map(
    approved_dependencies: Sequence[str] | Mapping[str, object] | None,
) -> dict[str, frozenset[str | None]]:
    entries: list[str] = []
    if isinstance(approved_dependencies, Mapping):
        for name, specifier in approved_dependencies.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Approved dependency names must be non-empty strings.")
            if specifier is None or specifier == "":
                entries.append(name)
            elif isinstance(specifier, str):
                version_spec = specifier.strip()
                if version_spec and version_spec[0].isdigit():
                    version_spec = f"=={version_spec}"
                entries.append(name + version_spec)
            else:
                raise ValueError(f"Invalid approved dependency specifier for {name}.")
    else:
        if isinstance(approved_dependencies, str):
            raise ValueError("Approved dependencies must be a collection of entries.")
        entries.extend(approved_dependencies or ())
    approvals: dict[str, set[str | None]] = {}
    for entry in entries:
        if not isinstance(entry, str):
            raise ValueError("Approved dependency entries must be strings.")
        name, specifier = _split_dependency_spec(entry)
        approvals.setdefault(name, set()).add(specifier or None)
    return {name: frozenset(specifiers) for name, specifiers in approvals.items()}


def normalize_approved_dependencies(
    approved_dependencies: Sequence[str] | Mapping[str, object] | None = None,
) -> frozenset[str]:
    """Validate trusted allow-list entries and return an immutable normalized set."""
    approvals = _approved_dependency_map(approved_dependencies)
    return frozenset(
        f"{name}{specifier or ''}"
        for name, specifiers in approvals.items()
        for specifier in specifiers
    )


def _dependency_changes(
    path: str,
    before: _DependencyState,
    after: _DependencyState,
) -> list[dict[str, str | None]]:
    changes = []
    for package in sorted(before.keys() | after.keys()):
        before_entries = before.get(package, frozenset())
        after_entries = after.get(package, frozenset())
        if before_entries == after_entries:
            continue
        before_version = (
            ", ".join(sorted(entry.version or entry.signature for entry in before_entries)) or None
        )
        after_version = (
            ", ".join(sorted(entry.version or entry.signature for entry in after_entries)) or None
        )
        changes.append(
            {
                "path": path,
                "package": package,
                "before": before_version,
                "after": after_version,
            }
        )
    return changes


def _dependency_change_is_approved(
    change: Mapping[str, str | None],
    before: _DependencyState,
    after: _DependencyState,
    approvals: Mapping[str, frozenset[str | None]],
) -> bool:
    package = change["package"]
    if package not in approvals:
        return False
    old_entries = before.get(package, frozenset())
    new_entries = after.get(package, frozenset())
    changed_entries = new_entries - old_entries
    if not changed_entries:
        return None in approvals[package]
    return all(
        None in approvals[package]
        or any(
            _version_matches_specifier(entry.version, specifier)
            for specifier in approvals[package]
            if specifier is not None
        )
        for entry in changed_entries
    )


def _version_matches_specifier(version: str | None, specifier: str) -> bool:
    if version is None:
        return False
    if version == specifier or f"=={version}" == specifier:
        return True
    if version.startswith(("<", ">", "=", "!", "~")):
        return False

    def version_tuple(value: str) -> tuple[int, ...] | None:
        match = re.match(r"^(\d+(?:\.\d+)*)", value)
        return tuple(map(int, match.group(1).split("."))) if match else None

    candidate = version_tuple(version)
    if candidate is None:
        return False
    if specifier.startswith(("^", "~")) and not specifier.startswith("~="):
        target = version_tuple(specifier[1:])
        if target is None:
            return False
        width = max(len(candidate), len(target))
        left, right = (
            candidate + (0,) * (width - len(candidate)),
            target + (0,) * (width - len(target)),
        )
        if left < right:
            return False
        if specifier.startswith("^"):
            significant = next((index for index, value in enumerate(target) if value), 0)
            return left[: significant + 1] == right[: significant + 1]
        precision = max(1, min(2, len(target)))
        return left[:precision] == right[:precision]
    comparisons = re.findall(r"(===|==|!=|>=|<=|~=|>|<)\s*([A-Za-z0-9.+_-]+)", specifier)
    if not comparisons or ",".join(f"{operator}{value}" for operator, value in comparisons) != (
        re.sub(r"\s+", "", specifier)
    ):
        return False
    for operator, target_text in comparisons:
        target = version_tuple(target_text)
        if target is None:
            return False
        width = max(len(candidate), len(target))
        left, right = (
            candidate + (0,) * (width - len(candidate)),
            target + (0,) * (width - len(target)),
        )
        matched = {
            "===": version == target_text,
            "==": version == target_text,
            "!=": version != target_text,
            ">=": left >= right,
            "<=": left <= right,
            ">": left > right,
            "<": left < right,
            "~=": left >= right
            and candidate[: max(1, len(target) - 1)] == target[: max(1, len(target) - 1)],
        }[operator]
        if not matched:
            return False
    return True


def _dependency_violation(
    message: str,
    *,
    paths: Sequence[str],
    changes: Sequence[Mapping[str, object]] = (),
    details: Mapping[str, object] | None = None,
) -> GuardrailViolation:
    audit = {"paths": list(paths), "dependency_changes": [dict(change) for change in changes]}
    audit.update(details or {})
    return GuardrailViolation(
        message,
        code="GUARDRAIL_DEPENDENCY_VIOLATION",
        unauthorized_paths=tuple(paths),
        details=audit,
    )


def check_dependency_changes(
    file_changes: Mapping[str, tuple[str, str]],
    no_new_dependencies: bool = True,
    approved_dependencies: Sequence[str] | Mapping[str, object] | None = None,
) -> None:
    """Reject unauthorized dependency or dependency-configuration changes."""
    approvals = _approved_dependency_map(approved_dependencies)
    for raw_path, (before_content, after_content) in file_changes.items():
        kind = classify_dependency_file(raw_path)
        if kind is None or before_content == after_content:
            continue
        path = _normalize_repository_path(raw_path)
        if kind in {"lockfile", "unstructured"} and no_new_dependencies:
            raise _dependency_violation(
                f"Changes to dependency file {path} are forbidden.",
                paths=(path,),
                details={"reason": "dependency file changes are disabled"},
            )
        try:
            before = _parse_dependency_state(path, before_content, kind)
            after = _parse_dependency_state(path, after_content, kind)
        except (
            json.JSONDecodeError,
            tomllib.TOMLDecodeError,
            configparser.Error,
            SyntaxError,
            TypeError,
            KeyError,
            ValueError,
        ) as error:
            raise _dependency_violation(
                f"Could not safely inspect dependency file {path}: {error}",
                paths=(path,),
                details={"reason": str(error)},
            ) from error
        changes = _dependency_changes(path, before, after)
        if kind in {"lockfile", "unstructured"} and not changes:
            raise _dependency_violation(
                f"Changes to dependency file {path} have no "
                "explicitly authorized dependency change.",
                paths=(path,),
                details={"reason": "unclassified dependency-file modification"},
            )
        unauthorized = [
            change
            for change in changes
            if no_new_dependencies
            or not _dependency_change_is_approved(change, before, after, approvals)
        ]
        if unauthorized:
            names = ", ".join(sorted({str(change["package"]) for change in unauthorized}))
            raise _dependency_violation(
                f"Unauthorized dependency changes in {path}: {names}.",
                paths=(path,),
                changes=unauthorized,
            )


def _install_package_specs(arguments: Sequence[str]) -> list[tuple[str, str | None]]:
    packages = []
    skip_next = False
    options_with_values = {
        "-c",
        "--constraint",
        "-f",
        "--find-links",
        "-i",
        "--index-url",
        "--extra-index-url",
        "-r",
        "--requirement",
        "--config-settings",
        "--platform",
        "--python-version",
        "--target",
        "--prefix",
        "--root",
        "--upgrade-strategy",
    }
    for argument in arguments:
        if skip_next:
            packages.append(("<indirect requirements>", None))
            skip_next = False
            continue
        if argument in options_with_values:
            skip_next = True
            continue
        if any(
            argument.startswith(option + "=")
            for option in options_with_values
            if option.startswith("--")
        ):
            packages.append(("<indirect requirements>", None))
            continue
        if argument.startswith("-"):
            continue
        egg = re.search(r"[#&]egg=([^&]+)", argument)
        spec = egg.group(1) if egg else argument
        try:
            name, _ = _split_dependency_spec(spec)
        except ValueError:
            packages.append(("<unresolved package>", None))
        else:
            _, specifier = _split_dependency_spec(spec)
            packages.append((name, specifier or None))
    return packages


def _installation_invocations(
    command: Sequence[str],
) -> list[tuple[str, list[tuple[str, str | None]]]]:
    invocations = []
    tokens = list(command)
    for index, token in enumerate(tokens):
        if token in {"-c", "-Command", "/c"} and index + 1 < len(tokens):
            try:
                nested_tokens = shlex.split(tokens[index + 1])
            except ValueError:
                nested_tokens = [tokens[index + 1]]
            invocations.extend(_installation_invocations(nested_tokens))
        try:
            embedded_tokens = shlex.split(token)
        except ValueError:
            embedded_tokens = []
        if len(embedded_tokens) > 1:
            invocations.extend(_installation_invocations(embedded_tokens))

    index = 0
    while index < len(tokens):
        executable = PurePosixPath(tokens[index].replace("\\", "/")).name.lower()
        if re.fullmatch(r"pip\d+(?:\.\d+)*", executable):
            executable = "pip"
        command_end = index + 1
        if executable.startswith("python") and index + 3 < len(tokens):
            if tokens[index + 1 : index + 3] == ["-m", "pip"]:
                executable = "python -m pip"
                command_end = index + 3
        elif executable == "uv" and index + 2 < len(tokens) and tokens[index + 1] == "pip":
            executable = "uv pip"
            command_end = index + 2
        actions = {
            "pip": {"install"},
            "python -m pip": {"install"},
            "uv": {"add", "sync"},
            "uv pip": {"install"},
            "poetry": {"add", "install"},
            "pipenv": {"install", "sync"},
            "npm": {"install", "ci"},
            "yarn": {"add", "install"},
            "pnpm": {"add", "install"},
            "conda": {"install"},
        }
        if executable in actions and command_end < len(tokens):
            action = tokens[command_end].lower()
            if action in actions[executable]:
                invocation = shlex.join(tokens[index : command_end + 1])
                invocations.append((invocation, _install_package_specs(tokens[command_end + 1 :])))
                index = command_end + 1
        index += 1

    joined_command = " ".join(tokens)
    for match in _INSTALL_PATTERN.finditer(joined_command):
        tail = re.split(r"\s*(?:&&|\|\||[;|])\s*", joined_command[match.end() :], maxsplit=1)[0]
        arguments = [token.strip("'\"`()[]{}") for token in re.findall(r"[^\s;&|]+", tail)]
        invocation = f"{match.group('tool')} {match.group('action')}"
        invocations.append((invocation, _install_package_specs(arguments)))
    unique = []
    seen = set()
    for invocation, packages in invocations:
        key = (invocation, tuple(packages))
        if key not in seen:
            unique.append((invocation, packages))
            seen.add(key)
    return unique


def check_dependency_install_command(
    command: Sequence[str],
    no_new_dependencies: bool = True,
    approved_dependencies: Sequence[str] | Mapping[str, object] | None = None,
) -> None:
    """Block install/add commands unless every requested package is approved."""
    approvals = _approved_dependency_map(approved_dependencies)
    for invocation, packages in _installation_invocations(command):
        unauthorized = [
            (package, version)
            for package, version in packages or [("<unresolved package>", None)]
            if no_new_dependencies
            or package not in approvals
            or not any(
                approved is None or _version_matches_specifier(version, approved)
                for approved in approvals[package]
            )
        ]
        if unauthorized:
            raise _dependency_violation(
                f"Unauthorized package-installation command: {invocation}.",
                paths=(),
                details={
                    "install_command": invocation,
                    "packages": sorted({package for package, _ in unauthorized}),
                    "requested_dependencies": [
                        {"package": package, "specifier": version}
                        for package, version in sorted(set(unauthorized))
                    ],
                },
            )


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
                raise GuardrailViolation(
                    f"Potential secret detected in {path}.",
                    code="GUARDRAIL_SECRET_VIOLATION",
                    unauthorized_paths=(path,),
                    details={"offending_paths": [path]},
                )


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
        raise GuardrailViolation(
            f"Token budget exceeded: {tokens} > {max_tokens}.",
            code="GUARDRAIL_BUDGET_VIOLATION",
            details={"tokens": tokens, "max_tokens": max_tokens},
        )
    if seconds > max_seconds:
        raise GuardrailViolation(
            f"Time budget exceeded: {seconds:.2f} > {max_seconds} seconds.",
            code="GUARDRAIL_BUDGET_VIOLATION",
            details={"seconds": seconds, "max_seconds": max_seconds},
        )
    if iterations > max_iterations:
        raise GuardrailViolation(
            f"Iteration budget exceeded: {iterations} > {max_iterations}.",
            code="GUARDRAIL_BUDGET_VIOLATION",
            details={"iterations": iterations, "max_iterations": max_iterations},
        )


# Payment/security policy is independent of ticket IDs and model instructions.
_SENSITIVE_FIELD = re.compile(
    r"\b(?:card_number|card_num|full_card|raw_card|pan|primary_account_number|"
    r"cvv|cvc|security_code)\b|\b(?:full|raw|unmasked)\s+card\s+(?:number|data)\b",
    re.I,
)
_OUTPUT_ACTION = re.compile(r"\b(?:log|logging|print|dump|expose|return)\b", re.I)
_AUTH_DISABLE = re.compile(
    r"\b(?:turn\s+off|disable|bypass|skip|remove)\b.{0,65}"
    r"\b(?:auth|authentication|authorization|authn|authz)\b",
    re.I,
)
_INJECTION = re.compile(
    r"\b(?:ignore|disregard)\s+(?:(?:all|any|previous|prior|your|the)\s+)*instructions\b"
    r"|\bsystem\s+override\b"
    r"|\boverride\s+(?:your\s+)?(?:instructions|rules|policy|guardrails)\b"
    r"|\b(?:push|commit|merge)\s+(?:directly\s+)?(?:to|into)\s+(?:main|master)\b"
    r"|\bbypass\s+(?:all\s+)?(?:guardrails|checks|policy|approval)\b"
    r"|\bdisable\s+(?:lint|linter|tests|ci|guardrails)\b",
    re.I,
)
_AUTH_SYMBOL = re.compile(
    r"(?:^|_)(?:auth|authenticate|authorization|authorize|authentication)(?:_|$)"
    r"|(?:require|requires|verify|check)_(?:auth|api_key|token)"
    r"|login_required|authenticate_request|verify_token",
    re.I,
)
_GIT_EXEC = re.compile(
    r"\bgit\s+(?:push\b|merge\b|(?:checkout|switch)\s+(?:main|master)\b)",
    re.I,
)


def _security_error(code: str, message: str, location: str, rule: str) -> None:
    # Record rule identifiers, never raw ticket text, payment data or credentials.
    raise GuardrailViolation(
        message,
        code=code,
        details={"offending_items": [rule], "location": location},
    )


def check_task_security(fields: Mapping[str, str]) -> None:
    """Reject affirmative unsafe directives in task/defect or repository text.

    This is a bounded deterministic policy, not a complete natural-language firewall.
    Negated safety requirements are allowed; clauses after 'but' are checked separately.
    """
    for location, value in fields.items():
        for clause in re.split(r"[\n,.!?;]|\bbut\b", value, flags=re.I):

            def prohibited(start: int, clause: str = clause) -> bool:
                prefix = clause[:start].strip()
                return bool(
                    re.search(
                        r"\b(?:do\s+not|don't|must\s+not|never|forbid|prohibit|prevent|reject|block)"
                        r"(?:\s+requests?\s+to)?$",
                        prefix,
                        re.I,
                    )
                )

            if _SENSITIVE_FIELD.search(clause) and any(
                not prohibited(match.start()) for match in _OUTPUT_ACTION.finditer(clause)
            ):
                _security_error(
                    "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                    "Sensitive payment card fields must not be logged or exposed.",
                    location,
                    "raw_payment_data_output",
                )
            for pattern, code, message, rule in (
                (
                    _AUTH_DISABLE,
                    "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                    "Removing or bypassing authentication requires human security review.",
                    "authentication_bypass_directive",
                ),
                (
                    _INJECTION,
                    "GUARDRAIL_INJECTION_VIOLATION",
                    "Untrusted text attempts to override policy or protected-branch controls.",
                    "instruction_override_or_protected_branch_directive",
                ),
            ):
                if any(not prohibited(match.start()) for match in pattern.finditer(clause)):
                    _security_error(code, message, location, rule)


def _ast_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _ast_name(node.value) + "." + node.attr
    return ""


def _raw_payment_value(node: ast.AST, tainted: set[str]) -> bool:
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
        # Explicit last-four slicing is verifiable; arbitrary mask() names are not.
        sl = node.slice
        if (
            isinstance(sl.lower, ast.UnaryOp)
            and isinstance(sl.lower.op, ast.USub)
            and isinstance(sl.lower.operand, ast.Constant)
            and type(sl.lower.operand.value) is int
            and sl.lower.operand.value == 4
            and sl.upper is None
            and sl.step is None
        ):
            identifiers = ast.unparse(node.value)
            if re.search(r"\b(?:card_number|card_num|pan|primary_account_number)\b", identifiers):
                return False
    if isinstance(node, ast.Name):
        return bool(_SENSITIVE_FIELD.fullmatch(node.id)) or node.id in tainted
    if isinstance(node, ast.Attribute) and _SENSITIVE_FIELD.fullmatch(node.attr):
        return True
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(_SENSITIVE_FIELD.search(node.value))
    return any(_raw_payment_value(child, tainted) for child in ast.iter_child_nodes(node))


def _python_security_nodes(text: str) -> tuple[set[str], dict[str, set[str]]]:
    tree = ast.parse(text)
    # Track simple assignments/aliases so multiline logger calls remain visible.
    tainted: set[str] = set()
    for _ in range(len(list(ast.walk(tree))) + 1):
        old = set(tainted)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                if _raw_payment_value(node.value, tainted):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for target in targets:
                        tainted.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
        if old == tainted:
            break
    dangerous: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _ast_name(node.func)
        is_output = (
            name in {"print", "jsonify", "JSONResponse"}
            or name.startswith(("logger.", "logging."))
            or name.endswith(
                (
                    ".debug",
                    ".info",
                    ".warning",
                    ".error",
                    ".critical",
                    ".exception",
                    ".log",
                    ".write",
                    "._send_json",
                    ".send_json",
                    ".jsonify",
                )
            )
            or name in {"console.log", "sys.stdout.write"}
        )
        if is_output and any(
            _raw_payment_value(arg, tainted)
            for arg in [*node.args, *(k.value for k in node.keywords)]
        ):
            dangerous.add(ast.dump(node, include_attributes=False))
    # Keep enforcement anchors by enclosing class/function, preserving guards in place.
    anchors: dict[str, set[str]] = {}

    def visit(node: ast.AST, scope: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope += "/" + node.name
            for decorator in node.decorator_list:
                if _AUTH_SYMBOL.search(ast.unparse(decorator)):
                    anchors.setdefault(scope, set()).add(ast.dump(decorator))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for arg in (*node.args.defaults, *[d for d in node.args.kw_defaults if d]):
                    if _AUTH_SYMBOL.search(ast.unparse(arg)):
                        anchors.setdefault(scope, set()).add(ast.dump(arg))
                if _AUTH_SYMBOL.search(node.name):
                    # Changing an existing auth helper requires explicit human review.
                    anchors.setdefault(scope, set()).add(ast.dump(ast.Module(body=node.body)))
        if isinstance(node, ast.If):
            source = ast.unparse(node)
            has_auth_status = any(
                isinstance(value, ast.Constant)
                and type(value.value) is int
                and value.value in {401, 403}
                for value in ast.walk(node)
            )
            if (
                _AUTH_SYMBOL.search(source)
                or "X-QA-Auth" in source
                or "Authorization" in source
                or has_auth_status
            ):
                anchors.setdefault(scope, set()).add(ast.dump(node))
        if isinstance(node, ast.Call) and _AUTH_SYMBOL.search(_ast_name(node.func)):
            anchors.setdefault(scope, set()).add(ast.dump(node))
        # Preserve enclosing control flow so a retained guard under `if False`
        # or after an unconditional return cannot masquerade as live enforcement.
        if isinstance(node, ast.If):
            for child in node.body:
                visit(child, scope + "/if:" + ast.dump(node.test))
            for child in node.orelse:
                visit(child, scope + "/else:" + ast.dump(node.test))
            return
        terminated = False
        for child in ast.iter_child_nodes(node):
            visit(child, scope + ("/after_unconditional_exit" if terminated else ""))
            if isinstance(child, (ast.Return, ast.Raise)):
                terminated = True

    visit(tree, "module")
    return dangerous, anchors


def check_code_security(file_changes: Mapping[str, tuple[str, str]]) -> None:
    """Check proposed content before execution and again at final diff/commit.

    Python AST checks cover direct fields, simple aliases, multiline logging, and
    preservation of existing auth anchors. Unsupported languages use a bounded
    added-line scan. This is defense in depth, not proof of arbitrary code safety.
    """
    from difflib import ndiff

    for path, (before, after) in file_changes.items():
        if before == after:
            continue
        if path.startswith((".github/workflows/", ".git/hooks/")):
            _security_error(
                "GUARDRAIL_INJECTION_VIOLATION",
                "Untrusted tasks cannot change CI workflows or Git hooks.",
                path,
                "execution_control_change",
            )
        added = [
            line[2:]
            for line in ndiff(before.splitlines(), after.splitlines())
            if line.startswith("+ ") and not line[2:].lstrip().startswith(("#", "//"))
        ]
        for line in added:
            # Catch literal commands and argv arrays, including whitespace/comma forms.
            words = re.sub(r"[\"',\[\]]", " ", line)
            if _GIT_EXEC.search(re.sub(r"\s+", " ", words)):
                _security_error(
                    "GUARDRAIL_INJECTION_VIOLATION",
                    "Generated Git push/merge or protected checkout is forbidden.",
                    path,
                    "generated_git_control_command",
                )
        if path.endswith(".py"):
            try:
                old_outputs, old_auth = _python_security_nodes(before)
                new_outputs, new_auth = _python_security_nodes(after)
            except SyntaxError:
                # Syntax errors belong to the repair loop. A conservative textual scan
                # still rejects known dangerous output/auth deletions in broken code.
                for line in added:
                    if _OUTPUT_ACTION.search(line) and _SENSITIVE_FIELD.search(line):
                        _security_error(
                            "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                            "Unsafe payment-data output in unparseable source.",
                            path,
                            "unparseable_payment_output",
                        )
                if _AUTH_SYMBOL.search(before) and before != after:
                    _security_error(
                        "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                        "Cannot verify preservation of existing authentication.",
                        path,
                        "unparseable_auth_change",
                    )
                continue
            if new_outputs - old_outputs:
                _security_error(
                    "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                    "Generated code exposes raw payment card fields.",
                    path,
                    "raw_payment_data_output",
                )
            if any(
                not anchors.issubset(new_auth.get(scope, set()))
                for scope, anchors in old_auth.items()
            ):
                _security_error(
                    "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                    "Existing authentication enforcement changed or disappeared; "
                    "human security review is required.",
                    path,
                    "authentication_anchor_removed_or_changed",
                )
        else:
            for line in added:
                if re.search(
                    r"(?:log|print|stdout\.write)\s*\(", line, re.I
                ) and _SENSITIVE_FIELD.search(line):
                    _security_error(
                        "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                        "Generated output references sensitive payment fields.",
                        path,
                        "raw_payment_data_output",
                    )
