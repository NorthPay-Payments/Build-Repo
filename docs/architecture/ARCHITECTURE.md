# NorthPay — Builder Agent & System Architecture

## 1. Purpose and System Scope

This document describes the architecture of **Team 2's Builder Agent** (`src/builder_agent/`) within the NorthPay Multi-Agent Software Development Life Cycle (SDLC) platform, as well as the structure of the target **NorthPay Payments API** repository on which it operates[cite: 8].

- **Builder Agent (Team 2 Deliverable):** An autonomous, contract-driven coding specialist that receives an approved task from Team 4's Orchestrator, inspects the target repository in read-only mode, generates structured whole-file edits via an LLM adapter, validates changes inside an isolated Git sandbox against deterministic guardrails and project test suites, commits validated work to a non-`main` feature branch, and emits machine- and human-readable audit artifacts.
- **Target Application (NorthPay Payments API):** A simulated payments service structured as a **Modular Monolith** (single deployable Python application with separated API, Payment, Capture, Refund, Audit, and Data Access modules) operating exclusively on synthetic payment data[cite: 8].

---

## 2. Multi-Agent SDLC Context

The Builder Agent operates as a bounded specialist behind Team 4's Orchestrator using versioned JSON envelopes (`schemas/task-envelope-v0.1.json` and `schemas/result-envelope-v0.1.json`, documented in `docs/BUILDER_CONTRACT.md`):

```text
[Team 1: Planner]
       │  implementation plan
       ▼
[Gate 1: Human Approval] ──► Trusted Out-of-Band ApprovalContext
       │
       ▼
[Team 4: Orchestrator] ──► TaskEnvelope (implement_task + optional repair_context)
       │
       ▼
[Team 2: Builder Agent] ──► Isolated Git Sandbox ─► Guardrails ─► Lint/Format/Test ─► Diff Gate
       │
       ▼
[ResultEnvelope + 7 Audit Artifacts] ──► [Team 3: Tester] ──► [Gate 2: Human Merge Review]
```

- **Retry Routing (`inputs.repair_context`):** When Team 3 (Tester) reports failing verification checks, Team 4 re-invokes the Builder with `inputs.repair_context` (`attempt` 2–3 and structured `defects[]` mapped 1:1 from `tester_outputs.defects`). The Builder checks out the existing task branch and applies targeted repairs while enforcing identical scope, dependency, and diff guardrails.
- **Terminal Result Statuses:** Every run terminates in one of four contract statuses: `succeeded`, `failed`, `needs_clarification`, or `blocked_by_guardrail`.

---

## 3. Capability-to-Technology Architecture

The Builder Agent is organized into **11 Python modules** across six capability areas (aligned with `docs/diagrams/architecture.mmd`, `docs/diagrams/dfd-level-0.mmd`, and `docs/diagrams/dfd-level-1.mmd`):

| Capability Area | Realizing Modules | Core Responsibilities |
| :--- | :--- | :--- |
| **C1: Contract, CLI & Approval Gating** | `contracts.py`<br>`cli.py`<br>`approval.py` | Validates incoming `TaskEnvelope` and outgoing `ResultEnvelope` against Draft 2020-12 JSON schemas, rejecting malformed or unknown fields before any repository or LLM action (ADR-0001). Exposes the local CLI entrypoint and enforces trusted out-of-band `ApprovalContext` (Gate 1 `human_plan_approval`, `approved_ticket_ids`, and immutable `approved_dependencies`). |
| **C2: Deterministic Scope, Dependency & Security Guardrails** | `guardrails.py` | Normalizes `allowed_paths` into an immutable tuple; blocks path traversal, absolute/drive paths, symlink escapes, and protected branches (`main`); parses multi-ecosystem dependency manifests and lockfiles (`pyproject.toml`, `requirements*.txt`, `constraints.txt`, `setup.py`, `setup.cfg`, `Pipfile`, `environment.yml`, `package.json`, and lockfiles) failing closed on parse errors; blocks unauthorized package-install commands (`pip`, `uv`, `poetry`, `pipenv`, `npm`, `yarn`, `pnpm`, `conda`, including nested shells); enforces test-integrity rules, secret scanning, and token/time/iteration budget caps (ADR-0001, ADR-0005). |
| **C3: Read-Only Repository Inspection & Context Assembly** | `repository_inspector.py`<br>`repository_context.py` | Inspects repository structure, symbols, imports, dependencies, and conventions in read-only mode scoped to `allowed_paths`, assembling a bounded `RepositoryContext` (`context.json`) and separating untrusted repository text from trusted task instructions (ADR-0004). |
| **C4: Code Generation & Bounded Repair Reasoning** | `llm_client.py` | Defines the `LLMClient` and `ContextAwareLLMClient` protocols. `GeminiLLMClient` prompts live Gemini models to return structured JSON whole-file edits (`FileEdit` with `action: "write" \| "delete"` and complete file contents) so Git computes canonical diffs without hunk-header corruption. `CachingLLMClient` provides deterministic SHA-256 request caching (`.llm_cache/`), and `MockLLMClient` provides zero-network deterministic responses for CI (ADR-0002). |
| **C5: Isolated Sandbox Execution & Pre-Commit Diff Gate** | `sandbox.py`<br>`project_tools.py` | Clones the target repository into an isolated temporary worktree with sanitized environment variables, checks out the non-`main` task branch, applies whole-file edits (`apply_file_edits()`) or unified diffs (`apply_patch()`) with pre-write path/symlink/dependency checks, discovers and runs project linters/formatters/tests (`ruff`, `pytest`), executes mandatory pre-commit final Git diff validation (`validate_final_diff()` checking `added`, `modified`, `deleted`, `renamed`, empty-diff rejection
