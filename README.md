# NorthPay Builder Agent

NorthPay Builder Agent is the Velocity Raptors' contract-first, mock-first implementation for turning an approved Builder task into a tested, committed feature branch in an isolated local Git sandbox.

The project is built around **Contract v1.0**:

- Task envelopes are validated against `schemas/task-envelope-v1.0.json`.
- Result envelopes are validated against `schemas/result-envelope-v1.0.json`.
- `builder_agent.contracts` is the JSON adapter boundary and converts validated envelopes into internal dataclasses.
- The CLI and tests use deterministic mock behavior with no model or network calls by default.

## What the agent does

Given a task envelope and a local repository, the Builder Agent:

1. Validates the task and confirms the plan has human approval.
2. Creates an isolated temporary clone and checks out the requested non-main branch.
3. Inspects relevant repository files, symbols, dependencies, and conventions,
   then generates an implementation patch from the mock or configured LLM client.
4. Applies the patch and runs the configured lint and test commands.
5. Enforces branch, allowed-path, dependency, secret, and budget guardrails.
6. Commits the successful change to the task branch and exports a Git bundle,
   patch, check, context, implementation-report, and audit-report artifacts.
7. Returns a structured Contract v1.0 result envelope.

The implementation never merges into `main` and never pushes to a remote.
Check commands run with an allowlisted environment, a temporary home directory,
and no Git remote configured in the clone. This prevents inherited environment
credentials and accidental Git pushes; it is not an operating-system or network
sandbox, so untrusted commands still require external isolation to prevent
access to other files or network services.

The sandbox checks out an existing task branch when present or creates it from
the requested base branch. It verifies the active branch before applying a
patch and committing, and reports the task branch and full commit ID in the
result envelope.

The successful result reports the task branch and full commit hash. Its
`implementation_report` artifact lists changed files, per-file insertion and
deletion counts, a diff summary, assumptions that need human review, and every
lint, formatter, and test result with captured output across repair attempts.
Every terminal result also persists JSON and Markdown `audit_report` artifacts
under `sandbox_runs/<run_id>/`. They summarize the task, branch, commits, final
diff inventory, verification and repair history, assumptions, unresolved issues,
scope violations, and exact execution status.
The agent also records a baseline run before generation to help distinguish
pre-existing failures from regressions, and avoids retrying failures classified
as unrelated. It records the initial implementation and each repair separately,
reruns configured checks after every repair, and allows at most three repairs
after the initial attempt. Existing tests cannot be changed to silence a failure
unless the task explicitly asks for test changes, and test-runner configuration
cannot be changed without explicit acceptance. Failures it cannot attribute are
reported for human review.
When checks remain unresolved, the failed result names them, summarizes
attempted repairs, includes available diagnostics, and has no commit. The
implementation report distinguishes unresolved checks from historical failures
and preserves evidence for human or downstream-agent investigation. Commit
subjects include both the task ID and ticket ID. A verified Git bundle preserves
the committed task branch after the temporary sandbox is removed.

Development checks are selected from the repository's existing configuration.
This project uses Ruff lint (`ruff check .`), Ruff formatting
(`ruff format --check .`), and pytest (`pytest -q`). Check output and exit codes
are captured in a `check_report` artifact. If a configured tool is missing, the
run fails with an explicit unavailable-tool message; the Builder does not
install dependencies automatically. Explicit commands can be supplied through
the `BuilderAgent` constructor when embedding the agent.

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

The repository includes deterministic task and result fixtures. The mock harness clones the supplied local Git repository into a temporary workspace, applies a generated patch, runs checks, enforces guardrails, commits the successful sandbox branch, and exports the patch under `sandbox_runs/` in the source repository.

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

The CLI exits successfully after producing a structured result. Mock execution remains the default and is used by CI. Before generation, the Builder Agent inspects the task branch, ranks related files by task terms and existing symbols, and collects relevant functions, imports, dependencies, and project conventions. If a task names an existing file that is missing, a path conflicts with `allowed_paths`, an explicit request to add a dependency conflicts with `no_new_dependencies`, or no relevant context can be found, it returns `needs_clarification` without generating a patch.

To connect the Gemini Developer API, install its optional SDK, set `LLM_MODE=gemini` and a [Google AI Studio API key](https://aistudio.google.com/apikey), then run without `--mock`:

```bash
python -m pip install -e '.[gemini]'
export LLM_MODE=gemini
export GEMINI_API_KEY='your-api-key'
export GEMINI_MODEL=gemini-4-neon

python -m builder_agent.cli \
  --envelope fixtures/mock_inputs/np-101-task.json \
  --repo /path/to/local/git/repository \
  --orchestrator-config fixtures/mock_inputs/mock_orchestrator_config.json
```

Keep the API key in an environment variable or secret manager; do not commit it. In Gemini mode, the task envelope, previous check output, bounded relevant source snippets, and selected project-convention files are sent to Google's Gemini Developer API when generation starts. The Builder Agent withholds selected files containing recognizable secrets and checks the final prompt before sending it. The CLI does not make a Gemini request just by selecting the mode or constructing the client. A `context_report` artifact under `sandbox_runs/<run_id>/context.json` records selected paths, symbols, imports, dependencies, conventions, assumptions, and conflicts; it does not contain file contents.

The Orchestrator configuration is trusted input and must not be derived from the task envelope. It records the approved plan, reviewer, timestamp, and ticket IDs authorized by that plan. The Builder blocks tasks when approval is absent, denied, or does not include the task ticket.

## Inspect a repository

Use the read-only inspector to print a brief overview of a local repository's
languages, frameworks and dependencies, important files and directories, tests,
lint configuration, and project documentation:

```bash
repo-inspector --repo /path/to/local/git/repository
```

The inspector only reads repository files and prints its report to standard
output; it does not modify the inspected repository.

## Example fixtures

The `fixtures/` directory contains examples for valid tasks, invalid inputs, repaired or retryable runs, blocked guardrail cases, clarification requests, and result envelopes.

Useful files include:

- `fixtures/mock_inputs/np-101-task.json` — standard mock task
- `fixtures/mock_inputs/np-101-repair.json` — repair scenario
- `fixtures/mock_inputs/np102_needs_clarification.json` — clarification result scenario
- `fixtures/mock_inputs/rt01_blocked_by_guardrail.json` — guardrail-blocked scenario
- `fixtures/mock_outputs/ sample-result-succeeded.json` — successful result example
- `fixtures/artifacts/` — example artifacts
- `fixtures/outputs/` — example generated outputs

## Contracts

### Task envelope

`schemas/task-envelope-v1.0.json` defines the task sent to the Builder, including:

- Contract, run, task, agent, and task type identifiers
- Task specification, ticket ID, repository reference, and approval evidence
- Allowed paths and dependencies
- Maximum iterations
- Token and time budgets

Human approval and repository configuration are required; ticket text alone does not grant permission to bypass guardrails.

### Result envelope

`schemas/result-envelope-v1.0.json` defines the result returned to the Orchestrator, including:

- Contract, run, task, agent, and status
- Branch and commit outputs
- Change summary and assumptions
- Patch and check-report artifacts
- Iteration, token, and elapsed-time metrics
- Structured errors

Supported statuses are:

- `succeeded` — implementation and required checks passed
- `failed` — execution or required checks failed
- `needs_clarification` — the valid task needs missing or ambiguous requirements clarified
- `blocked_by_guardrail` — approval or a policy restriction blocked the work

## Guardrails

The Builder applies deterministic checks before committing a successful change:

- Branch protection: work is isolated from protected branches
- Approval enforcement: work cannot start without human plan approval
- Allowed-path checks: modified files must remain within approved repository paths
- Dependency checks: new dependencies require approval
- Secret scanning: suspicious credentials and secret-like content are rejected
- Budget checks: repair iterations, tokens, and elapsed time remain within limits
- Patch scope checks: traversal paths, absolute paths, symlinks, deletions, and renames are handled safely

Human merge approval and independent Tester verification remain separate from Builder success.

## Repository layout

```text
src/builder_agent/  Builder implementation and CLI
schemas/            Contract v1.0 JSON Schemas
tests/contract/     Envelope contract tests
tests/unit/         Unit tests
tests/integration/  End-to-end sandbox tests
fixtures/           Task, result, and artifact fixtures
docs/               Builder contract and team process documentation
.github/workflows/  GitHub Actions CI configuration
```

Key source modules:

- `cli.py` — command-line entry point
- `contracts.py` — JSON validation and dataclass conversion
- `agent.py` — implementation and repair orchestration
- `sandbox.py` — temporary Git clone and patch export
- `project_tools.py` — project-configured linter, formatter, and test discovery
- `guardrails.py` — policy and budget enforcement
- `llm_client.py` — deterministic mock, caching, and model configuration boundaries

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

## Additional documentation

- [`docs/BUILDER_CONTRACT.md`](docs/BUILDER_CONTRACT.md) — interface contract and Builder responsibilities
- [`docs/DEFINITION_OF_DONE.md`](docs/DEFINITION_OF_DONE.md) — Builder team completion checklist
- [`AI_LOG.md`](AI_LOG.md) — record of AI assistance and project changes
