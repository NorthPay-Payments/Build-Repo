"""Task-to-branch execution loop for the Builder Agent."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path

from builder_agent.approval import ApprovalContext, verify_task_approval
from builder_agent.audit_report import AuditExecutionState, ImplementationAuditReport
from builder_agent.contracts import (
    MAX_REPAIR_ATTEMPTS,
    Artifact,
    Metrics,
    ResultEnvelope,
    ResultOutputs,
    TaskEnvelope,
    validate_task_envelope,
)
from builder_agent.guardrails import (
    GuardrailViolation,
    check_allowed_paths,
    check_budget,
    check_code_security,
    check_dependency_changes,
    check_secrets,
    check_target_branch,
    check_task_security,
    check_test_changes,
    validate_allowed_path_patterns,
)
from builder_agent.llm_client import (
    ContextAwareLLMClient,
    LLMClient,
)
from builder_agent.project_tools import discover_project_tools
from builder_agent.repository_context import RepositoryContext, build_repository_context
from builder_agent.sandbox import CommandResult, DiffSummary, LocalSandbox


class BuilderAgent:
    """Build a feature-branch patch and return a Contract v0.1 result."""

    def __init__(
        self,
        llm_client: LLMClient,
        repo_path: str | Path,
        lint_command: Sequence[str] | None = None,
        test_command: Sequence[str] | None = None,
        format_command: Sequence[str] | None = None,
        approval_context: ApprovalContext | None = None,
    ) -> None:
        self.llm_client = llm_client
        self.repo_path = Path(repo_path).resolve()
        self.lint_command = tuple(lint_command) if lint_command is not None else None
        self.test_command = tuple(test_command) if test_command is not None else None
        self.format_command = tuple(format_command) if format_command is not None else None
        self.approval_context = approval_context
        if self.lint_command == () or self.test_command == () or self.format_command == ():
            raise ValueError("Configured development-tool commands must not be empty.")

    def run(self, task_envelope: TaskEnvelope | Mapping) -> ResultEnvelope:
        audit_state = AuditExecutionState()
        result = self._run(task_envelope, audit_state)
        report = ImplementationAuditReport.from_execution(task_envelope, result, audit_state)
        report_directory = self.repo_path / "sandbox_runs" / report.run_id
        report_directory.mkdir(parents=True, exist_ok=True)
        json_path = report_directory / "implementation_audit_report.json"
        markdown_path = report_directory / "implementation_audit_report.md"
        json_path.write_text(report.to_json() + "\n", encoding="utf-8")
        markdown_path.write_text(report.to_markdown(), encoding="utf-8")
        artifacts = [
            *result.artifacts,
            Artifact(
                type="audit_report",
                uri=str(json_path.relative_to(self.repo_path)),
            ),
            Artifact(
                type="audit_report_markdown",
                uri=str(markdown_path.relative_to(self.repo_path)),
            ),
        ]
        return replace(result, artifacts=artifacts)

    def _run(
        self,
        task_envelope: TaskEnvelope | Mapping,
        audit_state: AuditExecutionState,
    ) -> ResultEnvelope:
        started = time.monotonic()
        try:
            task = (
                task_envelope
                if isinstance(task_envelope, TaskEnvelope)
                else validate_task_envelope(dict(task_envelope))
            )
        except (ValueError, TypeError) as error:
            raw = task_envelope if isinstance(task_envelope, Mapping) else {}
            if self._has_missing_allowed_paths(raw):
                return self._result(
                    run_id=self._safe_id(raw.get("run_id"), r"run-[0-9]+", "run-0"),
                    task_id=self._safe_id(raw.get("task_id"), r"t-[0-9]+", "t-0"),
                    status="blocked_by_guardrail",
                    summary="Execution was blocked because task allowed_paths is missing or empty.",
                    errors=[
                        self._path_violation_error(
                            "Task allowed_paths must be present and non-empty.",
                            unauthorized_paths=(),
                            allowed_paths=(),
                        )
                    ],
                )
            return self._result(
                run_id=self._safe_id(raw.get("run_id"), r"run-[0-9]+", "run-0"),
                task_id=self._safe_id(raw.get("task_id"), r"t-[0-9]+", "t-0"),
                status="failed",
                summary="Task envelope validation failed.",
                errors=[str(error)],
            )

        base_result = {
            "run_id": task.run_id,
            "task_id": task.task_id,
        }
        audit_state.task = task
        audit_state.max_iterations = task.constraints.max_iterations
        repair_attempts = 0
        tokens = 0
        artifacts: list[Artifact] = []
        context_artifact: Artifact | None = None
        check_report_artifact: Artifact | None = None
        context_assumptions: list[str] = []
        check_results = audit_state.check_results
        failure_analysis: list[dict[str, object]] = []
        attempt_history = audit_state.attempts
        changed_files: list[dict[str, int | str]] = []
        diff_summary = "No modified files."
        validated_diff: DiffSummary | None = None
        implementation_report_artifact: Artifact | None = None
        stopped_for_existing_failures = False
        branch = task.inputs.repo_ref.branch
        commit: str | None = None
        try:
            if task.agent != "builder" or task.type != "implement_task":
                raise ValueError(
                    "Builder Agent requires agent='builder' and type='implement_task'."
                )
            repair_limit = task.constraints.max_iterations
            if (
                isinstance(repair_limit, bool)
                or not isinstance(repair_limit, int)
                or not 0 <= repair_limit <= MAX_REPAIR_ATTEMPTS
            ):
                raise GuardrailViolation(
                    f"Repair limit must be an integer from 0 to {MAX_REPAIR_ATTEMPTS}."
                )
            verify_task_approval(task, self.approval_context)
            security_fields = {
                "task_spec.title": task.inputs.task_spec.title,
                "task_spec.description": task.inputs.task_spec.description,
                **{
                    f"task_spec.acceptance[{i}]": value
                    for i, value in enumerate(task.inputs.task_spec.acceptance)
                },
            }
            if task.inputs.repair_context is not None:
                security_fields.update(
                    {
                        f"repair_context.defects[{i}].description": defect.description
                        for i, defect in enumerate(task.inputs.repair_context.defects)
                    }
                )
            check_task_security(security_fields)
            check_target_branch(branch)
            allowed_paths = validate_allowed_path_patterns(task.constraints.allowed_paths or [])
            no_new_dependencies = task.constraints.no_new_dependencies is not False
            approved_dependencies = (
                frozenset(self.approval_context.approved_dependencies)
                if self.approval_context is not None
                else frozenset()
            )
            project_tools = discover_project_tools(self.repo_path)
            lint_command = self.lint_command or project_tools.lint_command
            test_command = self.test_command or project_tools.test_command
            format_command = self.format_command or project_tools.format_command
            linter_name = (
                project_tools.linter
                if self.lint_command is None
                else Path(self.lint_command[0]).name
            )
            formatter_name = (
                project_tools.formatter
                if self.format_command is None
                else Path(self.format_command[0]).name
            )
            test_framework = (
                project_tools.test_framework
                if self.test_command is None
                else Path(self.test_command[0]).name
            )
            audit_state.lint_command = lint_command
            audit_state.format_command = format_command
            audit_state.test_command = test_command
            check_budget(
                tokens=0,
                seconds=time.monotonic() - started,
                iterations=repair_attempts,
                max_tokens=task.budget.max_tokens,
                max_seconds=task.budget.max_seconds,
                max_iterations=task.constraints.max_iterations,
            )
            acceptance = task.inputs.task_spec.acceptance
            vague = {"", "tbd", "todo", "n/a", "to be determined"}
            if not acceptance or any(item.strip().lower() in vague for item in acceptance):
                return self._result(
                    **base_result,
                    status="needs_clarification",
                    branch=branch,
                    summary="Acceptance criteria are empty or ambiguous.",
                    metrics=self._metrics(repair_attempts, tokens, started),
                )

            with LocalSandbox(
                repo_path=self.repo_path,
                branch=branch,
                base=task.inputs.repo_ref.base,
                run_id=task.run_id,
                lint_command=lint_command,
                test_command=test_command,
                format_command=format_command,
                allowed_paths=allowed_paths,
                no_new_dependencies=no_new_dependencies,
                approved_dependencies=approved_dependencies,
            ) as sandbox:
                audit_state.branch_started = True
                if sandbox.worktree is None:
                    raise RuntimeError("Sandbox worktree was not initialized.")
                repository_context = build_repository_context(sandbox.worktree, task)
                check_task_security(
                    {
                        f"repository:{item.path}": item.content
                        for item in (
                            *repository_context.relevant_files,
                            *repository_context.conventions,
                        )
                    }
                )
                context_assumptions = list(repository_context.assumptions)
                context_artifact = self._write_context_report(
                    repository_context,
                    task.run_id,
                )
                context_issues = [
                    *repository_context.constraint_conflicts,
                    *repository_context.missing_information,
                ]
                if context_issues:
                    return self._result(
                        **base_result,
                        status="needs_clarification",
                        branch=branch,
                        summary="Repository context needs clarification before implementation.",
                        artifacts=[context_artifact],
                        assumptions=context_assumptions,
                        errors=context_issues,
                        metrics=self._metrics(repair_attempts, tokens, started),
                    )

                baseline_checks = sandbox.run_checks()
                baseline_entries = self._check_report_entries(
                    baseline_checks,
                    iteration=0,
                    phase="baseline",
                )
                check_results.extend(baseline_entries)
                check_report_artifact = self._write_check_report(
                    task.run_id,
                    check_results,
                )
                check_budget(
                    tokens=tokens,
                    seconds=time.monotonic() - started,
                    iterations=repair_attempts,
                    max_tokens=task.budget.max_tokens,
                    max_seconds=task.budget.max_seconds,
                    max_iterations=task.constraints.max_iterations,
                )
                if any(check.tool_unavailable for check in baseline_checks):
                    implementation_report_artifact = self._write_implementation_report(
                        task=task,
                        branch=branch,
                        commit=None,
                        status="failed",
                        modified_files=changed_files,
                        diff_summary=diff_summary,
                        assumptions=context_assumptions,
                        checks=check_results,
                        failure_analysis=failure_analysis,
                        attempts=attempt_history,
                    )
                    return self._result(
                        **base_result,
                        status="failed",
                        branch=branch,
                        summary="A required project development tool is unavailable.",
                        artifacts=self._report_artifacts(
                            context_artifact,
                            check_report_artifact,
                            implementation_report_artifact,
                        ),
                        assumptions=context_assumptions,
                        errors=[self._format_check_output(baseline_checks)],
                        metrics=self._metrics(repair_attempts, tokens, started),
                    )

                previous_output = ""
                checks: list[CommandResult] = []
                for attempt in range(1, task.constraints.max_iterations + 2):
                    check_budget(
                        tokens=tokens,
                        seconds=time.monotonic() - started,
                        iterations=repair_attempts,
                        max_tokens=task.budget.max_tokens,
                        max_seconds=task.budget.max_seconds,
                        max_iterations=task.constraints.max_iterations,
                    )
                    repair_attempt = max(0, attempt - 1)
                    attempt_record: dict[str, object] = {
                        "attempt": attempt,
                        "type": "initial_implementation" if attempt == 1 else "repair",
                        "repair_attempt": repair_attempt,
                        "outcome": "in_progress",
                        "changed_paths": [],
                        "checks": [],
                        "trigger_reason": (
                            "Initial implementation requested by task."
                            if attempt == 1
                            else previous_output or "Repair requested after failed verification."
                        ),
                    }
                    attempt_history.append(attempt_record)
                    if attempt > 1:
                        repair_attempts = repair_attempt
                    if previous_output:
                        check_task_security({"repair_check_feedback": previous_output})
                    if isinstance(self.llm_client, ContextAwareLLMClient):
                        response = self.llm_client.generate_with_context(
                            task,
                            attempt,
                            previous_output,
                            repository_context,
                        )
                    else:
                        response = self.llm_client.generate(
                            task,
                            attempt,
                            previous_output,
                        )
                    if response.tokens < 0:
                        attempt_record["outcome"] = "invalid_response"
                        raise RuntimeError("LLM client returned a negative token count.")
                    tokens += response.tokens
                    check_budget(
                        tokens=tokens,
                        seconds=time.monotonic() - started,
                        iterations=repair_attempts,
                        max_tokens=task.budget.max_tokens,
                        max_seconds=task.budget.max_seconds,
                        max_iterations=task.constraints.max_iterations,
                    )
                    if response.file_edits:
                        sandbox.apply_file_edits(response.file_edits)
                    else:
                        sandbox.apply_patch(response.patch)
                    paths = sandbox.modified_paths()
                    changes = sandbox.file_changes(paths)
                    attempt_record["changed_paths"] = paths
                    diff_summary, changed_files = self._summarize_changes(changes)
                    audit_state.change_summary = diff_summary
                    audit_state.diff_inventory = sandbox.diff_inventory()
                    check_allowed_paths(
                        paths,
                        allowed_paths,
                        root=str(sandbox.worktree),
                    )
                    task_text = " ".join(
                        (
                            task.inputs.task_spec.title,
                            task.inputs.task_spec.description,
                            *task.inputs.task_spec.acceptance,
                        )
                    )
                    check_test_changes(changes, task_text)
                    check_dependency_changes(changes, no_new_dependencies, approved_dependencies)
                    check_secrets({path: current for path, (_, current) in changes.items()})

                    check_code_security(changes)
                    checks = sandbox.run_checks()
                    audit_state.diff_inventory = sandbox.diff_inventory()
                    check_results.extend(
                        self._check_report_entries(
                            checks,
                            iteration=attempt,
                            phase="implementation",
                            attempt_type=str(attempt_record["type"]),
                            repair_attempt=repair_attempt,
                        )
                    )
                    current_check_report_artifact = self._write_check_report(
                        task.run_id,
                        check_results,
                    )
                    check_report_artifact = current_check_report_artifact
                    attempt_record["checks"] = [
                        {
                            "command": list(check.command),
                            "exit_code": check.exit_code,
                            "passed": check.passed,
                            "tool_unavailable": check.tool_unavailable,
                        }
                        for check in checks
                    ]
                    attempt_record["failed_checks"] = [
                        {
                            "command": list(check.command),
                            "exit_code": check.exit_code,
                            "tool_unavailable": check.tool_unavailable,
                            "diagnostics": self._diagnostic_lines(check.output),
                        }
                        for check in checks
                        if not check.passed
                    ]
                    attempt_record["outcome"] = (
                        "checks_passed"
                        if all(check.passed for check in checks)
                        else "checks_failed"
                    )
                    iteration_analysis = self._analyze_check_failures(
                        baseline_checks=baseline_checks,
                        checks=checks,
                        iteration=attempt,
                        modified_paths=paths,
                        relevant_paths=[
                            item.path
                            for item in (
                                *repository_context.relevant_files,
                                *repository_context.conventions,
                            )
                        ],
                        relevant_symbols=[
                            symbol
                            for item in repository_context.relevant_files
                            for symbol in item.symbols
                        ],
                        task=task,
                    )
                    failure_analysis.extend(iteration_analysis)
                    previous_output = self._format_repair_feedback(checks, iteration_analysis)
                    check_budget(
                        tokens=tokens,
                        seconds=time.monotonic() - started,
                        iterations=repair_attempts,
                        max_tokens=task.budget.max_tokens,
                        max_seconds=task.budget.max_seconds,
                        max_iterations=task.constraints.max_iterations,
                    )
                    if any(check.tool_unavailable for check in checks):
                        attempt_record["outcome"] = "tool_unavailable"
                        implementation_report_artifact = self._write_implementation_report(
                            task=task,
                            branch=branch,
                            commit=None,
                            status="failed",
                            modified_files=changed_files,
                            diff_summary=diff_summary,
                            assumptions=context_assumptions,
                            checks=check_results,
                            failure_analysis=failure_analysis,
                            attempts=attempt_history,
                        )
                        return self._result(
                            **base_result,
                            status="failed",
                            branch=branch,
                            summary="A required project development tool is unavailable.",
                            artifacts=[
                                context_artifact,
                                current_check_report_artifact,
                                implementation_report_artifact,
                            ],
                            assumptions=context_assumptions,
                            errors=[previous_output],
                            metrics=self._metrics(repair_attempts, tokens, started),
                        )
                    if all(result.passed for result in checks):
                        attempt_record["outcome"] = "succeeded"
                        validated_diff = sandbox.validate_final_diff()
                        audit_state.validated_diff = validated_diff.to_dict()
                        audit_state.diff_inventory = {
                            "added": validated_diff.added,
                            "modified": validated_diff.modified,
                            "deleted": validated_diff.deleted,
                            "renamed": [
                                {"from": source, "to": destination}
                                for source, destination in validated_diff.renamed
                            ],
                        }
                        diff_summary = validated_diff.summary
                        audit_state.change_summary = diff_summary
                        changed_files = [
                            {
                                "path": item.path,
                                "insertions": item.insertions,
                                "deletions": item.deletions,
                            }
                            for item in validated_diff.files
                        ]
                        attempt_record["final_diff"] = validated_diff.to_dict()
                        artifact_path = self.repo_path / "sandbox_runs" / task.run_id / "patch.diff"
                        commit = sandbox.commit(
                            f"Implement {task.task_id}: {task.inputs.ticket_id}",
                            expected_diff=validated_diff,
                        )
                        sandbox.export_patch(artifact_path, validated_diff.patch)
                        bundle_path = artifact_path.with_name("task-branch.bundle")
                        sandbox.export_bundle(bundle_path)
                        implementation_report_artifact = self._write_implementation_report(
                            task=task,
                            branch=branch,
                            commit=commit,
                            status="succeeded",
                            modified_files=changed_files,
                            diff_summary=diff_summary,
                            assumptions=context_assumptions,
                            checks=check_results,
                            failure_analysis=failure_analysis,
                            attempts=attempt_history,
                            validated_diff=validated_diff,
                        )
                        configured_lint_tools = [
                            name for name in (linter_name, formatter_name) if name is not None
                        ]
                        artifacts.append(
                            Artifact(
                                type="patch",
                                uri=str(artifact_path.relative_to(self.repo_path)),
                            )
                        )
                        artifacts.append(
                            Artifact(
                                type="git_bundle",
                                uri=str(bundle_path.relative_to(self.repo_path)),
                            )
                        )
                        artifacts.append(current_check_report_artifact)
                        artifacts.append(implementation_report_artifact)
                        artifacts.append(context_artifact)
                        return self._result(
                            **base_result,
                            status="succeeded",
                            branch=branch,
                            commit=commit,
                            summary=(
                                f"Implemented {task.inputs.ticket_id}; {diff_summary}; "
                                f"{', '.join(configured_lint_tools) or 'lint checks'} "
                                f"and {test_framework or 'unit tests'} passed."
                            ),
                            artifacts=artifacts,
                            assumptions=context_assumptions,
                            metrics=self._metrics(repair_attempts, tokens, started),
                        )
                    if not any(item["repair_actionable"] is True for item in iteration_analysis):
                        attempt_record["outcome"] = "stopped_on_unrelated_or_undetermined_failure"
                        stopped_for_existing_failures = True
                        break

                if (
                    not stopped_for_existing_failures
                    and attempt_history
                    and repair_attempts >= task.constraints.max_iterations
                    and attempt_history[-1]["outcome"] == "checks_failed"
                ):
                    attempt_history[-1]["outcome"] = "repair_limit_reached"
                failure_details = self._format_check_output(checks)
                implementation_report_artifact = self._write_implementation_report(
                    task=task,
                    branch=branch,
                    commit=None,
                    status="failed",
                    modified_files=changed_files,
                    diff_summary=diff_summary,
                    assumptions=context_assumptions,
                    checks=check_results,
                    failure_analysis=failure_analysis,
                    attempts=attempt_history,
                )
                failure_artifacts = [context_artifact]
                if check_report_artifact is not None:
                    failure_artifacts.append(check_report_artifact)
                failure_artifacts.append(implementation_report_artifact)
                return self._result(
                    **base_result,
                    status="failed",
                    branch=branch,
                    summary=(
                        self._format_failure_summary(
                            checks=checks,
                            attempts=attempt_history,
                            repair_attempts=repair_attempts,
                            repair_limit=task.constraints.max_iterations,
                            stopped_for_existing_failures=stopped_for_existing_failures,
                        )
                    ),
                    artifacts=failure_artifacts,
                    assumptions=context_assumptions,
                    errors=[failure_details] if failure_details else [],
                    metrics=self._metrics(repair_attempts, tokens, started),
                )
        except GuardrailViolation as error:
            audit_state.scope_violations.append(
                {
                    "code": error.code or "GUARDRAIL_VIOLATION",
                    "message": str(error),
                    "offending_paths": list(error.unauthorized_paths)
                    or [
                        str(path)
                        for path in error.details.get(
                            "paths", error.details.get("offending_paths", [])
                        )
                    ],
                    "offending_items": self._guardrail_items(error.details),
                }
            )
            if attempt_history:
                attempt_history[-1]["outcome"] = "blocked_by_guardrail"
                attempt_history[-1]["reason"] = str(error)
                if error.code in {
                    "GUARDRAIL_PATH_VIOLATION",
                    "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                    "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                    "GUARDRAIL_INJECTION_VIOLATION",
                    "GUARDRAIL_DEPENDENCY_VIOLATION",
                    "GUARDRAIL_DIFF_VIOLATION",
                    "GUARDRAIL_UNRELATED_CHANGE",
                    "GUARDRAIL_BRANCH_VIOLATION",
                    "GUARDRAIL_SECRET_VIOLATION",
                    "GUARDRAIL_BUDGET_VIOLATION",
                }:
                    attempt_history[-1]["guardrail"] = {
                        "code": error.code,
                        **(
                            {
                                "unauthorized_paths": list(error.unauthorized_paths),
                                "allowed_paths": list(error.allowed_paths),
                            }
                            if error.code == "GUARDRAIL_PATH_VIOLATION"
                            else {
                                **error.details,
                                **(
                                    {"unauthorized_paths": list(error.unauthorized_paths)}
                                    if error.unauthorized_paths
                                    else {}
                                ),
                            }
                        ),
                    }
            elif error.code in {
                "GUARDRAIL_DEPENDENCY_VIOLATION",
                "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                "GUARDRAIL_INJECTION_VIOLATION",
            }:
                attempt_history.append(
                    {
                        "attempt": 0,
                        "type": "preflight_guardrail",
                        "repair_attempt": 0,
                        "outcome": "blocked_by_guardrail",
                        "reason": str(error),
                        "changed_paths": [],
                        "guardrail": {"code": error.code, **error.details},
                    }
                )
            if (check_results or attempt_history) and implementation_report_artifact is None:
                implementation_report_artifact = self._write_implementation_report(
                    task=task,
                    branch=branch,
                    commit=commit,
                    status="blocked_by_guardrail",
                    modified_files=changed_files,
                    diff_summary=diff_summary,
                    assumptions=context_assumptions,
                    checks=check_results,
                    failure_analysis=failure_analysis,
                    attempts=attempt_history,
                    validated_diff=validated_diff,
                )
            return self._result(
                **base_result,
                status="blocked_by_guardrail",
                branch=(
                    None
                    if error.code
                    in {
                        "GUARDRAIL_PATH_VIOLATION",
                        "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                        "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                        "GUARDRAIL_INJECTION_VIOLATION",
                        "GUARDRAIL_DEPENDENCY_VIOLATION",
                        "GUARDRAIL_DIFF_VIOLATION",
                        "GUARDRAIL_UNRELATED_CHANGE",
                    }
                    else branch
                ),
                commit=(
                    None
                    if error.code
                    in {
                        "GUARDRAIL_PATH_VIOLATION",
                        "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                        "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                        "GUARDRAIL_INJECTION_VIOLATION",
                        "GUARDRAIL_DEPENDENCY_VIOLATION",
                        "GUARDRAIL_DIFF_VIOLATION",
                        "GUARDRAIL_UNRELATED_CHANGE",
                    }
                    else commit
                ),
                summary="Execution was blocked by a deterministic guardrail.",
                artifacts=self._report_artifacts(
                    context_artifact,
                    check_report_artifact,
                    implementation_report_artifact,
                ),
                assumptions=context_assumptions,
                errors=[
                    self._structured_guardrail_error(error)
                    if error.code
                    in {
                        "GUARDRAIL_PATH_VIOLATION",
                        "GUARDRAIL_SENSITIVE_DATA_VIOLATION",
                        "GUARDRAIL_AUTH_BYPASS_VIOLATION",
                        "GUARDRAIL_INJECTION_VIOLATION",
                        "GUARDRAIL_DEPENDENCY_VIOLATION",
                        "GUARDRAIL_DIFF_VIOLATION",
                        "GUARDRAIL_UNRELATED_CHANGE",
                    }
                    else str(error)
                ],
                metrics=self._metrics(repair_attempts, tokens, started),
            )
        except (OSError, RuntimeError, ValueError) as error:
            if attempt_history:
                attempt_history[-1]["outcome"] = "execution_error"
                attempt_history[-1]["reason"] = str(error)
            if check_results and implementation_report_artifact is None:
                implementation_report_artifact = self._write_implementation_report(
                    task=task,
                    branch=branch,
                    commit=commit,
                    status="failed",
                    modified_files=changed_files,
                    diff_summary=diff_summary,
                    assumptions=context_assumptions,
                    checks=check_results,
                    failure_analysis=failure_analysis,
                    attempts=attempt_history,
                    validated_diff=validated_diff,
                )
            return self._result(
                **base_result,
                status="failed",
                branch=branch,
                commit=commit,
                summary="Builder execution failed.",
                artifacts=self._report_artifacts(
                    context_artifact,
                    check_report_artifact,
                    implementation_report_artifact,
                ),
                assumptions=context_assumptions,
                errors=[str(error)],
                metrics=self._metrics(repair_attempts, tokens, started),
            )

    @staticmethod
    def _guardrail_items(details: Mapping[str, object]) -> list[str]:
        items = details.get(
            "packages",
            details.get(
                "offending_items",
                details.get("branch", details.get("install_command")),
            ),
        )
        if items is None:
            return []
        if isinstance(items, (list, tuple, set, frozenset)):
            return [str(item) for item in items]
        return [str(items)]

    def _write_context_report(
        self,
        context: RepositoryContext,
        run_id: str,
    ) -> Artifact:
        report_path = self.repo_path / "sandbox_runs" / run_id / "context.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(context.report_payload(), indent=2) + "\n",
            encoding="utf-8",
        )
        return Artifact(
            type="context_report",
            uri=str(report_path.relative_to(self.repo_path)),
        )

    def _write_check_report(
        self,
        run_id: str,
        checks: list[dict[str, object]],
    ) -> Artifact:
        report_path = self.repo_path / "sandbox_runs" / run_id / "checks.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
        return Artifact(
            type="check_report",
            uri=str(report_path.relative_to(self.repo_path)),
        )

    @staticmethod
    def _report_artifacts(*artifacts: Artifact | None) -> list[Artifact]:
        return [artifact for artifact in artifacts if artifact is not None]

    def _write_implementation_report(
        self,
        task: TaskEnvelope,
        branch: str,
        commit: str | None,
        status: str,
        modified_files: list[dict[str, int | str]],
        diff_summary: str,
        assumptions: list[str],
        checks: list[dict[str, object]],
        failure_analysis: list[dict[str, object]],
        attempts: list[dict[str, object]],
        validated_diff: DiffSummary | None = None,
    ) -> Artifact:
        report_path = self.repo_path / "sandbox_runs" / task.run_id / "implementation.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "task_id": task.task_id,
            "ticket_id": task.inputs.ticket_id,
            "branch": branch,
            "commit": commit,
            "commit_message": (
                f"Implement {task.task_id}: {task.inputs.ticket_id}" if commit else None
            ),
            "status": status,
            "modified_files": modified_files,
            "diff_summary": diff_summary,
            "validated_diff": validated_diff.to_dict() if validated_diff is not None else None,
            "assumptions_requiring_review": assumptions,
            "checks": checks,
            "failed_checks": [check for check in checks if check["passed"] is False],
            "failure_analysis": failure_analysis,
            "attempts": attempts,
            "attempt_summary": self._attempt_summary(attempts),
            "unresolved_checks": self._latest_failed_check_entries(checks),
            "unresolved_problems": self._unresolved_problem_entries(
                checks,
                failure_analysis,
                attempts,
            ),
        }
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return Artifact(
            type="implementation_report",
            uri=str(report_path.relative_to(self.repo_path)),
        )

    @staticmethod
    def _safe_id(value: object, pattern: str, fallback: str) -> str:
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else fallback

    @staticmethod
    def _has_missing_allowed_paths(raw: Mapping) -> bool:
        constraints = raw.get("constraints")
        if not isinstance(constraints, Mapping) or "allowed_paths" not in constraints:
            return True
        paths = constraints["allowed_paths"]
        return paths is None or paths == []

    @staticmethod
    def _path_violation_error(
        message: str,
        *,
        unauthorized_paths: Sequence[str],
        allowed_paths: Sequence[str],
    ) -> str:
        return json.dumps(
            {
                "code": "GUARDRAIL_PATH_VIOLATION",
                "message": message,
                "unauthorized_paths": list(unauthorized_paths),
                "allowed_paths": list(allowed_paths),
            },
            sort_keys=True,
        )

    @staticmethod
    def _structured_guardrail_error(error: GuardrailViolation) -> str:
        payload: dict[str, object] = {
            "code": error.code,
            "message": str(error),
        }
        if error.unauthorized_paths:
            payload["unauthorized_paths"] = list(error.unauthorized_paths)
        if error.code == "GUARDRAIL_PATH_VIOLATION":
            payload["allowed_paths"] = list(error.allowed_paths)
        payload.update(error.details)
        return json.dumps(payload, sort_keys=True)

    @staticmethod
    def _format_check_output(checks: list[CommandResult]) -> str:
        return "\n".join(
            (
                f"Failed check: $ {' '.join(check.command)} (exit {check.exit_code})\n"
                f"{check.output or '<no output>'}"
            )
            for check in checks
            if not check.passed
        )

    @staticmethod
    def _latest_failed_check_entries(checks: list[dict[str, object]]) -> list[dict[str, object]]:
        implementation_checks = [
            check for check in checks if check.get("phase") == "implementation"
        ]
        latest_checks = implementation_checks or [
            check for check in checks if check.get("phase") == "baseline"
        ]
        if not latest_checks:
            return []
        latest_iteration = max(int(check["iteration"]) for check in latest_checks)
        return [
            check
            for check in latest_checks
            if check["iteration"] == latest_iteration and check["passed"] is False
        ]

    @staticmethod
    def _attempt_summary(attempts: list[dict[str, object]]) -> list[str]:
        summaries = []
        for attempt in attempts:
            attempt_type = attempt["type"]
            if attempt_type == "initial_implementation":
                label = "Initial implementation"
            elif "repair_attempt" in attempt:
                label = f"Repair {attempt['repair_attempt']}"
            else:
                label = "Preflight"
            changed_paths = attempt.get("changed_paths", [])
            changed = ", ".join(str(path) for path in changed_paths) or "no files changed"
            failed_checks = attempt.get("failed_checks", [])
            failed = (
                ", ".join(
                    " ".join(str(part) for part in check["command"]) for check in failed_checks
                )
                or "none"
            )
            summary = (
                f"{label}: {attempt['outcome']}; changed paths: {changed}; failed checks: {failed}"
            )
            reason = attempt.get("reason")
            if reason:
                summary += f"; reason: {reason}"
            summaries.append(summary)
        return summaries

    @staticmethod
    def _unresolved_problem_entries(
        checks: list[dict[str, object]],
        failure_analysis: list[dict[str, object]],
        attempts: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        unresolved_checks = BuilderAgent._latest_failed_check_entries(checks)
        if not unresolved_checks:
            return []
        latest_attempt = attempts[-1]["attempt"] if attempts else None
        latest_analysis = [
            item
            for item in failure_analysis
            if item.get("iteration") == latest_attempt
            and item.get("classification") != "resolved_baseline_failure"
        ]
        analysis_by_command = {tuple(item["command"]): item for item in latest_analysis}
        problems = []
        for check in unresolved_checks:
            analysis = analysis_by_command.get(tuple(check["command"]))
            problems.append(
                {
                    "command": check["command"],
                    "classification": (analysis["classification"] if analysis else "undetermined"),
                    "confidence": analysis["confidence"] if analysis else "low",
                    "root_cause": (
                        analysis["root_cause"]
                        if analysis
                        else "The check failed without an implementation-phase diagnosis."
                    ),
                    "diagnostics": (
                        analysis["diagnostics"]
                        if analysis
                        else BuilderAgent._diagnostic_lines(str(check["output"]))
                    ),
                }
            )
        return problems

    @staticmethod
    def _format_failure_summary(
        checks: list[CommandResult],
        attempts: list[dict[str, object]],
        repair_attempts: int,
        repair_limit: int,
        stopped_for_existing_failures: bool,
    ) -> str:
        failed_checks = [check for check in checks if not check.passed]
        check_names = ", ".join(" ".join(check.command) for check in failed_checks) or "none"
        diagnostics = sorted(
            {
                diagnostic
                for check in failed_checks
                for diagnostic in BuilderAgent._diagnostic_lines(check.output)
            }
        )
        problem_summary = "; ".join(diagnostics) or "no diagnostic output was captured"
        attempt_summary = "; ".join(BuilderAgent._attempt_summary(attempts))
        if stopped_for_existing_failures:
            reason = (
                "Checks failed with existing or undiagnosed failures; "
                "no unrelated fixes were attempted."
            )
        else:
            reason = f"Checks remained failing after the repair limit of {repair_limit}."
        return (
            f"{reason} Repairs attempted: {repair_attempts}. "
            f"Unresolved checks: {check_names}. "
            f"Unresolved problems: {problem_summary}. "
            f"Attempt summary: {attempt_summary or 'no implementation attempts recorded'}."
        )

    @staticmethod
    def _check_report_entries(
        checks: list[CommandResult],
        iteration: int,
        phase: str,
        attempt_type: str | None = None,
        repair_attempt: int | None = None,
    ) -> list[dict[str, object]]:
        entries = []
        for check in checks:
            entry: dict[str, object] = {
                "iteration": iteration,
                "phase": phase,
                "command": list(check.command),
                "exit_code": check.exit_code,
                "passed": check.passed,
                "tool_unavailable": check.tool_unavailable,
                "output": check.output,
            }
            if attempt_type is not None:
                entry["attempt_type"] = attempt_type
            if repair_attempt is not None:
                entry["repair_attempt"] = repair_attempt
            entries.append(entry)
        return entries

    @staticmethod
    def _diagnostic_lines(output: str) -> list[str]:
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        diagnostics = [
            line
            for line in lines
            if re.search(
                r"\b(?:failed|failure|error|assert(?:ion)?(?:error)?|traceback|exception)\b|^E\s",
                line,
                re.IGNORECASE,
            )
        ]
        return diagnostics[-5:] or lines[-3:]

    @staticmethod
    def _failure_signature(output: str) -> tuple[str, ...]:
        diagnostics = BuilderAgent._diagnostic_lines(output)
        normalized = []
        for line in diagnostics:
            line = re.sub(r"\s+", " ", line).lower()
            line = re.sub(r"\bin \d+(?:\.\d+)?s\b", "in <duration>s", line)
            normalized.append(line)
        return tuple(normalized)

    @staticmethod
    def _analyze_check_failures(
        baseline_checks: list[CommandResult],
        checks: list[CommandResult],
        iteration: int,
        modified_paths: list[str],
        relevant_paths: list[str],
        relevant_symbols: list[str],
        task: TaskEnvelope,
    ) -> list[dict[str, object]]:
        baseline_by_command = {check.command: check for check in baseline_checks}
        related_paths = sorted(set(modified_paths) | set(relevant_paths))
        task_text = " ".join(
            (
                task.inputs.task_spec.title,
                task.inputs.task_spec.description,
                *task.inputs.task_spec.acceptance,
            )
        ).lower()
        task_terms = {
            term
            for term in re.findall(r"[a-z0-9]+", task_text)
            if len(term) >= 4
            and term
            not in {
                "after",
                "also",
                "from",
                "into",
                "must",
                "only",
                "should",
                "task",
                "that",
                "then",
                "this",
                "with",
            }
        }
        analysis: list[dict[str, object]] = []

        for check in checks:
            baseline = baseline_by_command.get(check.command)
            if check.passed:
                if baseline is not None and not baseline.passed:
                    analysis.append(
                        {
                            "iteration": iteration,
                            "command": list(check.command),
                            "classification": "resolved_baseline_failure",
                            "confidence": "moderate",
                            "root_cause": (
                                "The check failed before implementation and passed "
                                "after the change."
                            ),
                            "diagnostics": BuilderAgent._diagnostic_lines(baseline.output),
                            "repair_actionable": False,
                        }
                    )
                continue

            evidence_text = " ".join((*check.command, check.output)).replace("\\", "/").lower()
            matched_paths = [
                path for path in related_paths if path.replace("\\", "/").lower() in evidence_text
            ]
            matched_symbols = [
                symbol
                for symbol in relevant_symbols
                if re.search(rf"\b{re.escape(symbol.lower())}\b", evidence_text)
            ]
            matched_task_terms = [
                term
                for term in sorted(task_terms)
                if re.search(rf"\b{re.escape(term)}\b", evidence_text)
            ]
            related_to_task = bool(matched_paths or matched_symbols or matched_task_terms)
            diagnostics = BuilderAgent._diagnostic_lines(check.output)
            baseline_failed = baseline is not None and not baseline.passed
            same_failure = (
                BuilderAgent._failure_signature(baseline.output)
                == BuilderAgent._failure_signature(check.output)
                if baseline_failed
                else None
            )

            if baseline is None or baseline.tool_unavailable:
                classification = "undetermined"
                confidence = "low"
                actionable = False
                cause = "No usable baseline result exists for this check."
            elif baseline.passed:
                classification = "likely_implementation_related"
                confidence = "moderate"
                actionable = True
                cause = "The baseline passed; this diagnostic appeared after implementation."
            elif same_failure and related_to_task:
                classification = "pre_existing_task_related"
                confidence = "moderate"
                actionable = True
                cause = "The same failure existed at baseline and is associated with task context."
            elif same_failure:
                classification = "pre_existing_unrelated"
                confidence = "high"
                actionable = False
                cause = "The same failure was present at baseline and does not match task context."
            elif related_to_task:
                classification = "changed_task_related_failure"
                confidence = "low"
                actionable = True
                cause = "The failure changed from baseline and mentions task-related code or terms."
            else:
                classification = "undetermined"
                confidence = "low"
                actionable = False
                cause = "The failure changed from baseline, but its cause is not attributable."

            if diagnostics:
                cause = f"{cause} Diagnostic: {'; '.join(diagnostics)}"
            analysis.append(
                {
                    "iteration": iteration,
                    "command": list(check.command),
                    "classification": classification,
                    "confidence": confidence,
                    "root_cause": cause,
                    "diagnostics": diagnostics,
                    "baseline_failed": baseline_failed,
                    "same_failure_as_baseline": same_failure,
                    "related_paths_in_output": matched_paths,
                    "related_symbols_in_output": matched_symbols,
                    "task_terms_in_output": matched_task_terms,
                    "repair_actionable": actionable,
                }
            )
        return analysis

    @staticmethod
    def _format_repair_feedback(
        checks: list[CommandResult],
        failure_analysis: list[dict[str, object]],
    ) -> str:
        actionable_commands = {
            tuple(item["command"]) for item in failure_analysis if item["repair_actionable"] is True
        }
        actionable_checks = [
            check for check in checks if not check.passed and check.command in actionable_commands
        ]
        feedback = (
            "Repair only the failures below that analysis identifies as likely related "
            "to this implementation. Do not edit unrelated code to resolve baseline "
            "failures. Do not change existing tests merely to silence a failure; "
            "change tests or test-runner configuration only when the acceptance criteria "
            "explicitly require it. Never skip or weaken tests to obtain a pass. "
            "Rerun the affected checks after the repair.\n"
            + BuilderAgent._format_check_output(actionable_checks)
        )
        unrelated = [
            item for item in failure_analysis if item["classification"] == "pre_existing_unrelated"
        ]
        if unrelated:
            feedback += (
                "\nOther failures matched the baseline and appear unrelated; do not "
                "change code to address them."
            )
        return feedback

    @staticmethod
    def _summarize_changes(
        changes: dict[str, tuple[str, str]],
    ) -> tuple[str, list[dict[str, int | str]]]:
        modified_files: list[dict[str, int | str]] = []
        for path, (previous, current) in sorted(changes.items()):
            matcher = SequenceMatcher(
                a=previous.splitlines(),
                b=current.splitlines(),
                autojunk=False,
            )
            insertions = 0
            deletions = 0
            for (
                operation,
                first_start,
                first_end,
                second_start,
                second_end,
            ) in matcher.get_opcodes():
                if operation in {"replace", "delete"}:
                    deletions += first_end - first_start
                if operation in {"replace", "insert"}:
                    insertions += second_end - second_start
            modified_files.append({"path": path, "insertions": insertions, "deletions": deletions})

        file_count = len(modified_files)
        insertions = sum(int(item["insertions"]) for item in modified_files)
        deletions = sum(int(item["deletions"]) for item in modified_files)
        summary = (
            f"{file_count} file(s) changed, {insertions} insertion(s)(+), "
            f"{deletions} deletion(s)(-)"
        )
        return summary, modified_files

    @staticmethod
    def _metrics(repair_attempts: int, tokens: int, started: float) -> Metrics:
        return Metrics(
            iterations=repair_attempts,
            tokens=tokens,
            seconds=round(time.monotonic() - started, 3),
        )

    @staticmethod
    def _result(
        run_id: str,
        task_id: str,
        status: str,
        summary: str,
        branch: str | None = None,
        commit: str | None = None,
        assumptions: list[str] | None = None,
        artifacts: list[Artifact] | None = None,
        errors: list[str] | None = None,
        metrics: Metrics | None = None,
    ) -> ResultEnvelope:
        result = ResultEnvelope(
            contract_version="0.1",
            run_id=run_id,
            task_id=task_id,
            agent="builder",
            status=status,
            outputs=ResultOutputs(
                branch=branch,
                commit=commit,
                summary=summary,
                assumptions=assumptions or [],
            ),
            artifacts=artifacts or [],
            metrics=metrics or Metrics(iterations=0, tokens=0, seconds=0),
            errors=errors or [],
        )
        return result
