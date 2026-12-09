"""Discover configured Python development tools without installing dependencies."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProjectTools:
    linter: str | None
    lint_command: tuple[str, ...] | None
    formatter: str | None
    format_command: tuple[str, ...] | None
    test_framework: str | None
    test_command: tuple[str, ...] | None


def _dependency_names(project: dict[str, Any]) -> set[str]:
    dependencies: set[str] = set()
    metadata = project.get("project", {})
    if not isinstance(metadata, dict):
        raise ValueError("The [project] table in pyproject.toml must be a table.")
    requirement_groups = [metadata.get("dependencies", [])]
    optional_dependencies = metadata.get("optional-dependencies", {})
    if not isinstance(optional_dependencies, dict):
        raise ValueError(
            "The [project.optional-dependencies] table must be a table."
        )
    requirement_groups.extend(optional_dependencies.values())
    for group in requirement_groups:
        if not isinstance(group, list) or not all(
            isinstance(requirement, str) for requirement in group
        ):
            raise ValueError("Project dependency groups must contain requirement strings.")
        for requirement in group:
            match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
            if match:
                dependencies.add(re.sub(r"[-_.]+", "-", match.group(1)).lower())
    return dependencies


def discover_project_tools(repository: str | Path) -> ProjectTools:
    """Identify project-configured lint and pytest commands, if declared."""
    root = Path(repository).resolve()
    pyproject_path = root / "pyproject.toml"
    project = (
        tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        if pyproject_path.is_file()
        else {}
    )
    tool_config = project.get("tool", {})
    if not isinstance(tool_config, dict):
        raise ValueError("The [tool] table in pyproject.toml must be a table.")
    dependencies = _dependency_names(project)

    ruff_configured = (
        isinstance(tool_config.get("ruff"), dict)
        or (root / "ruff.toml").is_file()
        or (root / ".ruff.toml").is_file()
        or "ruff" in dependencies
    )
    flake8_configured = (
        isinstance(tool_config.get("flake8"), dict)
        or (root / ".flake8").is_file()
        or "flake8" in dependencies
    )
    if ruff_configured:
        linter = "ruff"
        lint_command = ("ruff", "check", ".")
    elif flake8_configured:
        linter = "flake8"
        lint_command = ("flake8", ".")
    else:
        linter = None
        lint_command = None

    black_configured = (
        isinstance(tool_config.get("black"), dict)
        or "black" in dependencies
    )
    if ruff_configured:
        formatter = "ruff format"
        format_command = ("ruff", "format", "--check", ".")
    elif black_configured:
        formatter = "black"
        format_command = ("black", "--check", ".")
    else:
        formatter = None
        format_command = None

    pytest_config = tool_config.get("pytest", {})
    if not isinstance(pytest_config, dict):
        raise ValueError("The [tool.pytest] table in pyproject.toml must be a table.")
    pytest_configured = (
        isinstance(pytest_config.get("ini_options"), dict)
        or (root / "pytest.ini").is_file()
        or "pytest" in dependencies
    )
    if pytest_configured:
        test_framework = "pytest"
        test_command = ("pytest", "-q")
    else:
        test_framework = None
        test_command = None

    return ProjectTools(
        linter=linter,
        lint_command=lint_command,
        formatter=formatter,
        format_command=format_command,
        test_framework=test_framework,
        test_command=test_command,
    )
