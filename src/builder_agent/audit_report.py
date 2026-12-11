"""Deterministic implementation audit report generation."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class AuditExecutionState:
    task: Any | None = None
    branch_started: bool = False
    max_iterations: int | None = None
    check_results: list[dict[str, object]] = field(default_factory=list)
    attempts: list[dict[str, object]] = field(default_factory=list)
    diff_inventory: dict[str, object] = field(
        default_factory=lambda: {
            "added": [],
            "modified": [],
            "deleted": [],
            "renamed": [],
        }
    )
    change_summary: str = "No modified files."
    validated_diff: dict[str, object] | None = None
    lint_command: tuple[str, ...] | None = None
    format_command: tuple[str, ...] | None = None
    test_command: tuple[str, ...] | None = None
    scope_violations: list[dict[str, object]] = field(default_factory=list)


@dataclass
class ImplementationAuditReport:
    task_id: str
    run_id: str
    ticket_id: str | None
    task_branch: str | None
    base_branch: str | None
    commit_hashes: list[str]
    modified_files: dict[str, object]
    change_summary: dict[str, object]
    linting_status: str
    lint_results: list[dict[str, object]]
    unit_test_status: str
    unit_test_results: list[dict[str, object]]
    repair_attempts: list[dict[str, object]]
    repair_attempt_count: int
    max_iterations: int | None
    assumptions: list[str]
    unresolved_issues: list[str]
    scope_violations: list[dict[str, object]]
    final_execution_status: str

    def to_dict(self) -> dict[str, object]:
        """Return the full machine-readable report with all required audit sections."""
        return {
            "task_id": self.task_id,
            "run_id": self.run_id,
            "ticket_id": self.ticket_id,
            "task_branch": self.task_branch,
            "base_branch": self.base_branch,
            "commit_hashes": self.commit_hashes,
            "modified_files": self.modified_files,
            "change_summary": self.change_summary,
            "linting_status": self.linting_status,
            "lint_results": self.lint_results,
            "unit_test_status": self.unit_test_status,
            "unit_test_results": self.unit_test_results,
            "repair_attempts": self.repair_attempts,
            "repair_attempt_count": self.repair_attempt_count,
            "max_iterations": self.max_iterations,
            "assumptions": self.assumptions,
            "unresolved_issues": self.unresolved_issues,
            "scope_violations": self.scope_violations,
            "final_execution_status": self.final_execution_status,
        }

    def to_json(self) -> str:
        """Serialize the audit report deterministically as JSON."""
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    def to_markdown(self) -> str:
        """Render all audit sections as reviewer-readable Markdown."""
        lines = [
            "# Implementation Audit Report",
            "",
            "## Task ID",
            f"- Task: `{self.task_id}`",
            f"- Run: `{self.run_id}`",
            f"- Ticket: `{self.ticket_id or 'None'}`",
            "",
            "## Task branch",
            f"- Branch: `{self.task_branch or 'None (not created)'}`",
            f"- Base: `{self.base_branch or 'None'}`",
            "",
            "## Commit hashes",
        ]
        lines.extend(f"- `{commit}`" for commit in self.commit_hashes)
        if not self.commit_hashes:
            lines.append("- None")
        lines.extend(["", "## Modified files"])
        for category in ("added", "modified", "deleted"):
            paths = self.modified_files.get(category, [])
            lines.append(f"- **{category.title()}:** {', '.join(paths) if paths else 'None'}")
        renames = self.modified_files.get("renamed", [])
        if renames:
            rename_text = ", ".join(f"{item['from']} -> {item['to']}" for item in renames)
        else:
            rename_text = "None"
        lines.append(f"- **Renamed:** {rename_text}")
        lines.extend(
            [
                "",
                "## Summary of changes",
                f"- Diff: {self.change_summary['diff_summary']}",
                f"- Task: {self.change_summary['task_summary']}",
                "",
                "## Linting and unit test results",
                f"- Linting: {self.linting_status}",
            ]
        )
        lines.extend(self._check_markdown(self.lint_results))
        lines.append(f"- Unit tests: {self.unit_test_status}")
        lines.extend(self._check_markdown(self.unit_test_results))
        lines.extend(
            [
                "",
                "## Repair attempts",
                f"- Total: {self.repair_attempt_count} / "
                f"{self.max_iterations if self.max_iterations is not None else 'unknown'}",
            ]
        )
        for attempt in self.repair_attempts:
            lines.append(
                f"- Attempt {attempt['attempt']} ({attempt['type']}): "
                f"{attempt['outcome']}; trigger: {attempt['trigger_reason']}; "
                f"action/files: {attempt['action_taken']}"
            )
        if not self.repair_attempts:
            lines.append("- None")
        lines.extend(["", "## Assumptions and unresolved issues", "- Assumptions:"])
        lines.extend(f"  - {item}" for item in self.assumptions)
        if not self.assumptions:
            lines.append("  - None")
        lines.append("- Unresolved issues:")
        lines.extend(f"  - {item}" for item in self.unresolved_issues)
        if not self.unresolved_issues:
            lines.append("  - None")
        lines.extend(["", "## Scope violations"])
        for violation in self.scope_violations:
            paths = violation.get("offending_paths", [])
            items = violation.get("offending_items", [])
            lines.append(
                f"- `{violation['code']}`: {violation['message']}; "
                f"paths/items: {', '.join([*paths, *items]) or 'None'}"
            )
        if not self.scope_violations:
            lines.append("- None")
        lines.extend(
            [
                "",
                "## Final execution status",
                f"- `{self.final_execution_status}`",
                "",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def _check_markdown(results: list[dict[str, object]]) -> list[str]:
        lines = []
        for result in results:
            line = (
                f"  - {result['tool']}: {result['status']} "
                f"(exit {result['exit_code']}); `$ {' '.join(result['command'])}`"
            )
            if result.get("failure_output"):
                line += f"; failure: {result['failure_output']}"
            lines.append(line)
        return lines

    @classmethod
    def from_execution(
        cls,
        task_envelope: Any,
        result: Any,
        state: AuditExecutionState,
    ) -> ImplementationAuditReport:
        task = state.task
        raw_inputs = (
            task_envelope.get("inputs", {}) if isinstance(task_envelope, Mapping) else {}
        )
        raw_repo_ref = raw_inputs.get("repo_ref", {}) if isinstance(raw_inputs, Mapping) else {}
        task_id = task.task_id if task is not None else result.task_id
        run_id = task.run_id if task is not None else result.run_id
        ticket = task.inputs.ticket_id if task is not None else raw_inputs.get("ticket_id")
        base = task.inputs.repo_ref.base if task is not None else raw_repo_ref.get("base")
        branch = (
            task.inputs.repo_ref.branch
            if task is not None and state.branch_started
            else None
        )
        if task is None and state.branch_started:
            branch = raw_repo_ref.get("branch")

        diff = state.validated_diff or {}
        files = {
            "added": list(diff.get("added", state.diff_inventory.get("added", []))),
            "modified": list(diff.get("modified", state.diff_inventory.get("modified", []))),
            "deleted": list(diff.get("deleted", state.diff_inventory.get("deleted", []))),
            "renamed": list(diff.get("renamed", state.diff_inventory.get("renamed", []))),
        }
        change_summary: dict[str, object] = {
            "diff_summary": str(diff.get("summary", state.change_summary)),
            "task_summary": result.outputs.summary,
        }
        for key in (
            "added_count",
            "modified_count",
            "deleted_count",
            "renamed_count",
            "total_files_changed",
            "lines_inserted",
            "lines_deleted",
        ):
            if key in diff:
                change_summary[key] = diff[key]
        check_results = state.check_results
        lint_commands = {
            command
            for command in (state.lint_command, state.format_command)
            if command is not None
        }
        test_command = state.test_command
        lint_results = [
            cls._format_check(item)
            for item in check_results
            if tuple(item.get("command", [])) in lint_commands
            or tuple(item.get("command", [])) in {("linter",), ("formatter",)}
        ]
        test_results = [
            cls._format_check(item)
            for item in check_results
            if tuple(item.get("command", [])) == ("unit test framework",)
            or (
                test_command is not None
                and tuple(item.get("command", [])) == test_command
            )
        ]
        attempts = [
            cls._format_attempt(item)
            for item in state.attempts
        ]
        violations = cls._scope_violations(state.scope_violations, result.errors)
        unresolved = (
            [str(issue) for issue in result.errors]
            if result.status in {"failed", "needs_clarification", "blocked_by_guardrail"}
            else []
        )
        commit_hashes = (
            [result.outputs.commit]
            if isinstance(result.outputs.commit, str) and result.outputs.commit
            else []
        )
        assumptions = list(result.outputs.assumptions)
        max_iterations = (
            task.constraints.max_iterations
            if task is not None
            else state.max_iterations
        )
        return cls(
            task_id=str(task_id),
            run_id=str(run_id),
            ticket_id=ticket if isinstance(ticket, str) else None,
            task_branch=branch if isinstance(branch, str) else None,
            base_branch=base if isinstance(base, str) else None,
            commit_hashes=commit_hashes,
            modified_files=files,
            change_summary=change_summary,
            linting_status=(
                "Executed"
                if any(not item["tool_unavailable"] for item in lint_results)
                else "Not run"
            ),
            lint_results=lint_results,
            unit_test_status=(
                "Executed"
                if any(not item["tool_unavailable"] for item in test_results)
                else "Not run"
            ),
            unit_test_results=test_results,
            repair_attempts=attempts,
            repair_attempt_count=sum(
                1 for attempt in attempts if attempt["type"] == "repair"
            ),
            max_iterations=max_iterations,
            assumptions=assumptions,
            unresolved_issues=unresolved,
            scope_violations=violations,
            final_execution_status=result.status,
        )

    @staticmethod
    def _format_check(check: dict[str, object]) -> dict[str, object]:
        command = [str(part) for part in check.get("command", [])]
        passed = check.get("passed") is True
        tool_unavailable = check.get("tool_unavailable") is True
        output = str(check.get("output", ""))
        failure_output = None
        if not passed:
            lines = [line.strip() for line in output.splitlines() if line.strip()]
            failure_output = "\n".join(lines[-8:])[-1200:] or "No failure output captured."
        tool = Path(command[0]).name if command else "Unknown tool"
        if len(command) >= 3 and command[1] == "-m":
            tool = command[2]
        return {
            "tool": tool,
            "command": command,
            "status": "Not run" if tool_unavailable else "Passed" if passed else "Failed",
            "passed": passed,
            "exit_code": check.get("exit_code"),
            "tool_unavailable": tool_unavailable,
            "failure_output": failure_output,
        }

    @staticmethod
    def _format_attempt(attempt: dict[str, object]) -> dict[str, object]:
        touched = attempt.get("changed_paths", [])
        failed_checks = attempt.get("failed_checks", [])
        trigger = attempt.get("trigger_reason")
        if not trigger and failed_checks:
            trigger = "; ".join(
                " ".join(str(part) for part in item.get("command", []))
                for item in failed_checks
            )
        return {
            "attempt": attempt.get("attempt"),
            "type": attempt.get("type", "implementation"),
            "repair_attempt": attempt.get("repair_attempt", 0),
            "trigger_reason": str(trigger or "Initial implementation requested by task."),
            "files_touched": [str(path) for path in touched],
            "action_taken": ", ".join(str(path) for path in touched)
            or "Generated and evaluated an implementation patch.",
            "outcome": str(attempt.get("outcome", "unknown")),
        }

    @staticmethod
    def _scope_violations(
        violations: list[dict[str, object]],
        errors: list[str],
    ) -> list[dict[str, object]]:
        report: list[dict[str, object]] = []
        for violation in violations:
            if violation not in report:
                report.append(violation)
        for error in errors:
            try:
                payload = json.loads(error)
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict) or not str(payload.get("code", "")).startswith(
                "GUARDRAIL_"
            ):
                continue
            offending_paths = payload.get(
                "unauthorized_paths",
                payload.get("paths", payload.get("offending_paths", [])),
            )
            items = payload.get("packages", [])
            violation = {
                "code": str(payload["code"]),
                "message": str(payload.get("message", "Guardrail violation.")),
                "offending_paths": [str(path) for path in offending_paths]
                if isinstance(offending_paths, list)
                else [],
                "offending_items": [str(item) for item in items]
                if isinstance(items, list)
                else [],
            }
            if violation not in report:
                report.append(violation)
        return report
