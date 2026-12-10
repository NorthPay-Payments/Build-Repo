"""Task-specific source and convention context for Builder Agent generation."""

from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from builder_agent.contracts import TaskEnvelope
from builder_agent.guardrails import (
    GuardrailViolation,
    check_allowed_paths,
    check_secrets,
)
from builder_agent.repository_inspector import (
    list_repository_files,
    project_dependencies,
)

_CONTEXT_SUFFIXES = {
    ".cfg",
    ".go",
    ".java",
    ".js",
    ".jsx",
    ".json",
    ".md",
    ".php",
    ".py",
    ".rb",
    ".rs",
    ".rst",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".yaml",
    ".yml",
}
_CONVENTION_NAMES = {
    ".editorconfig",
    ".flake8",
    ".ruff.toml",
    "agents.md",
    "contributing.md",
    "package.json",
    "pyproject.toml",
    "pytest.ini",
    "readme",
    "ruff.toml",
    "setup.cfg",
    "tox.ini",
}
_CONVENTION_PATHS = {
    ".github/copilot-instructions.md",
    ".github/instructions",
}
_EXCLUDED_TASK_WORDS = {
    "agent",
    "add",
    "and",
    "are",
    "can",
    "change",
    "code",
    "create",
    "file",
    "for",
    "from",
    "implement",
    "into",
    "its",
    "project",
    "should",
    "task",
    "that",
    "the",
    "this",
    "want",
    "with",
}
_PATH_REFERENCE = re.compile(
    r"(?<![\w.-])(?:[\w.-]+/)*[\w.-]+\."
    r"(?:cfg|go|java|js|jsx|json|md|php|py|rb|rs|rst|toml|ts|tsx|txt|yaml|yml)"
    r"(?![\w.-])",
    re.IGNORECASE,
)
_SYMBOL_DECLARATION = re.compile(
    r"^\s*(?:(?:export|pub|public|private|async|static|abstract)\s+)*"
    r"(?:(?:function|def|class|interface|type|func|struct|enum)\s+)"
    r"([\w$]+)",
    re.MULTILINE,
)
_IMPORT_DECLARATION = re.compile(
    r"^\s*(?:from\s+([A-Za-z0-9_.-]+)\s+import|import\s+([A-Za-z0-9_.-]+))",
    re.MULTILINE,
)
_DEPENDENCY_CHANGE = re.compile(
    r"\b(?:add|install|introduce|include)\b.{0,50}"
    r"\b(?:dependencies|dependency|packages?|libraries)\b",
    re.IGNORECASE,
)
_MAX_SCAN_BYTES = 256_000
_MAX_CONTEXT_CHARS = 24_000
_MAX_SOURCE_CHARS = 6_000
_MAX_CONVENTION_CHARS = 2_000
_MAX_RELEVANT_FILES = 8
_MAX_CONVENTION_FILES = 4
_TRUNCATION_MARKER = "\n[truncated to fit task context budget]"


@dataclass(frozen=True)
class ContextFile:
    path: str
    score: int
    symbols: tuple[str, ...]
    imports: tuple[str, ...]
    content: str
    truncated: bool


@dataclass(frozen=True)
class RepositoryContext:
    relevant_files: tuple[ContextFile, ...]
    conventions: tuple[ContextFile, ...]
    dependencies: tuple[str, ...]
    assumptions: tuple[str, ...]
    missing_information: tuple[str, ...]
    constraint_conflicts: tuple[str, ...]

    def prompt_payload(self) -> dict:
        return asdict(self)

    def report_payload(self) -> dict:
        def summarize(files: tuple[ContextFile, ...]) -> list[dict]:
            return [
                {
                    "path": item.path,
                    "score": item.score,
                    "symbols": list(item.symbols),
                    "imports": list(item.imports),
                    "truncated": item.truncated,
                }
                for item in files
            ]

        return {
            "relevant_files": summarize(self.relevant_files),
            "project_conventions": summarize(self.conventions),
            "dependencies": list(self.dependencies),
            "assumptions": list(self.assumptions),
            "missing_information": list(self.missing_information),
            "constraint_conflicts": list(self.constraint_conflicts),
        }


@dataclass(frozen=True)
class _Candidate:
    path: str
    content: str
    score: int
    symbols: tuple[str, ...]
    imports: tuple[str, ...]


def _task_text(task: TaskEnvelope) -> str:
    spec = task.inputs.task_spec
    return " ".join((spec.title, spec.description, *spec.acceptance))


def _terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {word for word in words if len(word) > 2 and word not in _EXCLUDED_TASK_WORDS}


def _python_structure(content: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return (), ()

    symbols: set[str] = set()
    imports: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.add(node.name)
            if isinstance(node, ast.ClassDef):
                symbols.update(
                    f"{node.name}.{member.name}"
                    for member in node.body
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".", maxsplit=1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".", maxsplit=1)[0])
    return tuple(sorted(symbols)), tuple(sorted(imports))


def _structure(suffix: str, content: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if suffix == ".py":
        return _python_structure(content)
    symbols = tuple(sorted(set(_SYMBOL_DECLARATION.findall(content))))
    imports = tuple(sorted(set(_IMPORT_DECLARATION.findall(content))))
    imports = tuple(sorted({part for pair in imports for part in pair if part}))
    return symbols, imports


def _is_convention_file(path: str) -> bool:
    normalized = path.lower()
    name = PurePosixPath(normalized).name
    return (
        name in _CONVENTION_NAMES
        or name.startswith("readme.")
        or normalized in _CONVENTION_PATHS
        or normalized.startswith(".github/instructions/")
    )


def _read_candidate(
    path: Path,
) -> tuple[str, tuple[str, ...], tuple[str, ...]] | None:
    try:
        if path.stat().st_size > _MAX_SCAN_BYTES:
            return None
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    symbols, imports = _structure(path.suffix.lower(), content)
    return content, symbols, imports


def _score(
    path: str,
    content: str,
    symbols: tuple[str, ...],
    imports: tuple[str, ...],
    task_terms: set[str],
    explicitly_named: bool,
) -> int:
    if explicitly_named:
        return 100
    path_text = path.lower().replace("_", " ").replace("-", " ")
    symbol_text = " ".join(symbols).lower().replace("_", " ")
    import_text = " ".join(imports).lower().replace("_", " ")
    content_text = content.lower()
    return sum(
        (6 if term in path_text else 0)
        + (4 if term in symbol_text else 0)
        + (2 if term in import_text else 0)
        + (1 if term in content_text else 0)
        for term in task_terms
    )


def _referenced_paths(text: str) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            PurePosixPath(match.replace("\\", "/")).as_posix()
            for match in _PATH_REFERENCE.findall(text)
        )
    )


def _creation_requested(text: str, path: str) -> bool:
    index = text.lower().find(path.lower())
    if index < 0:
        return False
    prefix = text[max(0, index - 100) : index]
    return bool(re.search(r"\b(create|add|new|introduce|generate|write)\b", prefix, re.I))


def _requests_dependency_change(text: str) -> bool:
    for match in _DEPENDENCY_CHANGE.finditer(text):
        prefix = text[max(0, match.start() - 24) : match.start()]
        request = match.group(0)
        if re.search(r"\b(?:not|don't|never)\s+$", prefix, re.I):
            continue
        if re.search(
            r"\b(?:no|zero|without)\s+(?:new\s+)?"
            r"(?:dependencies|dependency|packages?|libraries)\b",
            request,
            re.I,
        ):
            continue
        return True
    return False


def _bounded_file(
    candidate: _Candidate,
    remaining: int,
    maximum: int,
) -> ContextFile:
    content_limit = min(remaining, maximum)
    truncated = len(candidate.content) > content_limit
    if truncated:
        content = (
            candidate.content[: max(0, content_limit - len(_TRUNCATION_MARKER))]
            + _TRUNCATION_MARKER[:content_limit]
        )
    else:
        content = candidate.content
    return ContextFile(
        path=candidate.path,
        score=candidate.score,
        symbols=candidate.symbols,
        imports=candidate.imports,
        content=content,
        truncated=truncated,
    )


def build_repository_context(repository: str | Path, task: TaskEnvelope) -> RepositoryContext:
    """Find task-relevant files and collect bounded code, symbol, and convention context."""
    root = Path(repository).expanduser().resolve(strict=True)
    files = list_repository_files(root)
    dependencies = tuple(sorted(project_dependencies(root, files)))
    task_text = _task_text(task)
    task_terms = _terms(task_text)
    referenced_paths = _referenced_paths(task_text)
    files_by_path = {path.relative_to(root).as_posix(): path for path in files}
    missing_information: list[str] = []
    constraint_conflicts: list[str] = []
    assumptions: list[str] = []
    explicit_new_paths: list[str] = []

    for relative_path in referenced_paths:
        try:
            check_allowed_paths([relative_path], task.constraints.allowed_paths or [])
        except GuardrailViolation:
            constraint_conflicts.append(
                f"Task references '{relative_path}', outside the allowed_paths constraint."
            )
        if relative_path not in files_by_path:
            if _creation_requested(task_text, relative_path):
                explicit_new_paths.append(relative_path)
                assumptions.append(
                    f"'{relative_path}' is treated as a new file because "
                    "the task asks to create it."
                )
            else:
                missing_information.append(
                    f"Referenced existing file '{relative_path}' was not found in the repository."
                )

    if task.constraints.no_new_dependencies and _requests_dependency_change(task_text):
        constraint_conflicts.append(
            "The task asks to add a dependency, but no_new_dependencies is true."
        )
    if task.constraints.max_iterations == 0:
        constraint_conflicts.append("max_iterations is 0, so no implementation generation can run.")

    explicitly_named = set(referenced_paths)
    candidates: list[_Candidate] = []
    withheld_candidates: dict[str, int] = {}
    for path in files:
        relative_path = path.relative_to(root).as_posix()
        if path.suffix.lower() not in _CONTEXT_SUFFIXES and relative_path not in explicitly_named:
            continue
        parsed = _read_candidate(path)
        if parsed is None:
            if relative_path in explicitly_named:
                missing_information.append(
                    f"Referenced file '{relative_path}' could not be read for context."
                )
            continue
        content, symbols, imports = parsed
        score = _score(
            relative_path,
            content,
            symbols,
            imports,
            task_terms,
            relative_path in explicitly_named,
        )
        if score:
            try:
                check_secrets(content)
            except GuardrailViolation:
                withheld_candidates[relative_path] = score
                continue
            candidates.append(_Candidate(relative_path, content, score, symbols, imports))

    candidates.sort(key=lambda item: (-item.score, item.path))
    selected = candidates[:_MAX_RELEVANT_FILES]
    selection_threshold = selected[-1].score if selected else 0
    for path, score in withheld_candidates.items():
        if path in explicitly_named or score >= selection_threshold and score > 0:
            missing_information.append(
                f"Relevant file '{path}' contains potential secret material and was withheld."
            )

    conventions_by_path: dict[str, _Candidate] = {}
    for path in files:
        relative_path = path.relative_to(root).as_posix()
        if not _is_convention_file(relative_path):
            continue
        parsed = _read_candidate(path)
        if parsed is None:
            continue
        content, symbols, imports = parsed
        score = _score(
            relative_path,
            content,
            symbols,
            imports,
            task_terms,
            relative_path in explicitly_named,
        )
        try:
            check_secrets(content)
        except GuardrailViolation:
            if score > 0 or relative_path in explicitly_named:
                missing_information.append(
                    f"Project convention file '{relative_path}' contains potential secret "
                    "material and was withheld."
                )
            continue
        conventions_by_path[relative_path] = _Candidate(
            relative_path,
            content,
            score,
            symbols,
            imports,
        )

    context_budget = min(
        _MAX_CONTEXT_CHARS,
        max(512, int(task.budget.max_tokens * 1.5)),
    )
    convention_budget = context_budget // 4
    remaining = context_budget
    conventions: list[ContextFile] = []
    for candidate in sorted(
        conventions_by_path.values(),
        key=lambda item: (-item.score, item.path),
    )[:_MAX_CONVENTION_FILES]:
        convention_remaining = min(remaining, convention_budget)
        if convention_remaining <= 0:
            break
        context_file = _bounded_file(
            candidate,
            convention_remaining,
            _MAX_CONVENTION_CHARS,
        )
        conventions.append(context_file)
        remaining -= len(context_file.content)
        convention_budget -= len(context_file.content)

    relevant_files: list[ContextFile] = []
    for candidate in selected:
        if remaining <= 0:
            assumptions.append("Some relevant files were omitted to stay within the context limit.")
            break
        context_file = _bounded_file(candidate, remaining, _MAX_SOURCE_CHARS)
        relevant_files.append(context_file)
        remaining -= len(context_file.content)

    if any(item.truncated for item in (*conventions, *relevant_files)):
        assumptions.append("Some context files were truncated to stay within the token budget.")

    if not relevant_files and not explicit_new_paths and not missing_information:
        missing_information.append(
            "No relevant existing files matched the task; specify a target file or component."
        )
    if not referenced_paths and relevant_files:
        assumptions.append(
            "No target files were named; relevant files were selected by matching task terms "
            "against paths, symbols, imports, and source content."
        )

    return RepositoryContext(
        relevant_files=tuple(relevant_files),
        conventions=tuple(conventions),
        dependencies=dependencies,
        assumptions=tuple(dict.fromkeys(assumptions)),
        missing_information=tuple(dict.fromkeys(missing_information)),
        constraint_conflicts=tuple(dict.fromkeys(constraint_conflicts)),
    )
