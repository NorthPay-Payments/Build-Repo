import json
from pathlib import Path

from builder_agent.contracts import validate_task_envelope
from builder_agent.repository_context import build_repository_context

ROOT = Path(__file__).resolve().parents[2]
TASK_TEMPLATE = json.loads((ROOT / "fixtures/mock_inputs/np-101-task.json").read_text())


def _task(payload: dict | None = None):
    task = json.loads(json.dumps(payload or TASK_TEMPLATE))
    return validate_task_envelope(task)


def test_context_selects_related_sources_and_project_conventions(tmp_path: Path) -> None:
    source = tmp_path / "src/northpay/refunds.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "from decimal import Decimal\n\n"
        "class RefundValidator:\n"
        "    def validate_refund(self, amount: Decimal) -> bool:\n"
        "        return amount > 0\n",
        encoding="utf-8",
    )
    tests = tmp_path / "tests/test_refunds.py"
    tests.parent.mkdir()
    tests.write_text(
        "from northpay.refunds import RefundValidator\n"
        "def test_refund_amount():\n    assert RefundValidator()\n",
        encoding="utf-8",
    )
    (tmp_path / "src/northpay/users.py").write_text(
        "def find_user(user_id: str) -> None:\n    return None\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Project\n\nRefunds use Decimal amounts.\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["fastapi>=0.1"]\n'
        '[project.optional-dependencies]\ndev = ["pytest>=8"]\n',
        encoding="utf-8",
    )

    context = build_repository_context(tmp_path, _task())

    files = {item.path: item for item in context.relevant_files}
    assert "src/northpay/refunds.py" in files
    assert "tests/test_refunds.py" in files
    assert "src/northpay/users.py" not in files
    assert "RefundValidator" in files["src/northpay/refunds.py"].symbols
    assert "RefundValidator.validate_refund" in files["src/northpay/refunds.py"].symbols
    assert "decimal" in files["src/northpay/refunds.py"].imports
    assert {"fastapi", "pytest"} <= set(context.dependencies)
    assert {item.path for item in context.conventions} >= {"README.md", "pyproject.toml"}
    assert not context.missing_information
    assert any("No target files were named" in item for item in context.assumptions)
    assert "return amount > 0" not in repr(context.report_payload())


def test_context_reports_missing_and_out_of_scope_paths(tmp_path: Path) -> None:
    payload = json.loads(json.dumps(TASK_TEMPLATE))
    payload["inputs"]["task_spec"]["description"] = (
        "Fix the existing implementation in `src/northpay/missing.py` and add a new dependency."
    )
    payload["constraints"]["allowed_paths"] = ["tests/"]

    context = build_repository_context(tmp_path, _task(payload))

    assert any("was not found" in item for item in context.missing_information)
    assert any("outside the allowed_paths" in item for item in context.constraint_conflicts)
    assert any("no_new_dependencies is true" in item for item in context.constraint_conflicts)


def test_context_treats_an_explicit_allowed_new_file_as_an_assumption(tmp_path: Path) -> None:
    payload = json.loads(json.dumps(TASK_TEMPLATE))
    payload["inputs"]["task_spec"]["description"] = (
        "Create a new source file at `src/northpay/new_refunds.py`."
    )

    context = build_repository_context(tmp_path, _task(payload))

    assert not context.missing_information
    assert any("treated as a new file" in item for item in context.assumptions)


def test_context_reports_when_no_relevant_files_can_be_found(tmp_path: Path) -> None:
    payload = json.loads(json.dumps(TASK_TEMPLATE))
    payload["inputs"]["task_spec"]["title"] = "Create an unrelated widget"
    payload["inputs"]["task_spec"]["description"] = "Implement a widget."
    payload["inputs"]["task_spec"]["acceptance"] = ["Widgets must work."]

    context = build_repository_context(tmp_path, _task(payload))

    assert not context.relevant_files
    assert context.missing_information


def test_context_withholds_relevant_files_containing_secrets(tmp_path: Path) -> None:
    source = tmp_path / "src/northpay/refunds.py"
    source.parent.mkdir(parents=True)
    secret_source = (
        "def validate_refund(amount):\n"
        "    api_key = 'abcdefghijklmnopqrstuvwxyz'\n"
        "    return amount > 0\n"
    )
    source.write_text(secret_source, encoding="utf-8")

    context = build_repository_context(tmp_path, _task())

    assert not context.relevant_files
    assert "abcdefghijklmnopqrstuvwxyz" not in repr(context.prompt_payload())
    assert any("potential secret material" in item for item in context.missing_information)


def test_context_allows_initial_implementation_with_zero_repair_attempts(tmp_path: Path) -> None:
    payload = json.loads(json.dumps(TASK_TEMPLATE))
    payload["constraints"]["max_iterations"] = 0

    context = build_repository_context(tmp_path, _task(payload))

    assert not any("max_iterations" in item for item in context.constraint_conflicts)


def test_context_does_not_flag_a_dependency_prohibition_as_a_request(
    tmp_path: Path,
) -> None:
    payload = json.loads(json.dumps(TASK_TEMPLATE))
    payload["inputs"]["task_spec"]["description"] = (
        "Do not add dependencies; use the existing project packages."
    )

    context = build_repository_context(tmp_path, _task(payload))

    assert not any("add a dependency" in item for item in context.constraint_conflicts)
