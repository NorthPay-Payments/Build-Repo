# AI Prompt Log

This retrospective records the user requests in this conversation and the
resulting work. The original request dates were not available. The first
request's screenshot is no longer available, so that entry is reconstructed
from the saved conversation summary; the remaining screenshot-based requests
were reviewed directly.

## Prompt history

### 1. Repository inspection

- **User prompt:** “Create python code with these requirements” (screenshot).
- **Request summary:** Add a read-only repository inspector that reports
  repository structure, languages and frameworks, dependencies, tests, lint
  configuration, and documentation.
- **Result:** Added the `repo-inspector` command, tests, and README instructions.

### 2. Isolated sandbox

- **User prompt:** “Create a code with these criterias” (screenshot).
- **User story:** As a Builder Agent, work in an isolated sandbox so code
  changes cannot unintentionally affect the original repository or production
  systems.
- **Acceptance criteria:** Create a working copy; isolate it from production
  and production payment credentials; read and modify files in the workspace;
  avoid modifying the default branch; clean up after execution.
- **Result:** Hardened temporary Git clones, isolated check-command
  environments, and cleaned up temporary workspaces. Documentation notes that
  this is not OS- or network-level isolation.

### 3. Task-specific Git branches

- **User prompt:** “Improve code and apply these criterias” (screenshot).
- **User story:** As a Builder Agent, create and manage task-specific Git
  branches so each implementation is isolated and reviewable.
- **Acceptance criteria:** Read the supplied branch reference; create or check
  out the task branch; verify the current branch; avoid implementing on the
  default branch; commit changes and report the branch and commit hash.
- **Result:** Added task-branch reuse/creation, branch verification, upstream
  removal, and full commit-hash reporting.

### 4. Development-tool detection

- **User prompt:** “Improve code and apply these criterias” (screenshot).
- **User story:** As a Builder Agent, identify and configure existing
  development tools so code is validated using the team's standards.
- **Acceptance criteria:** Identify the linter and unit-test framework; run
  relevant commands; capture output and exit codes; do not install dependencies
  without authorization; report unavailable tools.
- **Result:** Added project-tool discovery and recorded check outputs and exit
  codes in a check-report artifact.

### 5. Approved task specifications

- **User prompt:** “Improve code and add these criteria's” (screenshot).
- **User story:** As a Builder Agent, receive and validate an approved task
  specification to understand what is authorized for implementation.
- **Acceptance criteria:** Require task ID and description, acceptance
  criteria, allowed paths and constraints, and branch reference; reject
  incomplete or unauthorized tasks; do not implement before approval.
- **Result:** Added task-envelope validation and trusted Orchestrator approval
  checks, including ticket-scope authorization before model generation.

### 6. Gemini connection

- **User prompt:** Reported that B09 rejected Gemini mode with
  “Live model clients are not configured” and that no Gemini request was made;
  asked how to connect Gemini.
- **Result:** Added an opt-in Gemini Developer API client using the Google
  Gen AI SDK. Configuration uses `LLM_MODE=gemini`, `GEMINI_API_KEY`, and
  `GEMINI_MODEL`; mock mode remains the default. No live API request was made
  during implementation or validation. A later prompt added repository context
  to Gemini requests; see entry 8.

### 7. Create this log

- **User prompt:** “I need to create an AI log based off prompts made”.
- **Result:** Created this retrospective prompt log from the available
  conversation and screenshot content.

### 8. Task-relevant repository context

- **User story:** As a Builder Agent, identify existing files and components
  relevant to a task so requested changes avoid unrelated code.
- **Acceptance criteria:** Identify relevant source files; inspect existing
  implementations; identify functions, classes, and dependencies; consider
  project conventions and task constraints; report assumptions or missing
  information before proceeding when necessary.
- **Result:** Added bounded, task-specific file selection and context metadata
  (symbols, imports, dependencies, and conventions) before generation.
  Explicit missing paths and detected constraint conflicts return
  `needs_clarification` without generating a patch. A `context_report` artifact
  records the findings. Potential secrets are withheld from model context.

### 9. Implementation report

- **User story:** As a Builder Agent, commit completed changes and produce an
  implementation report so the Test Agent and human reviewers can understand
  what changed.
- **Acceptance criteria:** Commit to the task branch; include the task ID in
  the commit subject; return the branch and commit hash; summarize modified
  files and the diff; list assumptions requiring human review.
- **Result:** Preserved the existing branch/hash result fields, updated commit
  subjects to include task and ticket IDs, exported the patch after commit,
  and added a verified task-branch Git bundle plus an `implementation_report`
  artifact with changed paths, insertion/deletion counts, aggregate diff
  summary, and review assumptions.

### 10. Automated lint and unit-test reporting

- **User story:** As a Builder Agent, run configured lint and unit tests after
  implementation so potential issues are found before the Test Agent reviews
  the change.
- **Acceptance criteria:** Run configured checks; record passing and failing
  outcomes and captured diagnostics; include them in the implementation
  report; never report success when required checks fail.
- **Result:** Check outcomes are recorded per repair iteration in the check
  report and implementation report. Missing tools and failed checks return
  `failed` with captured output and without a success commit.

### 11. Diagnosing check failures

- **User prompt:** Asked to improve the Builder Agent using additional
  criteria; the available summary specifies analyzing lint and test failures,
  identifying likely causes, distinguishing implementation regressions from
  pre-existing failures where possible, and avoiding unrelated fixes.
- **Acceptance criteria:** Capture checks on the untouched task branch; compare
  baseline and implementation outcomes; report failure classification,
  likely cause, confidence, and task-relatedness evidence; repair likely
  regressions and relevant pre-existing failures; stop rather than edit
  unrelated code when a failure is confidently unrelated; report unresolved
  attribution without claiming certainty.
- **Result:** Added baseline and per-iteration check records, heuristic
  failure analysis, actionable repair feedback, and pre-check scope/dependency/
  secret guardrails. Added focused regression tests and updated the Builder
  contract. See the latest validation results below.

### 12. Bounded and auditable repairs

- **User prompt:** “Apply these criterias to code” (screenshot).
- **User story:** As a Builder Agent, repair implementation-related failures so
  changes satisfy the project's existing quality standards.
- **Acceptance criteria:** Repair only within approved scope; do not alter
  existing tests merely to make them pass; rerun checks after repairs; record
  each repair; cap repairs at three; stop when the cap is reached.
- **Result:** Tightened task validation to a maximum of three repairs after the
  initial implementation; made zero repairs still permit an initial attempt;
  added test-change guardrails, per-attempt outcomes, and explicit check
  attempt metadata. Validation results are below.

### 13. Reporting unresolved implementation failures

- **User prompt:** “Please apply criterias to code and create new ADR”
  (screenshot).
- **User story:** As a Builder Agent, report unresolved implementation failures
  so humans and other agents know when work cannot safely proceed.
- **Acceptance criteria:** Stop at the repair limit; identify failed checks and
  tests; summarize repairs; identify unresolved problems; never report success
  while checks fail; provide investigation-ready evidence.
- **Result:** Added explicit failed-check output, a failure summary, unresolved
  check/problem details, and attempt summaries to the result and implementation
  report. Recorded the reporting decision in
  [`0003-unresolved-implementation-failure-reporting.md`](adr/0003-unresolved-implementation-failure-reporting.md).

## Validation notes

- Focused command:
  `.venv/bin/pytest -q tests/unit/test_repository_context.py tests/unit/test_llm_client.py tests/unit/test_repair_loop.py tests/unit/test_repository_inspector.py -k 'not incomplete_task'`
  — **26 passed, 2 deselected**.
- Ruff lint, Ruff formatting, and `git diff --check` passed for the changed
  Python files.
- Full command `.venv/bin/pytest -q` — **65 passed, 3 failed**. One existing
  fixture uses `budget.max_seconds: 120.5` although the schema requires an
  integer; two existing tests expect the old “Invalid task envelope” message
  rather than the schema-specific error. These are unrelated to repository
  context.
- Pylance checks were attempted but the workspace Pylance service returned a
  transport error; no Pylance result is claimed.
- Implementation-report and handoff update: `.venv/bin/pytest -q
  tests/unit/test_repair_loop.py::test_agent_repairs_failing_tests_and_succeeds
  tests/unit/test_sandbox.py tests/unit/test_llm_client.py` — **15 passed**.
  Ruff lint, formatting, and `git diff --check` passed.
- Legacy-client compatibility plus task-handoff acceptance selection — **5
  passed, 15 deselected**. Existing clients with the original three-argument
  `generate` method continue to work; context-aware clients use the explicit
  `generate_with_context` extension.
- Full suite after the implementation-report update: **75 passed, 5 failed,
  1 skipped**. Remaining failures: two acceptance tests observe out-of-scope
  changes before guardrail rejection; one task fixture supplies
  `budget.max_seconds: 120.5` despite the integer schema; two tests expect the
  stale “Invalid task envelope” wording. The skipped Gemini acceptance test
  makes no live API request.
- Check-outcome reporting: `.venv/bin/pytest -q
  tests/unit/test_repair_loop.py tests/unit/test_sandbox.py
  tests/unit/test_llm_client.py -k 'not rejects_incomplete_task'` — **23
  passed, 2 deselected**. Acceptance repair-history tests: **19 passed,
  1 skipped, 4 deselected**. Ruff lint/format and `git diff --check` passed.
- Final full suite: **76 passed, 5 failed, 1 skipped**. The five failures are
  the two out-of-scope/dependency-before-check acceptance cases, one
  non-integer timeout fixture, and two stale validation-message assertions.
- Builder check-failure analysis:
  `.venv/bin/pytest -q tests/unit/test_repair_loop.py tests/acceptance/test_build_team_acceptance.py -k 'not incomplete_task'`
  — **23 passed, 1 skipped, 2 deselected**. Pre-check acceptance guardrails:
  `.venv/bin/pytest -q tests/acceptance/test_build_team_acceptance.py -k 'b04 or b05'`
  — **2 passed, 11 deselected**.
- Full suite after this change: `.venv/bin/pytest -q` — **80 passed, 3
  failed, 1 skipped**. Remaining failures are the existing fixture with
  `budget.max_seconds: 120.5` despite the integer schema and two stale
  “Invalid task envelope” assertions. The skipped Gemini acceptance test makes
  no live API call.
- Ruff lint/format and `git diff --check` pass. Pylance found no syntax errors;
  changed report-writing signatures are compatible with all call sites.
- Bounded-repair and test-integrity changes:
  `.venv/bin/pytest -q -k 'not np101_t2_2_zero_repairs and not test_agent_rejects_incomplete_task'`
  — **87 passed, 1 skipped, 3 deselected**. Full suite:
  `.venv/bin/pytest -q` — **87 passed, 3 failed, 1 skipped**. The failures are
  the pre-existing non-integer timeout fixture and two stale task-validation
  message assertions. Ruff lint/format, `git diff --check`, and Pylance
  diagnostics passed.
- Unresolved-failure reporting:
  `.venv/bin/pytest -q tests/unit/test_repair_loop.py::test_agent_stops_after_three_repair_attempts tests/unit/test_repair_loop.py::test_agent_reports_failed_unit_tests_without_claiming_success tests/unit/test_repair_loop.py::test_agent_does_not_retry_for_unrelated_existing_failure`
  — **3 passed**. Ruff lint and formatting and `git diff --check` passed;
  Pylance reported no diagnostics for `agent.py` and no syntax errors in the
  updated repair-loop test.
- Full suite after unresolved-failure reporting: `.venv/bin/pytest -q` —
  **87 passed, 3 failed, 1 skipped**. The same unrelated failures remain: the
  non-integer timeout fixture and two stale task-validation message
  assertions. The skipped Gemini acceptance test makes no live API request.
