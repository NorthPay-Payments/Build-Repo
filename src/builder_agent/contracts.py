"""Contract v0.1 validation and conversion to internal dataclasses."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, ValidationError

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"


@dataclass(frozen=True)
class TaskSpec:
    id: str
    title: str
    acceptance: list[str]


@dataclass(frozen=True)
class RepoRef:
    branch: str
    base: str


@dataclass(frozen=True)
class RepairDefect:
    id: str
    severity: str
    description: str
    file: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class RepairContext:
    attempt: int
    defects: list[RepairDefect]


@dataclass(frozen=True)
class TaskInputs:
    ticket_id: str
    task_spec: TaskSpec
    repo_ref: RepoRef
    repair_context: RepairContext | None = None


@dataclass(frozen=True)
class Constraints:
    max_iterations: int = 3
    no_new_dependencies: bool = True
    allowed_paths: list[str] | None = None


@dataclass(frozen=True)
class Budget:
    max_tokens: int
    max_seconds: int


@dataclass(frozen=True)
class TaskEnvelope:
    contract_version: str
    run_id: str
    task_id: str
    agent: str
    type: str
    inputs: TaskInputs
    constraints: Constraints
    budget: Budget


@dataclass(frozen=True)
class ResultOutputs:
    branch: str | None
    commit: str | None
    summary: str
    assumptions: list[str]


@dataclass(frozen=True)
class Artifact:
    type: str
    uri: str


@dataclass(frozen=True)
class Metrics:
    iterations: int
    tokens: int
    seconds: float


@dataclass(frozen=True)
class ResultEnvelope:
    contract_version: str
    run_id: str
    task_id: str
    agent: str
    status: str
    outputs: ResultOutputs
    artifacts: list[Artifact]
    metrics: Metrics
    errors: list[str]


class _TaskSpecModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    acceptance: list[str]


class _RepoRefModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch: str
    base: str


class _DefectModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    severity: str
    description: str
    file: str | None = None
    line: int | None = Field(default=None, ge=1)


class _RepairContextModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt: int = Field(ge=2, le=3)
    defects: list[_DefectModel]


class _InputsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: str
    task_spec: _TaskSpecModel
    repo_ref: _RepoRefModel
    repair_context: _RepairContextModel | None = None


class _ConstraintsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_iterations: int = Field(default=3, ge=1)
    no_new_dependencies: bool = True
    allowed_paths: list[str] = Field(default_factory=list)


class _BudgetModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_tokens: int = Field(ge=1)
    max_seconds: int = Field(ge=1)


class _TaskEnvelopeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: Literal["0.1"]
    run_id: str = Field(pattern=r"^run-[0-9]+$")
    task_id: str = Field(pattern=r"^t-[0-9]+$")
    agent: Literal["planner", "builder", "tester"]
    type: Literal["create_plan", "implement_task", "verify_change"]
    inputs: _InputsModel
    constraints: _ConstraintsModel = Field(default_factory=_ConstraintsModel)
    budget: _BudgetModel


class _OutputsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch: str | None
    commit: str | None
    summary: str
    assumptions: list[str]


class _ArtifactModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    uri: str


class _MetricsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    iterations: int = Field(ge=0)
    tokens: int = Field(ge=0)
    seconds: float = Field(ge=0)


class _ResultEnvelopeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: Literal["0.1"]
    run_id: str = Field(pattern=r"^run-[0-9]+$")
    task_id: str = Field(pattern=r"^t-[0-9]+$")
    agent: Literal["planner", "builder", "tester"]
    status: Literal["succeeded", "failed", "needs_clarification", "blocked_by_guardrail"]
    outputs: _OutputsModel
    artifacts: list[_ArtifactModel]
    metrics: _MetricsModel
    errors: list[str]


def _schema_validator(name: str) -> Draft202012Validator:
    schema = json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _validate_schema(payload: dict, schema_name: str) -> None:
    errors = sorted(
        _schema_validator(schema_name).iter_errors(payload),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        details = "; ".join(
            f"{'.'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}"
            for error in errors
        )
        raise ValueError(f"Invalid {schema_name}: {details}")


def validate_task_envelope(payload: dict) -> TaskEnvelope:
    """Validate external JSON and convert it into the internal task dataclass."""
    try:
        _validate_schema(payload, "task-envelope-v0.1.json")
        model = _TaskEnvelopeModel.model_validate(payload)
    except (ValidationError, TypeError) as error:
        raise ValueError(f"Invalid task envelope: {error}") from error

    repair = model.inputs.repair_context
    return TaskEnvelope(
        contract_version=model.contract_version,
        run_id=model.run_id,
        task_id=model.task_id,
        agent=model.agent,
        type=model.type,
        inputs=TaskInputs(
            ticket_id=model.inputs.ticket_id,
            task_spec=TaskSpec(
                id=model.inputs.task_spec.id,
                title=model.inputs.task_spec.title,
                acceptance=model.inputs.task_spec.acceptance,
            ),
            repo_ref=RepoRef(
                branch=model.inputs.repo_ref.branch,
                base=model.inputs.repo_ref.base,
            ),
            repair_context=(
                RepairContext(
                    attempt=repair.attempt,
                    defects=[RepairDefect(**defect.model_dump()) for defect in repair.defects],
                )
                if repair
                else None
            ),
        ),
        constraints=Constraints(
            max_iterations=model.constraints.max_iterations,
            no_new_dependencies=model.constraints.no_new_dependencies,
            allowed_paths=model.constraints.allowed_paths,
        ),
        budget=Budget(
            max_tokens=model.budget.max_tokens,
            max_seconds=model.budget.max_seconds,
        ),
    )


def load_task_envelope(path: str | Path) -> TaskEnvelope:
    """Deserialize and validate a task JSON file at the adapter boundary."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not load task envelope: {error}") from error
    if not isinstance(payload, dict):
        raise ValueError("A task envelope must be a JSON object.")
    return validate_task_envelope(payload)


def validate_result_envelope(payload: dict) -> ResultEnvelope:
    """Validate external result JSON and convert it into the internal dataclass."""
    try:
        _validate_schema(payload, "result-envelope-v0.1.json")
        model = _ResultEnvelopeModel.model_validate(payload)
    except (ValidationError, TypeError) as error:
        raise ValueError(f"Invalid result envelope: {error}") from error
    return ResultEnvelope(
        contract_version=model.contract_version,
        run_id=model.run_id,
        task_id=model.task_id,
        agent=model.agent,
        status=model.status,
        outputs=ResultOutputs(**model.outputs.model_dump()),
        artifacts=[Artifact(**artifact.model_dump()) for artifact in model.artifacts],
        metrics=Metrics(**model.metrics.model_dump()),
        errors=model.errors,
    )


def result_to_dict(result: ResultEnvelope) -> dict:
    """Serialize an internal result dataclass to Contract v0.1 JSON."""
    return asdict(result)


def serialize_result(result: ResultEnvelope) -> str:
    """Serialize a validated result envelope for the CLI."""
    payload = result_to_dict(result)
    _validate_schema(payload, "result-envelope-v0.1.json")
    return json.dumps(payload, indent=2)
