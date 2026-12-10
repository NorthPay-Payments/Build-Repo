"""Read-only repository inventory and overview generation."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

_EXCLUDED_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
}
_LANGUAGES = {
    ".c": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".cs": "C#",
    ".go": "Go",
    ".java": "Java",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".kt": "Kotlin",
    ".php": "PHP",
    ".py": "Python",
    ".rb": "Ruby",
    ".rs": "Rust",
    ".scala": "Scala",
    ".sh": "Shell",
    ".swift": "Swift",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
}
_FRAMEWORKS = {
    "angular",
    "django",
    "express",
    "fastapi",
    "flask",
    "next",
    "next.js",
    "react",
    "svelte",
    "vue",
}
_KEY_FILES = {
    ".editorconfig",
    ".gitignore",
    "Cargo.toml",
    "Makefile",
    "Pipfile",
    "README",
    "composer.json",
    "go.mod",
    "package.json",
    "pyproject.toml",
    "requirements.txt",
}
_LINT_CONFIG_NAMES = {
    ".eslintrc",
    ".flake8",
    ".pylintrc",
    ".ruff.toml",
    "biome.json",
    "biome.jsonc",
    "mypy.ini",
    "ruff.toml",
    "tox.ini",
}


def _walk_files(root: Path) -> list[Path]:
    files: list[Path] = []

    def raise_walk_error(error: OSError) -> None:
        raise error

    for current, directories, filenames in os.walk(
        root, followlinks=False, onerror=raise_walk_error
    ):
        directories[:] = sorted(name for name in directories if name not in _EXCLUDED_DIRECTORIES)
        current_path = Path(current)
        files.extend(
            current_path / filename
            for filename in filenames
            if not (current_path / filename).is_symlink()
        )
    return sorted(files)


def list_repository_files(repository: str | Path) -> list[Path]:
    """Return repository files using the inspector's standard exclusions."""
    root = Path(repository).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Repository path is not a directory: {root}")
    return _walk_files(root)


def _dependencies(root: Path, files: list[Path]) -> set[str]:
    dependencies: set[str] = set()

    def add_requirement(requirement: str) -> None:
        match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
        if match:
            dependencies.add(match.group(1).lower())

    pyproject = root / "pyproject.toml"
    if pyproject in files:
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        metadata = project.get("project", {})
        for requirement in metadata.get("dependencies", []):
            add_requirement(requirement)
        for group in metadata.get("optional-dependencies", {}).values():
            for requirement in group:
                add_requirement(requirement)

    for requirements_file in files:
        if requirements_file.name.lower().startswith("requirements") and (
            requirements_file.suffix.lower() == ".txt"
        ):
            for requirement in requirements_file.read_text(encoding="utf-8").splitlines():
                if requirement.strip() and not requirement.lstrip().startswith(("#", "-")):
                    add_requirement(requirement)

    package_json = root / "package.json"
    if package_json in files:
        package = json.loads(package_json.read_text(encoding="utf-8"))
        for group in ("dependencies", "devDependencies", "peerDependencies"):
            dependencies.update(name.lower() for name in package.get(group, {}))
    return {name for name in dependencies if name}


def project_dependencies(repository: str | Path, files: list[Path]) -> set[str]:
    """Read declared project dependencies from an already enumerated file list."""
    root = Path(repository).expanduser().resolve(strict=True)
    return _dependencies(root, files)


def _documentation_files(root: Path, files: list[Path]) -> list[str]:
    docs = []
    for path in files:
        relative = path.relative_to(root)
        if path.suffix.lower() not in {".md", ".rst", ".txt"}:
            continue
        if relative.parts[0].lower() in {"docs", "doc"} or path.name.lower().startswith(
            ("readme", "contributing", "architecture", "changelog")
        ):
            docs.append(relative.as_posix())
    return docs


def _readme_summary(root: Path, files: list[Path]) -> str | None:
    readme = next(
        (path for path in files if path.parent == root and path.name.lower().startswith("readme")),
        None,
    )
    if readme is None:
        return None

    return _first_text_paragraph(readme)


def _first_text_paragraph(path: Path) -> str | None:
    with path.open(encoding="utf-8") as file:
        paragraphs = file.read(8192).split("\n\n")
    for paragraph in paragraphs:
        lines = [
            line.strip()
            for line in paragraph.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        if lines:
            summary = " ".join(lines)
            return summary[:297] + "..." if len(summary) > 300 else summary
    return None


def _documentation_summaries(root: Path, documentation: list[str]) -> dict[str, str]:
    summaries = {}
    for relative_path in documentation:
        summary = _first_text_paragraph(root / relative_path)
        if summary:
            summaries[relative_path] = summary
    return summaries


def inspect_repository(repository: str | Path) -> dict[str, Any]:
    """Return a brief, read-only overview of a local repository."""
    root = Path(repository).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Repository path is not a directory: {root}")

    files = list_repository_files(root)
    relative_paths = {path.relative_to(root).as_posix() for path in files}
    language_counts = Counter(
        _LANGUAGES[path.suffix.lower()] for path in files if path.suffix.lower() in _LANGUAGES
    )
    dependencies = project_dependencies(root, files)
    frameworks = sorted(dependencies & _FRAMEWORKS)

    directories = sorted(
        {path.relative_to(root).parts[0] for path in files if len(path.relative_to(root).parts) > 1}
    )
    important_files = sorted(
        path
        for path in relative_paths
        if Path(path).name.lower() in {name.lower() for name in _KEY_FILES}
        or Path(path).name.lower().startswith("readme")
        or path.startswith(".github/workflows/")
    )
    tests = sorted(
        path
        for path in relative_paths
        if Path(path).name.lower().startswith(("test_", "test.", "spec."))
        or "test" in Path(path).parts
        or "tests" in Path(path).parts
        or "__tests__" in Path(path).parts
    )
    lint_configs = sorted(
        path
        for path in relative_paths
        if Path(path).name.lower() in _LINT_CONFIG_NAMES
        or Path(path).name.lower().startswith((".eslintrc.", "eslint.config."))
        or Path(path).name.lower() == "pyproject.toml"
    )
    documentation = _documentation_files(root, files)
    documentation_summaries = _documentation_summaries(root, documentation)
    return {
        "root": str(root),
        "languages": sorted(
            language_counts, key=lambda language: (-language_counts[language], language)
        ),
        "language_file_counts": dict(sorted(language_counts.items())),
        "frameworks": frameworks,
        "dependencies": sorted(dependencies),
        "directories": directories,
        "important_files": important_files,
        "tests": tests,
        "lint_configs": lint_configs,
        "documentation": documentation,
        "documentation_summaries": documentation_summaries,
        "summary": _readme_summary(root, files),
    }


def format_overview(overview: dict[str, Any]) -> str:
    """Format an inspection result as a concise Markdown overview."""

    def bullet_list(items: list[str]) -> str:
        return "\n".join(f"- `{item}`" for item in items) if items else "- None found"

    language_counts = overview["language_file_counts"]
    languages = [f"{name} ({count} files)" for name, count in language_counts.items()] or [
        "None detected"
    ]
    lines = [
        f"# Repository overview: `{overview['root']}`",
        "",
        "## Purpose",
        overview["summary"] or "No README summary found.",
        "",
        "## Languages and frameworks",
        f"- Languages: {', '.join(languages)}",
        f"- Frameworks: {', '.join(overview['frameworks']) or 'None recognized'}",
        "- Project dependencies and tools: "
        f"{', '.join(overview['dependencies']) or 'None detected'}",
        "",
        "## Important directories",
        bullet_list(overview["directories"]),
        "",
        "## Important files",
        bullet_list(overview["important_files"]),
        "",
        "## Tests",
        bullet_list(overview["tests"]),
        "",
        "## Linting configurations",
        bullet_list(overview["lint_configs"]),
        "",
        "## Project documentation",
    ]
    lines.extend(
        f"- `{path}`: {overview['documentation_summaries'].get(path, 'No summary found.')}"
        for path in overview["documentation"]
    )
    if not overview["documentation"]:
        lines.append("- None found")
    lines.extend(
        [
            "",
            "Inspection is read-only; no repository files were modified.",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect a local repository and print a read-only overview."
    )
    parser.add_argument("--repo", required=True, help="Path to the repository to inspect.")
    arguments = parser.parse_args(argv)
    try:
        overview = inspect_repository(arguments.repo)
    except (OSError, ValueError, json.JSONDecodeError, tomllib.TOMLDecodeError) as error:
        print(f"Repository inspection failed: {error}", file=sys.stderr)
        return 2
    print(format_overview(overview))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
