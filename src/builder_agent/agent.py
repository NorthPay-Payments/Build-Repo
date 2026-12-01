"""Task-to-branch execution loop for the Builder Agent."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from builder_agent.contracts import (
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
    check_dependency_changes,
    check_secrets,
    check_target_branch,
)
from builder_agent.llm_client import GenerationResponse, LLMClient
from builder_agent.sandbox import CommandResult, LocalSandbox


class BuilderAgent:
    """Build a feature-branch patch and return a Contract v0.1 result."""

    def __init__(
        self,
        llm_client: LLMClient,
        repo_path: str | Path,
        lint_command: Sequence[str] = ("ruff", "check", "."),
        test_command: Sequence[str] = ("pytest", "-q"),
    ) -> None:
        self.llm_client = llm_client
        self.repo_path = Path(repo_path).resolve()
        self.lint_command = tuple(lint_command)
        self.test_command = tuple(test_command)

    def run(self, task_envelope: TaskEnvelope | Mapping) -> ResultEnvelope:
        started = time.monotonic()
        try:
            task = (
                task_envelope
                if isinstance(task_envelope, TaskEnvelope)
                else validate_task_envelope(dict(task_envelope))
            )
        except (ValueError, TypeError) as error:
            raw = task_envelope if isinstance(task_envelope, Mapping) else {}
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
        iterations = 0
        tokens = 0
        artifacts: list[Artifact] = []
        branch = task.inputs.repo_ref.branch
        commit: str | None = None
        try:
            if task.agent != "builder" or task.type != "implement_task":
                raise ValueError(
                    "Builder Agent requires agent='builder' and type='implement_task'."
                )
            check_target_branch(branch)
            check_budget(
                tokens=0,
                seconds=time.monotonic() - started,
                iterations=0,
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
                    metrics=self._metrics(iterations, tokens, started),
                )

            with LocalSandbox(
                repo_path=self.repo_path,
                branch=branch,
                base=task.inputs.repo_ref.base,
                run_id=task.run_id,
                lint_command=self.lint_command,
                test_command=self.test_command,
            ) as sandbox:
                previous_output = ""
                checks: list[CommandResult] = []
                for iteration in range(1, task.constraints.max_iterations + 1):
                    check_budget(
                        tokens=tokens,
                        seconds=time.monotonic() - started,
                        iterations=iterations,
                        max_tokens=task.budget.max_tokens,
                        max_seconds=task.budget.max_seconds,
                        max_iterations=task.constraints.max_iterations,
                    )
                    response: GenerationResponse = self.llm_client.generate(
                        task, iteration, previous_output
                    )
                    if response.tokens < 0:
                        raise RuntimeError("LLM client returned a negative token count.")
                    tokens += response.tokens
                    iterations = iteration
                    check_budget(
                        tokens=tokens,
                        seconds=time.monotonic() - started,
                        iterations=iterations,
                        max_tokens=task.budget.max_tokens,
                        max_seconds=task.budget.max_seconds,
                        max_iterations=task.constraints.max_iterations,
                    )
                    sandbox.apply_patch(response.patch)
                    checks = sandbox.run_checks()
                    check_budget(
                        tokens=tokens,
                        seconds=time.monotonic() - started,
                        iterations=iterations,
                        max_tokens=task.budget.max_tokens,
                        max_seconds=task.budget.max_seconds,
                        max_iterations=task.constraints.max_iterations,
                    )
                    previous_output = self._format_check_output(checks)
                    if all(result.passed for result in checks):
                        paths = sandbox.modified_paths()
                        check_allowed_paths(paths, task.constraints.allowed_paths or [])
                        changes = sandbox.file_changes(paths)
                        check_dependency_changes(changes, task.constraints.no_new_dependencies)
                        check_secrets({path: current for path, (_old, current) in changes.items()})
                        artifact_path = self.repo_path / "sandbox_runs" / task.run_id / "patch.diff"
                        sandbox.export_patch(artifact_path)
                        commit = sandbox.commit(f"Implement {task.inputs.ticket_id}")
                        artifacts.append(
                            Artifact(
                                type="patch",
                                uri=str(artifact_path.relative_to(self.repo_path)),
                            )
                        )
                        return self._result(
                            **base_result,
                            status="succeeded",
                            branch=branch,
                            commit=commit,
                            summary=f"Implemented {task.inputs.ticket_id}; lint and tests passed.",
                            artifacts=artifacts,
                            metrics=self._metrics(iterations, tokens, started),
                        )

                failure_details = self._format_check_output(checks)
                return self._result(
                    **base_result,
                    status="failed",
                    branch=branch,
                    summary="Checks remained failing after the iteration limit.",
                    errors=[failure_details] if failure_details else [],
                    metrics=self._metrics(iterations, tokens, started),
                )
        except GuardrailViolation as error:
            return self._result(
                **base_result,
                status="blocked_by_guardrail",
                branch=branch,
                summary="Execution was blocked by a deterministic guardrail.",
                errors=[str(error)],
                metrics=self._metrics(iterations, tokens, started),
            )
        except (OSError, RuntimeError, ValueError) as error:
            return self._result(
                **base_result,
                status="failed",
                branch=branch,
                summary="Builder execution failed.",
                errors=[str(error)],
                metrics=self._metrics(iterations, tokens, started),
            )

    @staticmethod
    def _safe_id(value: object, pattern: str, fallback: str) -> str:
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else fallback

    @staticmethod
    def _format_check_output(checks: list[CommandResult]) -> str:
        return "\n".join(
            f"$ {' '.join(check.command)} (exit {check.exit_code})\n{check.output}".rstrip()
            for check in checks
        )

    @staticmethod
    def _metrics(iterations: int, tokens: int, started: float) -> Metrics:
        return Metrics(
            iterations=iterations,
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
