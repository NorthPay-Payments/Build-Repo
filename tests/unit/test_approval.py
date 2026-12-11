import json

import pytest

from builder_agent.approval import load_approval_context, parse_approval_context


def _config(**approval_overrides):
    approval = {
        "approved": True,
        "approved_by": "reviewer",
        "approved_at": "2026-03-01T14:30:00Z",
        "plan_id": "plan-1",
        "approved_ticket_ids": ["NP-101"],
    }
    approval.update(approval_overrides)
    return {"human_plan_approval": approval}


def test_parses_auditable_approval_and_ticket_scope():
    approval = parse_approval_context(_config())

    assert approval.approved
    assert approval.approved_by == "reviewer"
    assert approval.plan_id == "plan-1"
    assert approval.approved_ticket_ids == frozenset({"NP-101"})


def test_loads_approval_from_orchestrator_config(tmp_path):
    config_path = tmp_path / "orchestrator.json"
    config_path.write_text(json.dumps(_config()), encoding="utf-8")

    approval = load_approval_context(config_path)

    assert approval.approved
    assert approval.approved_ticket_ids == frozenset({"NP-101"})


def test_parses_immutable_approved_dependency_allowlist():
    approval = parse_approval_context(
        {
            **_config(),
            "approved_dependencies": ["httpx>=0.27", "fastpay-utils"],
        }
    )

    assert approval.approved_dependencies == frozenset({"httpx>=0.27", "fastpay-utils"})


def test_parses_versioned_dependency_mapping():
    approval = parse_approval_context(
        {
            **_config(),
            "approved_dependencies": {"httpx": ">=0.27", "pytest": None},
        }
    )

    assert approval.approved_dependencies == frozenset({"httpx>=0.27", "pytest"})


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"approved": "yes"}, "must be a boolean"),
        ({"approved_by": " "}, "approved_by"),
        ({"approved_at": "yesterday"}, "ISO-8601"),
        ({"approved_ticket_ids": []}, "approved_ticket_ids"),
    ],
)
def test_rejects_incomplete_approval_configuration(overrides, message):
    with pytest.raises(ValueError, match=message):
        parse_approval_context(_config(**overrides))
