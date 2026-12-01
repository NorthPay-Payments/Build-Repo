import json
from pathlib import Path

import pytest

from builder_agent.contracts import (
    load_task_envelope,
    validate_result_envelope,
    validate_task_envelope,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"


@pytest.mark.parametrize(
    "fixture_name",
    ["np-101-task.json", "np-101-repair.json"],
)
def test_valid_task_fixtures_pass_schema_and_pydantic(fixture_name):
    task = load_task_envelope(FIXTURES / fixture_name)
    assert task.agent == "builder"
    assert task.inputs.ticket_id == "NP-101"


def test_invalid_task_fixture_fails_validation():
    payload = json.loads((FIXTURES / "invalid-envelope.json").read_text())
    with pytest.raises(ValueError, match="Invalid"):
        validate_task_envelope(payload)


def test_unknown_result_status_fails_validation():
    payload = json.loads((FIXTURES / "sample-result-succeeded.json").read_text())
    payload["status"] = "queued"
    with pytest.raises(ValueError, match="Invalid"):
        validate_result_envelope(payload)


@pytest.mark.parametrize(
    "status",
    ["succeeded", "failed", "needs_clarification", "blocked_by_guardrail"],
)
def test_all_result_statuses_match_contract(status):
    payload = json.loads((FIXTURES / "sample-result-succeeded.json").read_text())
    payload["status"] = status
    result = validate_result_envelope(payload)
    assert result.status == status


def test_task_defaults_and_repair_context_are_mapped_to_dataclasses():
    payload = json.loads((FIXTURES / "np-101-repair.json").read_text())
    payload.pop("constraints")
    with pytest.raises(ValueError):
        validate_task_envelope(payload)
    payload["constraints"] = {
        "allowed_paths": ["src/northpay/"],
    }
    task = validate_task_envelope(payload)
    assert task.constraints.max_iterations == 3
    assert task.constraints.no_new_dependencies is True
    assert task.inputs.repair_context.defects[0].line == 18
