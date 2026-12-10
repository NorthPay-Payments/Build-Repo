# ADR 0002: Builder Agent task execution and model integration

- **Status:** Accepted (documents the current implementation)
- **Date:** 2026-12-09

## Scope

This ADR documents the Builder Agent's current local execution architecture. It
does not describe or replace the NorthPay Payments API architecture in
[`docs/architecture/ARCHITECTURE.md`](../architecture/ARCHITECTURE.md).

## Context

The Builder Agent receives implementation tasks from an Orchestrator and must
validate their scope, generate changes, run the repository's checks, and return
reviewable results. The workflow needs to preserve the shared task/result
contract, keep tests deterministic, and avoid applying generated changes
directly to the user's checked-out branch.

## Decision

### Contract and approval boundary

- The CLI loads a Contract v0.1 task envelope and a separate trusted
  Orchestrator configuration.
- [`contracts.py`](../../src/builder_agent/contracts.py) validates external
  task and result JSON against JSON Schema and Pydantic models, then maps task
  data to internal dataclasses.
- [`approval.py`](../../src/builder_agent/approval.py) checks that human plan
  approval is present, granted, and includes the task's ticket ID. Approval
  data is not accepted from the task envelope itself.
- Invalid tasks and unapproved or out-of-scope tasks are rejected before model
  generation. Approval is ticket-scoped; it is not a cryptographic signature
  or a digest binding approval to the exact task contents.

### Model-client boundary

- [`llm_client.py`](../../src/builder_agent/llm_client.py) defines the
  `LLMClient` protocol and the `GenerationResponse` boundary used by the
  execution loop.
- Deterministic mock mode is the default and is used in CI. It performs no
  network requests.
- Gemini Developer API mode is opt-in through `LLM_MODE=gemini`, with
  credentials and model selection supplied through `GEMINI_API_KEY` and
  `GEMINI_MODEL`. The CLI constructs the Gemini client only for Gemini mode.
- Before generation, the Builder Agent selects task-relevant source files and
  project convention files, extracts Python symbols and imports, and gathers
  declared dependency names. The bounded context is passed through the
  `LLMClient` protocol to the model adapter.
- Relevant files with recognizable secret material are withheld. The Gemini
  adapter also checks the assembled prompt before sending it.

### Execution and isolation

- [`agent.py`](../../src/builder_agent/agent.py) validates the task and
  approval, checks branch and path constraints, discovers project tools, and
  manages the generation/repair loop and result envelope.
- [`repository_context.py`](../../src/builder_agent/repository_context.py)
  ranks repository files using task text, paths, symbols, imports, and source
  contents. It detects explicit path/dependency conflicts and missing context
  before generation. The agent reports selected context metadata in a
  `context_report` artifact under `sandbox_runs/`.
- [`sandbox.py`](../../src/builder_agent/sandbox.py) clones the local
  repository into a temporary directory, checks out or creates the task branch,
  removes its remote and branch upstream, and runs checks with a restricted
  environment and isolated home directory. The temporary workspace is removed
  when the run ends.
- This temporary Git workspace reduces accidental changes to the original
  checkout. It is not an OS-level or network-level security sandbox.
- [`project_tools.py`](../../src/builder_agent/project_tools.py) discovers
  configured lint, formatting, and test commands without installing tools.
- [`guardrails.py`](../../src/builder_agent/guardrails.py) enforces protected
  branch, allowed path, dependency, secret, test-change, and execution-budget
  rules.
- Successful runs commit with a subject containing the task ID and ticket ID,
  export a patch after commit, a verified Git bundle, check report, context
  report, and implementation report under `sandbox_runs/`, and return
  task-branch and full commit information in the result envelope. The bundle
  preserves the task branch after temporary workspace cleanup. The
  implementation report lists modified paths, insertion and deletion counts,
  a diff summary, and assumptions for human review. Clarification results also
  include the context report. The implementation report includes every lint,
  formatting, and test result with captured output across repair attempts;
  attempt history distinguishes the initial implementation from each of at
  most three repairs. Existing tests require explicit task acceptance to be
  changed, and test-runner configuration requires explicit configuration
  acceptance. Unsuccessful checks are never reported as a successful
  implementation.

## Consequences

- Contract validation and deterministic approval checks happen before code
  generation, while tests can use the mock client without model credentials or
  network access.
- Live Gemini runs transmit task details, prior check output, selected source
  snippets, and project convention files to Google's Gemini Developer API.
  Callers should avoid including information they are not authorized to send
  to that service.
- Generated patches are checked in a temporary clone and constrained by the
  task's allowed paths and other guardrails before a result is reported.
- The temporary clone does not prevent all host or network access. Stronger
  isolation would require an OS-level sandbox or equivalent execution boundary.
- Context matching is heuristic and bounded. It can miss semantically related
  files; clarification and the context report make uncertainty visible.

## Alternatives considered

- **Run live models by default:** rejected because it would make local tests and
  CI dependent on credentials, network availability, and provider behavior.
- **Trust approval fields inside the task envelope:** rejected because a task
  payload must not be able to authorize itself.
- **Apply changes in the original working tree:** rejected because it weakens
  branch isolation and makes cleanup and review less reliable.

## Related decisions

- [`0001-contract-first-adapter-and-guardrails.md`](0001-contract-first-adapter-and-guardrails.md)
  records the contract-first adapter and deterministic guardrail decision.
- [`AI_PROMPT_LOG.md`](../AI_PROMPT_LOG.md) records the conversation prompts
  that led to the current implementation.
