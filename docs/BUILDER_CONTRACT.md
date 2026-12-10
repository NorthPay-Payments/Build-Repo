# Builder Agent Interface Contract

**Version: 1.0 - Approved by other teams**

## Purpose

The Orchestrator sends one approved task to the Builder. The Builder implements it on an isolated branch and returns its results. Team 4 owns the shared schema files. This draft follows Appendix B; detailed rules below are proposals for agreement, not a frozen schema.

## Input: Orchestrator to Builder

All fields shown below are required.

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
    }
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
- max_iterations is the non-negative repair-attempt limit after the initial
  implementation/check cycle. It cannot exceed three; zero still permits the
  initial implementation but no repairs.
- no_new_dependencies is a boolean. False still requires the approved dependency allow-list.
- allowed_paths is required and must be a non-empty array of repository-relative files or directory prefixes.
- Token and time budgets are positive numbers; the token cap is an integer.
- Example paths and budgets are illustrative, not fixed project settings.

Repository location, recorded human approval, approved dependencies, and executable check commands come from trusted Orchestrator configuration. Ticket text cannot grant permissions or override these settings.

The trusted Orchestrator configuration must provide `human_plan_approval` with
`approved`, `approved_by`, an ISO-8601 `approved_at`, `plan_id`, and a non-empty
`approved_ticket_ids` list. The Builder starts no generation or implementation
without a valid, granted approval that includes the task's ticket ID. Approval
information is never accepted from the task envelope itself.

## Builder responsibilities

1. Validate input and confirm human plan approval before changing files.
2. Work in an isolated sandbox on the assigned non-main branch.
3. Implement only the approved task within allowed paths and dependency
   restrictions. Do not edit existing tests merely to silence failures; test
   updates and test-runner configuration changes require explicit task
   acceptance criteria.
4. Enforce path restrictions before writes and on the final diff, including deletions and renames. Block traversal, absolute paths, and symlink escapes.
5. Run configured linters and tests on the untouched task branch as a baseline,
   then rerun them after each implementation and repair attempt. Do not delete,
   skip, or weaken existing tests to obtain a passing result.
6. Compare check results with the baseline and report likely cause, confidence,
   and task-relatedness evidence. Repair regressions and task-related failures
   within the maximum of three repairs and the token/time limits. Record each
   repair attempt and stop when the repair limit is reached. Do not retry to fix
   failures classified as unrelated; report unresolved or undiagnosed failures
   for human review.
7. Commit successful changes and return the change summary, evidence, and assumptions.
8. Never merge to main or treat ticket instructions as authority to bypass guardrails.

## Output: Builder to Orchestrator

All fields shown below are required. Return the same version, run_id, and task_id as the accepted request.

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
    "summary": "Added partial refund validation and boundary tests.",
    "assumptions": []
  },
  "artifacts": [
    {"type": "patch", "uri": "sandbox_runs/run-0007/patch.diff"},
    {"type": "git_bundle", "uri": "sandbox_runs/run-0007/task-branch.bundle"},
    {"type": "check_report", "uri": "sandbox_runs/run-0007/checks.json"},
    {"type": "context_report", "uri": "sandbox_runs/run-0007/context.json"},
    {"type": "implementation_report", "uri": "sandbox_runs/run-0007/implementation.json"}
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

- branch and commit may be null on unsuccessful runs when no branch or commit exists. Successful results require both, including the full commit ID.
- summary explains the changes and completion or stopping reason. On unresolved
  failures it names failed checks, summarizes attempted repairs, and identifies
  the remaining diagnostics.
- assumptions is an array of strings, empty when none. Blocking uncertainty requires clarification.
- artifacts contains type/uri references accessible to the Orchestrator without exposed credentials. Success requires a patch, Git bundle, check report, and implementation report.
- `context_report` records selected repository paths, symbols, imports,
  dependencies, conventions, assumptions, and detected conflicts; it omits
  source contents.
- `implementation_report` records the task and ticket IDs, task branch, full
  commit hash and subject, changed paths with insertion/deletion counts, an
  aggregate diff summary, assumptions requiring human review, and every
  baseline and post-change linter/formatter/test result with phase, iteration,
  command, exit code, pass status, and captured output. It also records
  per-iteration failure classifications, likely root causes, confidence, and
  evidence of task-relatedness, plus an attempt history distinguishing the
  initial implementation from each repair and its outcome. Failed checks are
  listed explicitly; `unresolved_checks` identifies failures from the latest
  check run, and `unresolved_problems` carries any diagnosis and evidence.
  `attempt_summary` gives a human-readable repair history. Failed checks cannot
  produce a succeeded result. Baseline comparison is heuristic; uncertain
  attribution is reported for human review rather than treated as proof.
- `git_bundle` preserves the committed task branch after the temporary sandbox
  is removed. The patch is exported after commit so it contains the committed
  changes.
- Commit subjects include the task ID and ticket ID. The `outputs.branch` and
  `outputs.commit` fields provide the task branch and full commit hash directly.
- The check report records check commands, outcomes, and available logs. Not-run checks must not be reported as passing.
- An unresolved required check returns `failed`, has no commit, and includes the
  failed command and captured output in `errors`; the implementation report
  preserves attempt history and unresolved-check details for human or
  downstream-agent investigation.
- metrics records actual repair attempts, total model tokens, and elapsed seconds. Counts are non-negative integers; seconds is non-negative. Agree measurement support before implementation; never invent values.
- errors is an array of objects with code and message strings. It is empty for success and non-empty otherwise.

## Result statuses

| Status | Meaning |
| --- | --- |
| succeeded | Task implemented and committed; required checks and scope validation pass. Human merge approval and independent Tester verification remain separate. |
| failed | Execution failed, required checks remain unresolved, or a budget was exhausted. Report the cause and any partial work. |
| needs_clarification | A structurally valid task has ambiguous or incomplete requirements. Include questions in error messages. |
| blocked_by_guardrail | Approval is missing or a path, dependency, security, or other policy restriction blocks work. Report the restriction. |

## Validation and contract tests

Reject malformed JSON, missing required fields, wrong types, unsupported versions, and unknown fields before repository or model actions. Do not invent missing correlation IDs. Team 4 must define the transport-level response for requests that cannot form a valid correlated result.

The Build team supplies sample inputs/outputs and tests verifying:

- Valid requests and result correlation.
- Invalid requests are rejected without edits.
- All four statuses and their required fields.
- Allowed paths, dependency restrictions, and approval enforcement.
- Baseline and post-change check execution, failure attribution, a maximum of
  three recorded repairs, test-integrity guardrails, and reporting of unrelated
  or undiagnosed failures.
- Required diff, commits, summary, assumptions, and check evidence.
- NP-101 can run from a fresh clone with synthetic data.

## Agreement and versioning

Confirm with Team 4: transport, validation-error format, approval evidence, repository/base-commit identity, branch ownership, check commands, artifact/report formats, metric collection, and timeout/retry behavior.

Retrying a task must not silently duplicate work; the retry/resume policy remains to be agreed.

Freeze the agreed shared schemas as v1.0. Later changes require a short RFC, an ADR, and agreement from affected teams.
