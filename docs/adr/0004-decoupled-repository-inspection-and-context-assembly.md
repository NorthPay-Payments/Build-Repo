# ADR-0004: Decoupled Repository Inspection and Scoped Context Assembly

- **Status:** Accepted
- **Date:** 2026-12-10
- **Deciders:** Team 2 (Builder Agent)
- **Related Modules:** `src/builder_agent/repository_inspector.py`, `src/builder_agent/repository_context.py`
- **Related Tests:** `tests/unit/test_repository_inspector.py`, `tests/unit/test_repository_context.py`, `tests/acceptance/test_build_team_acceptance.py`
- **Related ADRs:** Complements ADR-0001 (Contract-First Adapter & Guardrails), ADR-0002 (Builder Agent Runtime), and ADR-0003 (Unresolved Implementation Failure Reporting)

---

## 1. Context and Problem Statement

The Builder Agent must read and navigate an unfamiliar target codebase (the NorthPay Payments API), generate small changes that adhere to local project conventions, and stay strictly inside `allowed_paths` while respecting per-task token and latency budgets (`max_tokens`, `max_seconds`).

As Builder Agent capabilities expanded beyond initial scaffolding, combining file discovery, codebase convention inspection, and LLM prompt construction directly inside the core execution loop (`agent.py`) created three architectural risks:

1. **Context bloat and budget exhaustion:** Passing unfiltered repository files to free-tier or rate-limited LLM providers degrades code-generation quality and risks breaching `max_tokens` caps during multi-iteration repair loops.
2. **Scope and security leakage:** Uncontrolled file traversal can pull out-of-scope files, environment artifacts, or sensitive repository metadata into prompt payloads—weakening least-privilege boundaries before output guardrails ever run.
3. **Low testability of context quality:** When repository reading is intertwined with `agent.py` orchestration or `sandbox.py` Git mutations, validating what context the agent sees requires slow end-to-end runs or live LLM calls rather than fast, deterministic unit tests.

We needed a clear architectural boundary for how the Builder Agent inspects a target repository and assembles bounded, convention-aware context prior to code generation and repair.

---

## 2. Decision Drivers

- **Convention Adherence (Team 2 Core Capability):** Generated edits must match the target repository's directory structure, imports, style, and test layout without hallucinating file paths or symbols.
- **Least-Privilege Scope Containment (Guardrails Requirement):** Context collection must be strictly read-only, respect `allowed_paths`, and remain isolated from mutating Git/shell operations (`sandbox.py`, `project_tools.py`).
- **Token & Rate-Limit Discipline (Cost Awareness Requirement):** Context assembly must be bounded and deterministic so the agent operates reliably on free-tier or local models without extra exploratory LLM round-trips.
- **Deterministic Offline Verification (Engineering Quality Requirement):** Inspection and context selection must be independently verifiable in CI via Pytest unit tests without requiring live LLM API calls.
- **DFD & Architecture Traceability:** Implementation must map cleanly to Level 1 DFD Process `2.0 Fetch Context & Assemble Prompt` and keep `agent.py` focused on workflow coordination.

---

## 3. Considered Options

### Option 1: Dedicated Two-Stage Read-Only Inspection and Scoped Context Assembly (Chosen)
Split repository understanding into two focused modules:
- `repository_inspector.py`: Performs deterministic, read-only structural inspection of the target repository (layout, relevant files, and project metadata) without modifying the workspace.
- `repository_context.py`: Combines inspected repository facts with the validated task specification, `allowed_paths` constraints, and any prior failure/defect feedback to assemble a bounded, task-scoped context package for `agent.py` and `llm_client.py`.

- **Pros:**
  - Enforces a strict read-only boundary separate from `sandbox.py` mutations and `project_tools.py` command execution.
  - Produces deterministic, budget-bounded prompts with zero extra LLM calls for repository exploration.
  - Allows targeted unit testing of both repository inspection (`test_repository_inspector.py`) and context assembly (`test_repository_context.py`) in CI.
  - Keeps `agent.py` focused on runtime state progression and repair-loop coordination.
- **Cons:**
  - Static/heuristic file selection can occasionally omit an indirect dependency located outside the most obvious related modules.
  - Adds two additional modules and interfaces to maintain when target repository conventions evolve.

### Option 2: Inline Repository Reading Inside `agent.py` (Full-Repo or Ad-Hoc File Loading)
Read target files directly inside `agent.py` right before invoking `llm_client.py`, either by loading all files under `allowed_paths` or using inline path helpers.

- **Pros:**
  - Fewer modules and lower upfront structural boilerplate.
  - No intermediate context abstraction to design or update.
- **Cons:**
  - Further inflates `agent.py` (already the largest module in the package) by mixing control flow, filesystem traversal, and prompt budgeting.
  - Scales poorly as target repositories grow; naive loading risks blowing `max_tokens` budgets or diluting model attention with irrelevant code.
  - Makes it difficult to unit-test scope filtering, truncation, and convention extraction independently from the repair loop.

### Option 3: LLM-Driven Iterative Tool-Calling (ReAct File Tools) or Vector RAG Indexing
Expose `list_directory` / `read_file` tools directly to the LLM across multi-turn reasoning loops, or embed and index the target codebase in a vector database (e.g., Chroma or pgvector) for semantic retrieval.

- **Pros:**
  - Dynamically discovers deep cross-module references on large or unfamiliar codebases.
  - Reduces reliance on hand-tuned static selection heuristics.
- **Cons:**
  - Multi-turn exploratory tool calling multiplies LLM requests, latency, and token consumption—directly conflicting with free-tier rate limits and strict per-task budgets.
  - Introduces non-deterministic exploration paths that complicate offline mocked CI testing and reproducibility.
  - Embedding/vector-store infrastructure adds external dependencies and setup overhead disproportionate to a single-task sandbox repository, and broadens the prompt-injection surface if untrusted ticket text steers file reads.

---

## 4. Decision Outcome

We adopt **Option 1**: separating read-only codebase inspection (`repository_inspector.py`) from task-scoped context assembly (`repository_context.py`).

### Architectural Responsibilities
1. **Read-Only Inspection (`repository_inspector.py`):** Scans the target workspace strictly in read-only mode to capture structural facts needed to respect existing project layout and conventions, without invoking Git writes or shell test runners.
2. **Scoped Context Assembly (`repository_context.py`):** Filters and packages inspected repository content against the task specification, `allowed_paths` boundaries, and any repair/defect signals into a bounded context payload consumed by `agent.py` before calling `llm_client.py`.
3. **Clear Module Boundaries:**
   - `repository_inspector.py` and `repository_context.py` own **read-only discovery and context packaging** (DFD Process `2.0`).
   - `sandbox.py` and `project_tools.py` own **isolated workspace mutation and real tool execution** (DFD Process `3.0`).
   - `guardrails.py` remains the **deterministic policy enforcement layer** validating scope, dependencies, and outputs before commit (DFD Processes `1.0`, `3.0`, `4.0`).
   - `approval.py` owns **human-in-the-loop approval handling**, remaining unaffected by how prompt context is constructed.

---

## 5. Consequences

### Positive
- **Predictable Token and Rate-Limit Usage:** Single-pass deterministic context assembly avoids multi-turn LLM exploration overhead, keeping runs inside `max_tokens` and free-tier quotas.
- **Stronger Defense-in-Depth:** Limiting context assembly to read-only inspection aligned with `allowed_paths` reduces the risk of leaking out-of-scope files or secrets into LLM prompts before output guardrails run.
- **High Automated Test Confidence:** Edge cases in file discovery, scope filtering, and context truncation are verified deterministically in `tests/unit/test_repository_inspector.py` and `tests/unit/test_repository_context.py` on every CI run.
- **Cleaner Runtime Modularity:** `agent.py` consumes structured context objects rather than performing raw filesystem traversal, aligning with the modular design established in ADR-0001 and ADR-0002.

### Negative & Mitigations
- **Risk of Missing Indirect Dependencies:** Deterministic selection heuristics may miss a helper file outside immediately matched paths.
  - *Mitigation:* When a missing import or contract mismatch causes sandbox linting/tests to fail, the bounded repair loop surfaces the exact failure trace for subsequent iterations; if still unresolved at the iteration cap, ADR-0003 ensures structured failure reporting rather than silent guesswork.
- **Maintenance Surface:** Context heuristics may need tuning if the Builder Agent is pointed at a non-Python or differently structured repository.
  - *Mitigation:* Isolating repository inspection inside `repository_inspector.py` localizes future language/framework adapters (and any eventual upgrade to AST/symbol indexing or MCP read tools) without changing `agent.py` or `contracts.py`.

---

## 6. Verification and Traceability

| Requirement / Artifact | How ADR-0004 Satisfies It |
| :--- | :--- |
| **Team 2 Core Capabilities** | Implements dedicated codebase navigation (`repository_inspector.py`) and convention-grounded context assembly (`repository_context.py`). |
| **System Guardrails & Scope Control** | Enforces read-only inspection and `allowed_paths`-aware context scoping prior to generation. |
| **Cost Awareness** | Avoids multi-turn exploratory LLM tool calls and caps prompt size for free-tier/local models. |
| **DFD Level 1 Alignment** | Directly realizes Process `2.0 Fetch Context & Assemble Prompt` between `Code Repository` and `LLM Provider`. |
| **Automated Verification** | Verified by `tests/unit/test_repository_inspector.py`, `tests/unit/test_repository_context.py`, and `tests/acceptance/test_build_team_acceptance.py` in GitHub Actions CI. |