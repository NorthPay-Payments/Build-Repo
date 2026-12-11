# NorthPay — Builder Agent Component Diagram

## Overview

- **Builder Agent (`src/builder_agent/`):** Modular, contract-first Python service composed of **11 source modules** organized across contract adaptation, approval gating, read-only context assembly, structured whole-file code generation, isolated Git sandbox execution, deterministic guardrails, and universal audit reporting.
- **Target Application (NorthPay Payments API):** Simulated payments service structured as a **Modular Monolith** operating on synthetic payment data.

**Status:** Approved  
**Decision Owner:** Tech Lead

---

## Builder Agent Component Diagram

```mermaid
flowchart TB
    ORCH["Team 4: Orchestrator<br/>(TaskEnvelope / ResultEnvelope v1.0)"]
    REPO["Target Repository<br/>(NorthPay Payments API)"]
    GEMINI["Gemini Developer API<br/>(Structured Whole-File JSON Edits)"]

    subgraph AGENT["Builder Agent (src/builder_agent/)"]
        direction TB
        CLI["cli.py<br/>CLI Entrypoint & Arg Parsing"]
        CONTRACTS["contracts.py<br/>JSON Schema v1.0 Validation & Dataclasses"]
        APPROVAL["approval.py<br/>Trusted Gate 1 ApprovalContext"]
        CORE["agent.py<br/>Bounded Repair Loop & Failure Attribution"]
        INSPECTOR["repository_inspector.py<br/>Read-Only Repo & Convention Scanner"]
        CONTEXT["repository_context.py<br/>Scoped Context & Prompt Payload Builder"]
        LLM["llm_client.py<br/>LLMClient, CachingLLMClient & MockLLMClient"]
        SANDBOX["sandbox.py<br/>Isolated Git Worktree, File Edits & Diff Gate"]
        TOOLS["project_tools.py<br/>Linter, Formatter & Test Runner Discovery"]
        GUARDRAILS["guardrails.py<br/>Path, Branch, Dep, Test & Secret Guardrails"]
        AUDIT["audit_report.py<br/>JSON & Markdown Audit Report Generator"]

        CLI --> CONTRACTS
        CLI --> APPROVAL
        CLI --> CORE
        CORE --> CONTRACTS
        CORE --> APPROVAL
        CORE --> INSPECTOR
        INSPECTOR --> CONTEXT
        CORE --> CONTEXT
        CORE --> LLM
        CORE --> SANDBOX
        SANDBOX --> TOOLS
        SANDBOX --> GUARDRAILS
        CORE --> GUARDRAILS
        CORE --> AUDIT
    end

    ORCH <-->|"Contract v1.0 Envelopes"| CONTRACTS
    INSPECTOR -->|"Read-Only Inspection"| REPO
    SANDBOX <-->|"Isolated Clone & Task Branch"| REPO
    LLM <-->|"Whole-File JSON Edits"| GEMINI
```

---

## Builder Agent Component Responsibilities

| Component | Module | Responsibility |
| :--- | :--- | :--- |
| **CLI Harness** | `src/builder_agent/cli.py` | Parses CLI flags (`--envelope`, `--repo`, `--orchestrator-config`, `--mock`, `--out`), loads trusted approval config, and writes the terminal `ResultEnvelope`. |
| **Contract Adapter** | `src/builder_agent/contracts.py` | Validates incoming `TaskEnvelope` and outgoing `ResultEnvelope` payloads against `schemas/*-v1.0.json` and converts them to/from typed Python dataclasses. |
| **Approval Gate** | `src/builder_agent/approval.py` | Validates trusted out-of-band Gate 1 `ApprovalContext` (`human_plan_approval`, `approved_ticket_ids`, and immutable `approved_dependencies`). |
| **Execution Coordinator** | `src/builder_agent/agent.py` | Orchestrates baseline checks, context assembly, the bounded repair loop (`max_iterations <= 3`), baseline-vs-regression failure attribution, and terminal envelope assembly. |
| **Repository Inspector** | `src/builder_agent/repository_inspector.py` | Performs read-only inspection of repository layout, languages, dependencies, symbols, and lint/test tooling (`repo-inspector` CLI). |
| **Context Assembler** | `src/builder_agent/repository_context.py` | Ranks relevant files within `allowed_paths`, extracts bounded snippets and conventions, redacts secrets, and detects missing-file or scope conflicts before generation. |
| **LLM Boundary** | `src/builder_agent/llm_client.py` | Provides `LLMClient`, `GeminiLLMClient` (structured whole-file JSON `FileEdit` output with existing-test preservation), `CachingLLMClient` (`.llm_cache/`), and deterministic `MockLLMClient`. |
| **Isolated Git Sandbox** | `src/builder_agent/sandbox.py` | Clones the target repo into a sanitized temporary worktree, applies whole-file edits (`apply_file_edits()`, skipping unchanged writes) or patches, runs pre-commit final diff validation, commits to the task branch, and exports `patch.diff` and `task-branch.bundle`. |
| **Project Tool Discovery** | `src/builder_agent/project_tools.py` | Discovers repository-configured linter (`ruff check`), formatter (`ruff format --check`), and test (`pytest`) commands. |
| **Deterministic Guardrails** | `src/builder_agent/guardrails.py` | Enforces branch protection (`main`), `allowed_paths`, symlink safety, multi-ecosystem dependency manifest/install restrictions, existing-test integrity, secret scanning, and token/time/iteration budgets. |
| **Audit Reporter** | `src/builder_agent/audit_report.py` | Emits `implementation_audit_report.json` and `implementation_audit_report.md` under `sandbox_runs/<run_id>/` across all four terminal statuses. |

---

## Target Repository Components (NorthPay Payments API — Modular Monolith)

The Builder Agent executes tasks against the NorthPay Payments API, which separates payment domain logic into modules inside a single deployable Python service:

| Component | Responsibility |
| :--- | :--- |
| **REST API Layer** | Handles HTTP request validation, idempotency enforcement, and standardized error responses. |
| **Payment Module** | Creates and retrieves payment records. |
| **Capture Module** | Processes payment captures and updates authorization state. |
| **Refund Module** | Processes full and partial refunds and enforces refundable balance limits. |
| **Audit Module** | Records transaction activity and high-value approval flags. |
| **Data Access Layer** | Manages transaction-consistent persistence of synthetic payment and refund records. |

---

## Related Architecture Documentation & ADRs

- [System Architecture (`ARCHITECTURE.md`)](./ARCHITECTURE.md)
- [Capability & Technology Diagram (`docs/diagrams/architecture.mmd`)](../diagrams/architecture.mmd)
- [Data Flow Diagrams (`docs/diagrams/dfd-level-0.mmd` & `dfd-level-1.mmd`)](../diagrams/)
- [ADR-0001: Contract-First Adapter and Deterministic Guardrails](../adr/0001-contract-first-adapter-and-guardrails.md)
- [ADR-0002: Builder Agent Runtime and Bounded Repair Loop](../adr/0002-builder-agent-runtime.md)
- [ADR-0003: Unresolved Implementation Failure Attribution and Reporting](../adr/0003-unresolved-implementation-failure-reporting.md)
- [ADR-0004: Decoupled Repository Inspection and Context Assembly](../adr/0004-decoupled-repository-inspection-and-context-assembly.md)
- [ADR-0005: Deterministic Scope & Diff Controls and Audit Reporting](../adr/0005-deterministic-scope-diff-controls-and-audit-reporting.md)
