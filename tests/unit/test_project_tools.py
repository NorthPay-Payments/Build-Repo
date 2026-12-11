from pathlib import Path

from builder_agent.project_tools import discover_project_tools


def test_discovers_ruff_and_pytest_configuration(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "sample"\n'
        '[project.optional-dependencies]\ndev = ["pytest>=8", "ruff>=0.5"]\n'
        "[tool.ruff]\nline-length = 100\n"
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n',
        encoding="utf-8",
    )

    tools = discover_project_tools(tmp_path)

    assert tools.linter == "ruff"
    assert tools.lint_command == ("ruff", "check", ".")
    assert tools.formatter == "ruff format"
    assert tools.format_command == ("ruff", "format", "--check", ".")
    assert tools.test_framework == "pytest"
    assert tools.test_command == ("pytest", "-q")


def test_reports_when_no_supported_tools_are_configured(tmp_path: Path):
    tools = discover_project_tools(tmp_path)

    assert tools.linter is None
    assert tools.lint_command is None
    assert tools.formatter is None
    assert tools.format_command is None
    assert tools.test_framework is None
    assert tools.test_command is None
