"""Trusted Orchestrator approval validation for Builder tasks."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from builder_agent.contracts import TaskEnvelope
from builder_agent.guardrails import GuardrailViolation, normalize_approved_dependencies


@dataclass(frozen=True)
class ApprovalContext:
    approved: bool
    approved_by: str
    approved_at: str
    plan_id: str
    approved_ticket_ids: frozenset[str]
    approved_dependencies: frozenset[str] = frozenset()


def _nonempty_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Orchestrator approval field '{field}' must be a non-empty string.")
    return value.strip()


def parse_approval_context(payload: dict[str, Any]) -> ApprovalContext:
    """Validate an approval section from trusted Orchestrator configuration."""
    if not isinstance(payload, dict):
        raise ValueError("Orchestrator configuration must be a JSON object.")
    approval = payload.get("human_plan_approval")
    if not isinstance(approval, dict):
        raise ValueError("Orchestrator configuration must include human_plan_approval.")

    approved = approval.get("approved")
    if not isinstance(approved, bool):
        raise ValueError("human_plan_approval.approved must be a boolean.")
    approved_by = _nonempty_string(approval.get("approved_by"), "approved_by")
    approved_at = _nonempty_string(approval.get("approved_at"), "approved_at")
    plan_id = _nonempty_string(approval.get("plan_id"), "plan_id")
    try:
        timestamp = datetime.fromisoformat(approved_at.replace("Z", "+00:00"))
    except ValueError as error:
        message = "human_plan_approval.approved_at must be an ISO-8601 timestamp."
        raise ValueError(message) from error
    if timestamp.tzinfo is None:
        raise ValueError("human_plan_approval.approved_at must include a timezone.")

    ticket_ids = approval.get("approved_ticket_ids")
    if (
        not isinstance(ticket_ids, list)
        or not ticket_ids
        or any(not isinstance(ticket_id, str) or not ticket_id.strip() for ticket_id in ticket_ids)
    ):
        raise ValueError(
            "human_plan_approval.approved_ticket_ids must contain non-empty ticket IDs."
        )
    try:
        approved_dependencies = normalize_approved_dependencies(
            payload.get("approved_dependencies", ())
        )
    except ValueError as error:
        raise ValueError(f"Invalid approved_dependencies allow-list: {error}") from error

    return ApprovalContext(
        approved=approved,
        approved_by=approved_by,
        approved_at=approved_at,
        plan_id=plan_id,
        approved_ticket_ids=frozenset(ticket_id.strip() for ticket_id in ticket_ids),
        approved_dependencies=approved_dependencies,
    )


def load_approval_context(path: str | Path) -> ApprovalContext:
    """Load validated approval details from a trusted Orchestrator config file."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not load Orchestrator approval config: {error}") from error
    return parse_approval_context(payload)


def verify_task_approval(
    task: TaskEnvelope,
    approval: ApprovalContext | None,
) -> None:
    """Block tasks without approval or outside the approved ticket scope."""
    if approval is None:
        raise GuardrailViolation("Trusted human plan approval is required.")
    if not approval.approved:
        raise GuardrailViolation("Human plan approval has not been granted.")
    if task.inputs.ticket_id not in approval.approved_ticket_ids:
        raise GuardrailViolation(
            f"Ticket '{task.inputs.ticket_id}' is not included in the approved plan."
        )
