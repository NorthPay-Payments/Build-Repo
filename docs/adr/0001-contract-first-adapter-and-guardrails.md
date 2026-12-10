# ADR 0001: Contract-first adapter and deterministic guardrails

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

The Builder Agent must integrate with Planner and Tester teams while those teams
and the shared orchestration contract are still in development. It also needs
to create changes safely in an isolated branch without relying on a live model
or remote service during local development and CI.

## Decision

Team 2 defines Contract v0.1 task and result envelopes as JSON Schema
Draft 2020-12 documents. `builder_agent.contracts` is the only adapter boundary
for validating external JSON and converting it to the agent's internal Python
dataclasses. Future contract changes should be adapted there rather than
spread through agent logic.

The agent defaults to a deterministic mock LLM client and a local Git sandbox.
An opt-in Gemini Developer API adapter is available for live runs; credentials
are supplied through the environment and CI continues to use the mock client.
Branch, path, dependency, secret, and budget policies are deterministic checks;
they run before a result is committed to the sandbox branch. CI enforces mock
mode and runs the same contract, unit, lint, formatting, and secret checks.

## Consequences

- Teams can exchange stable synthetic envelopes before the orchestration
  contract is finalized.
- Tests and CI make no model or network calls.
- Guardrail decisions are inspectable and independently testable.
- Other live-model providers and broader contract compatibility remain future work.
