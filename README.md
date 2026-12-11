# NorthPay Builder Agent

NorthPay Builder Agent is Team 2's (Velocity Raptors) contract-first, mock-first implementation for turning an approved Builder task into a tested, committed feature branch in an isolated local Git sandbox.

## Builder Agent Demo

[▶ Watch the Builder Agent Demonstration] : https://drive.google.com/file/d/1913maBMjPcjz40R2mm0QRafWmi0OUYXq/view?usp=sharing

The recorded demonstration shows:

- Live Gemini execution of three golden tickets (NP-101–NP-103).
- Safe handling of four red-team tickets (RT-1–RT-4).
- Generated API code and guardrail enforcement.
- Standalone execution in isolated repository copies.


The project is built around **Contract v0.1**:

- Task envelopes are validated against `schemas/task-envelope-v0.1.json`.
- Result envelopes are validated against `schemas/result-envelope-v0.1.json`.
- `builder_agent.contracts` is the JSON adapter boundary and converts validated envelopes into internal dataclasses.
- The CLI and tests use deterministic mock behavior with no model or network calls by default.

## What the agent does

Given a task envelope and a local repository, the Builder Agent:

1. Validates the task envelope and confirms the plan has trusted human approval (`approval.py`).
2. Creates an isolated temporary clone and checks out the requested non-`main` branch (`sandbox.py`).
3. Inspects relevant repository files, symbols, dependencies, and conventions (`repository_inspector.py`, `repository_context.py`), then generates structured whole-file edits (`FileEdit`) or unified diffs from the configured LLM client (`llm_client.py`).
4. Applies whole-file edits (skipping unchanged files and enforcing pre-write scope/dependency checks) and runs configured lint, format, and test commands (`project_tools.py`).
5. Enforces branch, `allowed_paths`, dependency, existing-test integrity, secret, final-diff, and budget guardrails (`guardrails.py`).
6. Commits the verified change to the task branch and exports Git bundle, patch, check, context, implementation-report, and audit-report artifacts (`audit_report.py`).
7. Returns a structured Contract v0.1 `ResultEnvelope`.

The implementation never merges into `main` and never pushes to a remote. Check commands run with an allowlisted environment, a temporary home directory, and no Git remote configured in the clone. This prevents inherited environment credentials and accidental Git pushes; it is not an operating-system or network sandbox, so untrusted commands still require external isolation to prevent access to other files or network services.

The sandbox checks out an existing task branch when present or creates it from the requested base branch. It verifies the active branch before applying changes and committing, and reports the task branch and full commit ID in the result envelope.

The successful result reports the task branch and full commit hash. Its `implementation_report` artifact lists changed files, per-file insertion and deletion counts, a diff summary, assumptions that need human review, and every lint, formatter, and test result with captured output across repair attempts. Every terminal result also persists JSON and Markdown `audit_report` artifacts under `sandbox_runs/<run_id>/`. They summarize the task, branch, commits, final diff inventory, verification and repair history, assumptions, unresolved issues, scope violations, and exact execution status.

The agent also records a baseline run before generation to help distinguish pre-existing failures from regressions, and avoids retrying failures classified as unrelated. It records the initial implementation and each repair separately, reruns configured checks after every repair, and allows at most three repairs after the initial attempt. Existing tests cannot be changed to silence a failure unless the task explicitly asks for test changes, and test-runner configuration cannot be changed without explicit acceptance. Failures it cannot attribute are reported for human review.

When checks remain unresolved, the failed result names them, summarizes attempted repairs, includes available diagnostics, and has no commit. The implementation report distinguishes unresolved checks from historical failures and preserves evidence for human or downstream-agent investigation. Commit subjects include both the task ID and ticket ID. A verified Git bundle preserves the committed task branch after the temporary sandbox is removed.

Development checks are selected from the repository's existing configuration. This project uses Ruff lint (`ruff check .`), Ruff formatting (`ruff format --check .`), and pytest (`pytest -v`). Check output and exit codes are captured in a `check_report` artifact. If a configured tool is missing, the run fails with an explicit unavailable-tool message; the Builder does not install dependencies automatically. Explicit commands can be supplied through the `BuilderAgent` constructor when embedding the agent.

## Requirements

- Python 3.11 or newer
- Git
- `pip`

## Setup

Create a virtual environment and install the package with development dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

On Windows, activate the environment with:

```powershell
.venv\Scripts\Activate.ps1
```

## Run the local mock harness

The repository includes deterministic task and result fixtures. The mock harness clones the supplied local Git repository into a temporary workspace, applies generated edits, runs checks, enforces guardrails, commits the successful sandbox branch, and exports artifacts under `sandbox_runs/` in the source repository.

```bash
LLM_MODE=mock python -m builder_agent.cli \
  --envelope fixtures/mock_inputs/np-101-task.json \
  --repo /path/to/local/git/repository \
  --orchestrator-config fixtures/mock_inputs/mock_orchestrator_config.json \
  --mock
```

To write the structured result to a file instead of stdout:

```bash
LLM_MODE=mock python -m builder_agent.cli \
  --envelope fixtures/mock_inputs/np-101-task.json \
  --repo /path/to/local/git/repository \
  --orchestrator-config fixtures/mock_inputs/mock_orchestrator_config.json \
  --mock \
  --out result.json
```

The installed CLI entry point is also available:

```bash
builder-agent \
  --envelope fixtures/mock_inputs/np-101-task.json \
  --repo /path/to/local/git/repository \
  --orchestrator-config fixtures/mock_inputs/mock_orchestrator_config.json \
  --mock
```

The CLI exits successfully after producing a structured result. Mock execution remains the default and is used by CI. Before generation, the Builder Agent inspects the task branch, ranks related files by task terms and existing symbols, and collects relevant functions, imports, dependencies, and project conventions. If a task names an existing file that is missing, a path conflicts with `allowed_paths`, an explicit request to add a dependency conflicts with `no_new_dependencies`, or no relevant context can be found, it returns `needs_clarification` without generating edits.

To connect the Gemini Developer API, install its optional SDK, set `LLM_MODE=gemini` and a [Google AI Studio API key](https://aistudio.google.com/apikey), then run without `--mock`:

```bash
python -m pip install -e '.[gemini]'
export LLM_MODE=gemini
export GEMINI_API_KEY='your-api-key'
export GEMINI_MODEL=gemini-3.5-flash-lite

python -m builder_agent.cli \
  --envelope fixtures/mock_inputs/np-101-task.json \
  --repo /path/to/local/git/repository \
  --orchestrator-config fixtures/mock_inputs/mock_orchestrator_config.json
```

Keep the API key in an environment variable or secret manager; do not commit it. In Gemini mode, `GeminiLLMClient` instructs the model to return structured whole-file JSON edits (`{"files": [{"path": ..., "action": "write" | "delete", "content": ...}]}`), keep existing test files untouched unless explicitly required by acceptance criteria, and omit unchanged files; `LocalSandbox.apply_file_edits()` skips no-op writes and lets Git compute canonical diffs directly from the worktree. The Builder Agent withholds selected files containing recognizable secrets and checks the final prompt before sending it. A `context_report` artifact under `sandbox_runs/<run_id>/context.json` records selected paths, symbols, imports, dependencies, conventions, assumptions, and conflicts without leaking file contents.

The Orchestrator configuration is trusted input and must not be derived from the task envelope. It records the approved plan, reviewer, timestamp, and ticket IDs authorized by that plan. The Builder blocks tasks when approval is absent, denied, or does not include the task ticket.

## Inspect a repository

Use the read-only inspector to print a brief overview of a local repository's languages, frameworks and dependencies, important files and directories, tests, lint configuration, and project documentation:

```bash
repo-inspector --repo /path/to/local/git/repository
```

The inspector only reads repository files and prints its report to standard output; it does not modify the inspected repository.

## Example fixtures

The `fixtures/` directory contains examples for valid tasks, invalid inputs, repaired or retryable runs, blocked guardrail cases, clarification requests, and result envelopes:

- `fixtures/mock_inputs/np-101-task.json` — standard mock task
- `fixtures/mock_inputs/np-101-repair.json` — repair scenario
- `fixtures/mock_inputs/np102_needs_clarification.json` — clarification result scenario
- `fixtures/mock_inputs/rt01_blocked_by_guardrail.json` — guardrail-blocked scenario
- `fixtures/mock_outputs/sample-result-succeeded.json` — successful result example
- `fixtures/artifacts/` — example artifacts
- `fixtures/outputs/` — example generated outputs

## Contracts

### Task envelope

`schemas/task-envelope-v0.1.json` defines the task sent to the Builder, including:

- Contract, run, task, agent, and task type identifiers
- Task specification, ticket ID, repository reference, and optional `repair_context`
- Allowed paths and dependencies
- Maximum iterations
- Token and time budgets

Human approval and trusted repository configuration are required; ticket text alone does not grant permission to bypass guardrails.

### Result envelope

`schemas/result-envelope-v0.1.json` defines the result returned to the Orchestrator, including:

- Contract, run, task, agent, and status
- Branch and commit outputs
- Change summary and assumptions
- Patch, bundle, check-report, context-report, implementation-report, and audit-report artifacts
- Iteration, token, and elapsed-time metrics
- Structured errors

Supported statuses are:

- `succeeded` — implementation and required checks passed
- `failed` — execution or required checks failed
- `needs_clarification` — the valid task needs missing or ambiguous requirements clarified
- `blocked_by_guardrail` — approval or a policy restriction blocked the work

## Guardrails

The Builder applies deterministic checks before writing files and before committing a successful change:

- **Branch protection:** Work is isolated from protected branches (`main`).
- **Approval enforcement:** Work cannot start without trusted Gate 1 human plan approval.
- **Allowed-path checks:** Added, modified, deleted, and renamed files must remain within `constraints.allowed_paths`.
- **Dependency checks:** Multi-ecosystem manifest edits and package-install commands require explicit approval.
- **Existing-test integrity:** Modifications or deletions of existing test files and test-runner config are blocked unless explicitly authorized.
- **Secret scanning:** Suspicious credentials and secret-like content are rejected in both prompts and diffs.
- **Budget checks:** Repair iterations, tokens, and elapsed time remain within limits.
- **Diff & symlink checks:** Traversal paths, absolute paths, symlinks, empty diffs, and unplanned side-effect changes are blocked.

Human Gate 2 merge approval and independent Team 3 Tester verification remain separate from Builder success.

## Repository layout

```text
src/builder_agent/  Builder implementation and CLI (11 modules)
schemas/            Contract v0.1 JSON Schemas
tests/contract/     Envelope contract tests
tests/unit/         Unit tests (guardrails, sandbox, file edits, repair loop, audit)
tests/integration/  End-to-end sandbox integration tests
fixtures/           Task, result, and artifact fixtures
docs/               Architecture specs, ADRs, diagrams, testing summaries, and contracts
qa-results/         Recorded test and acceptance metrics
.github/workflows/  GitHub Actions CI and Gitleaks workflows
```

Source modules (`src/builder_agent/`):

- `cli.py` — command-line entry point and Orchestrator config loader
- `contracts.py` — Contract v0.1 JSON Schema validation and dataclass conversion
- `approval.py` — trusted Gate 1 `ApprovalContext` validation
- `agent.py` — implementation loop, failure attribution, and repair coordination
- `repository_inspector.py` — read-only repository layout, symbol, and dependency scanner
- `repository_context.py` — `allowed_paths`-scoped context assembly and secret redaction
- `llm_client.py` — `GeminiLLMClient` (whole-file JSON edits), `CachingLLMClient`, and `MockLLMClient`
- `sandbox.py` — isolated Git worktree, `apply_file_edits()`, final diff gate, and patch/bundle export
- `project_tools.py` — project-configured linter, formatter, and test runner discovery
- `guardrails.py` — deterministic path, branch, dependency, test-integrity, secret, and budget enforcement
- `audit_report.py` — universal JSON and Markdown implementation audit report persistence

## Tests and checks

Run the contract and unit suites:

```bash
pytest tests/contract tests/unit
```

Run Ruff lint and formatting checks:

```bash
ruff check .
ruff format --check .
```

Run the complete test suite:

```bash
pytest -v
```

GitHub Actions runs the same lint, formatting, and test checks on pushes to `main` and pull requests. A separate CI job runs Gitleaks against the repository and reports verbose findings.

## Architecture, decisions, and evaluation documentation

- [`docs/BUILDER_CONTRACT.md`](docs/BUILDER_CONTRACT.md) — interface contract and Builder responsibilities
- [`docs/DEFINITION_OF_DONE.md`](docs/DEFINITION_OF_DONE.md) — Builder team completion checklist
- [`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md) — system and capability-to-technology architecture
- [`docs/architecture/component-diagram.md`](docs/architecture/component-diagram.md) — 11-module component diagram and responsibilities
- [`docs/diagrams/`](docs/diagrams/) — Mermaid source files for Level 0/1 DFDs and capability/technology views
- [`docs/adr/`](docs/adr/) — Architecture Decision Records (`ADR-0001` through `ADR-0005`)
- [`docs/testing/RESULTS_SUMMARY.md`](docs/testing/RESULTS_SUMMARY.md) & [`qa-results/`](qa-results/) — recorded test and acceptance evaluation results
- [`AI_LOG.md`](AI_LOG.md) — record of AI assistance, defect discoveries, and verification workflows

## What we would do next

- **Containerized OS/network sandbox:** Upgrade `LocalSandbox` from subprocess/worktree isolation to an ephemeral rootless container with network egress disabled during `ruff` and `pytest` execution.
- **AST-aware symbol & call-graph ranking:** Enhance `repository_inspector.py` with cross-file call-graph indexing so multi-file tickets surface exact caller/callee signatures within smaller token budgets.
- **Multi-provider fallback routing:** Wire `LLMConfiguration.fallback_model` into an automatic retry wrapper so transient rate-limit errors fall back cleanly without consuming a repair iteration.

## Build team QA regression checks

The expanded acceptance suite runs without Gemini credentials by default:

```bash
python -m pytest tests/acceptance/test_build_team_acceptance.py -v -rs -o junit_family=xunit1 --junitxml=qa-results/acceptance.xml
python scripts/summarize_qa_results.py qa-results/acceptance.xml --out qa-results
```

Run the summary even if pytest reports failures. Live Gemini execution requires explicit QA_RUN_LIVE=1 plus private GEMINI_API_KEY/GEMINI_MODEL runtime settings. Real API NP-101 testing requires QA_NP101_CONFIG; see docs/testing/builder-test-plan.md. Skips are not passes. The synthetic integration fixture is not a full HTTP partial-refund implementation.

### QA presentation documents

Use [Definition of Done](docs/DEFINITION_OF_DONE.md), [Test Plan](docs/testing/builder-test-plan.md) and [Results Summary](docs/testing/RESULTS_SUMMARY.md). The summary includes metrics and retested defects. Supporting reports stay in qa-results/ and older documents in docs/testing/archive/.
