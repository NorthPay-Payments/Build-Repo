from pathlib import Path

import pytest

from builder_agent.repository_inspector import format_overview, inspect_repository, main


def _repository(root: Path) -> Path:
    (root / "src" / "sample").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "docs").mkdir()
    (root / "README.md").write_text(
        "# Sample project\n\nA small payment service.\n", encoding="utf-8"
    )
    (root / "pyproject.toml").write_text(
        '[project]\nname = "sample"\ndependencies = ["fastapi>=0.1", "pydantic>=2"]\n'
        '[project.optional-dependencies]\ndev = ["pytest>=8", "ruff>=0.5"]\n'
        "[tool.ruff]\nline-length = 100\n",
        encoding="utf-8",
    )
    (root / "src" / "sample" / "app.py").write_text("app = None\n", encoding="utf-8")
    (root / "tests" / "test_app.py").write_text("def test_app():\n    pass\n", encoding="utf-8")
    (root / "docs" / "design.md").write_text(
        "# Design\n\nThe service uses a modular architecture.\n", encoding="utf-8"
    )
    return root


def test_inspection_reports_stack_structure_tests_and_docs_without_writing(tmp_path):
    root = _repository(tmp_path / "sample")
    before = {
        path.relative_to(root): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }

    overview = inspect_repository(root)
    report = format_overview(overview)

    assert overview["languages"] == ["Python"]
    assert overview["frameworks"] == ["fastapi"]
    assert overview["directories"] == ["docs", "src", "tests"]
    assert overview["tests"] == ["tests/test_app.py"]
    assert "pyproject.toml" in overview["lint_configs"]
    assert overview["documentation"] == ["README.md", "docs/design.md"]
    assert (
        overview["documentation_summaries"]["docs/design.md"]
        == "The service uses a modular architecture."
    )
    assert "A small payment service." in report
    assert "no repository files were modified" in report
    after = {
        path.relative_to(root): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }
    assert after == before


def test_inspection_rejects_non_directory_path(tmp_path):
    file_path = tmp_path / "not-a-repository"
    file_path.write_text("not a directory", encoding="utf-8")

    with pytest.raises(NotADirectoryError):
        inspect_repository(file_path)


def test_cli_reports_missing_repository_and_returns_error(capsys, tmp_path):
    result = main(["--repo", str(tmp_path / "missing")])

    captured = capsys.readouterr()
    assert result == 2
    assert "Repository inspection failed:" in captured.err
    assert captured.out == ""
