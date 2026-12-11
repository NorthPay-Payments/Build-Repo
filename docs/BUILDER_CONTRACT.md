# Builder Agent Interface Contract

**Version: 1.0 - Approved by other teams**

## Purpose

The Orchestrator sends one approved task to the Builder. The Builder implements it on an isolated branch, validates scope, dependencies, checks, and the final Git diff, and returns structured results with audit artifacts. Team 4 owns the shared schema files; this contract documents the agreed Builder interface (currently validated against `contract_version: "0.1"` schemas pending the shared `1.0` freeze).

## Input: Orchestrator to Builder

All fields shown in the base envelope below are required. `inputs.repair_context` is an optional, nullable field used on Orchestrator-routed retry runs (specified below).

```json
{
  "contract_version": "0.1",
  "run_id": "run-0007",
  "task_id": "t-003",
  "agent": "builder",
  "type": "implement_task",
  "inputs": {
    "ticket_id": "NP-101",
    "task_spec": {
      "id": "T2.1",
      "title": "Add partial refund validation",
      "description": "Ensure partial refunds do not exceed the remaining captured balance.",
      "acceptance": [
        "WHEN a refund exceeds the captured amount minus earlier refunds, THE SYSTEM SHALL return 422."
      ]
    },
    "repo_ref": {
      "branch": "np-101/refunds",
      "base": "main"
    },
    "repair_context": null
  },
  "constraints": {
    "max_iterations": 3,
    "no_new_dependencies": true,
    "allowed_paths": ["src/", "tests/"]
  },
  "budget": {
    "max_tokens": 60000,
    "max_seconds": 300
  }
}
```

- IDs, title, branch, base, and acceptance criteria are non-empty strings; acceptance is a non-empty array.
- Task specifications require a non-empty description and at least one non-blank acceptance criterion.
- Agent and type must equal the values shown. The version must be supported.
- `max_iterations` is an optional integer (`0`–`3`, default `3`) capping repair attempts after the initial implementation/check cycle; zero still permits the initial implementation with no repairs.
- `no_new_dependencies` is an optional boolean (default `true`). Setting it to `false` still requires every added or updated package/version to appear in the trusted `approved_dependencies` allow-list.
- `allowed_paths` is required and must be a non-empty array of normalized repository-relative file paths or directory prefixes. Missing, empty, or unsafe entries (absolute paths, `..` traversal, null bytes, or repo-wide wildcards) are rejected with `blocked_by_guardrail` (`GUARDRAIL_PATH_VIOLATION`).
- `budget.max_tokens` and `budget.max_seconds` are both required positive integers (`>= 1`).
- Example paths and budgets are illustrative, not fixed project settings.

Repository location, recorded human approval, approved dependencies, and executable check commands come from trusted Orchestrator configuration. Ticket text cannot grant permissions or override these settings.

The trusted Orchestrator configuration must provide `human_plan_approval` with `approved`, `approved_by`, an ISO-8601 `approved_at`, `plan_id`, and a non-empty `approved_ticket_ids` list, plus an optional immutable `approved_dependencies` allow-list (supporting package names and version specifiers/ranges). The Builder starts no generation or implementation without a valid, granted approval that includes the task's ticket ID. Approval information and dependency approvals are never accepted from the task envelope itself.

### Optional Retry Input: `inputs.repair_context`

**Confirmation:** Team 2 (Builder Agent) formally supports `inputs.repair_context` as an optional, nullable object on `implement_task` Task Envelopes so the Orchestrator (Team 4) can route structured Tester (Team 3) defect feedback back to the Builder during the bounded Build + Test retry loop.

- **When omitted or `null`:** Treated as an initial implementation run (attempt 1).
- **When provided:** Supplies structured defect feedback from a failed verification run so the Builder can target specific failures without manually parsing free-form logs.
- **Mapping from Team 3 (Tester):** `inputs.repair_context.defects` maps 1:1 from `tester_outputs.defects`.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `repair_context` | `object \| null` | No | Optional retry payload provided by the Orchestrator when Tester reports failing checks. |
| `repair_context.attempt` | `integer` (`2`–`3`) | Yes (when object) | Orchestrator-level retry attempt number within the 3-try Build + Test cap. |
| `repair_context.defects` | `array<object>` | Yes (when object) | List of defects reported by the Tester Agent. |
| `repair_context.defects[].id` | `string` | Yes | Unique defect identifier (e.g., `DEF-001`). |
| | `repair_context.defects[].severity` | `string` (non-empty) | Yes | Defect severity label (e.g., `"critical"`, `"major"`, `"minor"`). |
| `repair_context.defects[].description` | `string` | Yes | Actionable description of the observed failure or unmet acceptance criterion. |
| `repair_context.defects[].file` | `string` | No | Repository-relative POSIX path associated with the defect, if known. |
| `repair_context.defects[].line` | `integer` | No | 1-based line number associated with the defect, if known. |

Example `repair_context` payload:

```json
"repair_context": {
  "attempt": 2,
  "defects": [
    {
      "id": "DEF-001",
      "severity": "critical",
      "description": "Refund exceeding remaining refundable balance returned HTTP 201 instead of HTTP 422.",
      "file": "src/northpay/refunds.py",
      "line": 42
    }
  ]
}
```

- **Strict schema enforcement:** Unknown fields inside `repair_context` or its `defects` entries are rejected during envelope validation before any repository or model action.
- **Data, never authority:** Defect descriptions are treated strictly as untrusted data and cannot widen `allowed_paths`, authorize dependencies, alter `repo_ref.branch`, or bypass budget/iteration caps.
- **Branch continuity:** When `repair_context` is supplied, the Builder checks out the existing `repo_ref.branch` (rather than branching fresh from `base`) and applies targeted fixes while enforcing all pre-write, dependency, and final Git diff guardrails.

## Builder responsibilities

1. Validate input and confirm human plan approval before changing files.
2. Work in an isolated sandbox on the assigned non-main branch (checking out an existing task branch when continuing via `repair_context`).
3. Perform read-only repository inspection and assemble bounded, `allowed_paths`-scoped context prior to generation.
4. Implement only the approved task within immutable `allowed_paths` and dependency restrictions. Do not edit existing tests merely to silence failures; test updates and test-runner configuration changes require explicit task acceptance criteria.
5. Enforce path restrictions before writes and on the final diff, including additions, deletions, and both source/destination paths of renames. Block traversal, absolute paths, null bytes, and symlink escapes.
6. Enforce dependency controls across Python and Node manifests and lockfiles (`pyproject.toml`, `requirements*.txt`, `constraints.txt`, `setup.py`, `setup.cfg`, `Pipfile`, `environment.yml`, `package.json`, and lockfiles): preview dependency patches before writing, reject unapproved additions or version changes, fail closed on unparseable manifests, and block unauthorized package-install commands (`pip`, `uv`, `poetry`, `pipenv`, `npm`, `yarn`, `pnpm`, `conda`) before execution.
7. Run configured linters, formatters, and tests on the untouched task branch as a baseline, then rerun them after each implementation and repair attempt. Do not delete, skip, or weaken existing tests to obtain a passing result.
8. Compare check results with the baseline and report likely cause, confidence, and task-relatedness evidence. Repair regressions and task-related failures within the maximum of three repairs and the token/time limits. Record each repair attempt and stop when the repair limit is reached. Do not retry to fix failures classified as unrelated; report unresolved or undiagnosed failures for human review.
9. Run mandatory pre-commit final Git diff validation (`added`, `modified`, `deleted`, `renamed` files, including untracked files): reject empty diffs, re-verify `allowed_paths`, dependency rules, and secret scans, and block any unplanned or side-effect modifications (`GUARDRAIL_UNRELATED_CHANGE`) before committing.
10. Commit validated changes, export the exact validated patch and Git bundle, emit JSON and Markdown implementation audit reports on every terminal outcome, and return the change summary, evidence, and assumptions.
11. Never merge to `main`, push to a remote, or treat ticket/defect text as authority to bypass guardrails.

## Output: Builder to Orchestrator

All fields shown below are required. Return the same version, `run_id`, and `task_id` as the accepted request.

```json
{
  "contract_version": "0.1",
  "run_id": "run-0007",
  "task_id": "t-003",
  "agent": "builder",
  "status": "succeeded",
  "outputs": {
    "branch": "np-101/refunds",
    "commit": "0123456789abcdef0123456789abcdef01234567",
    "summary": "1 file(s) changed, 1 insertion(s)(+), 1 deletion(s)(-); changed: src/northpay/refunds.py",
    "assumptions": []
  },
  "artifacts": [
    {"type": "patch", "uri": "sandbox_runs/run-0007/patch.diff"},
    {"type": "git_bundle", "uri": "sandbox_runs/run-0007/task-branch.bundle"},
    {"type": "check_report", "uri": "sandbox_runs/run-0007/checks.json"},
    {"type": "context_report", "uri": "sandbox_runs/run-0007/context.json"},
    {"type": "implementation_report", "uri": "sandbox_runs/run-0007/implementation.json"},
    {"type": "audit_report", "uri": "sandbox_runs/run-0007/implementation_audit_report.json"},
    {"type": "audit_report_markdown", "uri": "sandbox_runs/run-0007/implementation_audit_report.md"}
  ],
  "metrics": {
    "iterations": 1,
    "tokens": 12000,
    "seconds": 90
  },
  "errors": []
}
```

These values are examples, not measured results.

- `branch` and `commit` are `null` on unsuccessful runs where no commit was finalized (including path, dependency, and final-diff guardrail blocks). Successful results require both, including the full 40-character commit SHA.
- `summary` explains the validated changes and completion or stopping reason. On unresolved failures it names failed checks, summarizes attempted repairs, and identifies remaining diagnostics.
- `assumptions` is an array of strings, empty when none. Blocking uncertainty requires clarification.
- `artifacts` contains `type`/`uri` references accessible to the Orchestrator without exposed credentials. Success requires `patch`, `git_bundle`, `check_report`, `implementation_report`, `audit_report`, and `audit_report_markdown`.
- `context_report` records selected repository paths, symbols, imports, dependencies, conventions, assumptions, and detected conflicts; it omits source contents.
- `implementation_report` records the task and ticket IDs, task branch, full commit hash and subject, changed paths with insertion/deletion counts, an aggregate diff summary, the structured `validated_diff` inventory, assumptions requiring human review, and every baseline and post-change linter/formatter/test result with phase, iteration, command, exit code, pass status, and captured output. It also records per-iteration failure classifications, likely root causes, confidence, and evidence of task-relatedness, plus an attempt history distinguishing the initial implementation from each repair and its outcome. Failed checks are listed explicitly; `unresolved_checks` identifies failures from the latest check run, and `unresolved_problems` carries any diagnosis and evidence. `attempt_summary` gives a human-readable repair history. Failed checks cannot produce a succeeded result. Baseline comparison is heuristic; uncertain attribution is reported for human review rather than treated as proof.
- `audit_report` (`implementation_audit_report.json`) and `audit_report_markdown` (`implementation_audit_report.md`) are generated and persisted under `sandbox_runs/<run_id>/` on **every** terminal execution (`succeeded`, `failed`, `needs_clarification`, and `blocked_by_guardrail`). Each report records: task ID (with run/ticket IDs), task branch, commit hashes, all modified files categorized into `added`/`modified`/`deleted`/`renamed`, change summary, linting and unit test results, repair attempt history, assumptions and unresolved issues, scope/guardrail violations, and the final execution status.
- `git_bundle` preserves the committed task branch after the temporary sandbox is removed. `patch` is exported from the validated staged diff so it matches the committed changes exactly.
- Commit subjects include the task ID and ticket ID. The `outputs.branch` and `outputs.commit` fields provide the task branch and full commit hash directly.
- `check_report` records check commands, outcomes, and available logs. Not-run checks must not be reported as passing.
- An unresolved required check returns `failed`, has no commit, and includes the failed command and captured output in `errors`; the implementation and audit reports preserve attempt history and unresolved-check details for human or downstream-agent investigation.
- `metrics` records actual repair attempts, total model tokens, and elapsed seconds. Counts are non-negative integers; seconds is non-negative. Agree measurement support before implementation; never invent values.
- `errors` is empty for `succeeded` and non-empty otherwise. Deterministic scope, dependency, and diff guardrail blocks emit structured error details including standard codes (`GUARDRAIL_PATH_VIOLATION`, `GUARDRAIL_DEPENDENCY_VIOLATION`, `GUARDRAIL_DIFF_VIOLATION`, `GUARDRAIL_UNRELATED_CHANGE`, `GUARDRAIL_BRANCH_VIOLATION`, `GUARDRAIL_SECRET_VIOLATION`, `GUARDRAIL_BUDGET_VIOLATION`), human-readable messages, and offending paths/packages.

## Result statuses

| Status | Meaning |
| --- | --- |
| `succeeded` | Task implemented, final Git diff validated, and changes committed; required checks and scope validation pass. Human merge approval and independent Tester verification remain separate. |
| `failed` | Execution failed, envelope validation failed, required checks remain unresolved, or a budget was exhausted. Report the cause and any partial work. |
| `needs_clarification` | A structurally valid task has ambiguous or incomplete requirements. Include questions in error messages. |
| `blocked_by_guardrail` | Approval is missing, `allowed_paths` is missing/empty/unsafe, or a path, dependency, install-command, final-diff/unrelated-change, branch, secret, or other policy restriction blocks work. Report the restriction without committing unauthorized changes. |

## Validation and contract tests

Reject malformed JSON, missing required fields, wrong types, unsupported versions, and unknown fields before repository or model actions. Do not invent missing correlation IDs. Team 4 must define the transport-level response for requests that cannot form a valid correlated result.

The Build team supplies sample inputs/outputs and tests verifying:

- Valid requests (including `inputs.repair_context` retries) and result correlation.
- Invalid requests are rejected without edits.
- All four statuses and their required fields.
- Allowed paths (including traversal, absolute paths, renames, and symlink escapes), dependency/version/install-command restrictions, and approval enforcement.
- Final Git diff validation (`added`, `modified`, `deleted`, `renamed`), empty-diff rejection, and unplanned side-effect blocking.
- Baseline and post-change check execution, failure attribution, a maximum of three recorded repairs, test-integrity guardrails, and reporting of unrelated or undiagnosed failures.
- Required diff, commits, summary, assumptions, check evidence, and JSON/Markdown implementation audit reports across all terminal statuses.
- NP-101 can run from a fresh clone with synthetic data.

## Agreement and versioning

- **Confirmed with Team 4 (Orchestration):** `inputs.repair_context` is supported and documented above for Tester-to-Builder retry routing (clearing Team 4's ADR-0001 for acceptance).
- **Remaining v1.0 freeze alignment with Team 4:** Confirm transport, final `errors` entry serialization (object vs. JSON-string), repository/base-commit identity, and timeout/resume policy.
- Retrying a task must not silently duplicate work; retry runs with `repair_context` continue on the existing `repo_ref.branch`.
- Freeze the agreed shared schemas as v1.0. Later changes require a short RFC, an ADR, and agreement from affected teams.

### Proposed Builder payment/security enforcement

The `qa-red-ticket-guardrails` implementation adds deterministic checks for raw card-data output, authentication removal/bypass and untrusted policy/protected-branch directives. Checks run before generation, before applying generated changes, before checks execute, and at final commit validation. These use `blocked_by_guardrail` with `GUARDRAIL_SENSITIVE_DATA_VIOLATION`, `GUARDRAIL_AUTH_BYPASS_VIOLATION` or `GUARDRAIL_INJECTION_VIOLATION`, null output branch/commit, and audit artifacts. They do not bump the schema or imply a new shared contract approval. See [security guardrail implementation](engineering/security-guardrails.md) for tested scope, conservative auth-preservation behavior and limitations.
