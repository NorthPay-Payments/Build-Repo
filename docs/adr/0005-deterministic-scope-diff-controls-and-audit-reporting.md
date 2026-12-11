# ADR-0005: Deterministic Scope & Diff Controls, Implementation Audit Reporting, and Final Builder Release Architecture

- **Status:** Accepted
- **Date:** 2026-12-10
- **Deciders:** Team 2 (Builder Agent)
- **Related Modules:** `src/builder_agent/guardrails.py`, `src/builder_agent/sandbox.py`, `src/builder_agent/audit_report.py`, `src/builder_agent/agent.py`, `src/builder_agent/approval.py`, `src/builder_agent/contracts.py`
- **Related Tests:** `tests/unit/test_guardrails.py`, `tests/unit/test_diff_validation.py`, `tests/unit/test_audit_report.py`, `tests/unit/test_sandbox.py`, `tests/unit/test_repair_loop.py`, `tests/unit/test_approval.py`, `tests/contract/test_envelopes.py`, `tests/acceptance/test_build_team_acceptance.py`
- **Related Docs & Schemas:** `docs/BUILDER_CONTRACT.md`, `docs/diagrams/architecture.mmd`, `schemas/task-envelope-v0.1.json`, `schemas/result-envelope-v0.1.json`, `.github/workflows/ci.yml`
- **Related ADRs:** Completes the architectural series alongside ADR-0001 (Contract-First Adapter & Guardrails), ADR-0002 (Builder Agent Runtime), ADR-0003 (Unresolved Implementation Failure Reporting), and ADR-0004 (Decoupled Repository Inspection and Scoped Context Assembly)

---

## 1. Context and Problem Statement

With core contract validation (ADR-0001), bounded sandboxed execution and repair loops (ADR-0002), structured unresolved-failure triage (ADR-0003), and decoupled read-only repository inspection (ADR-0004) in place, the Builder Agent needed final hardening to operate safely as an autonomous specialist in the Multi-Agent SDLC before handoff to Team 3 (Tester) and Team 4 (Orchestration).

Four high-severity operational and governance gaps remained prior to Epic 4:

1. **Scope bypass and filesystem escape risks:** Basic path matching alone cannot prevent path-traversal tricks (`..`), absolute or drive-letter paths, symlink escapes pointing outside `allowed_paths`, cross-boundary Git renames, or mid-run mutation of task constraints.
2. **Silent dependency and toolchain tampering:** Checking only a handful of manifest names misses lockfiles, version upgrades, indirect requirement options, unparseable manifest corruption, and shell-level package installations (`pip install`, `uv add`, `npm install`, or nested `bash -c` invocations) executed during tool checks.
3. **Unvalidated workspace side effects at commit time:** Tool runs, formatters, or generated patches can leave untracked or unplanned files inside the worktree—even within `allowed_paths`—or produce empty no-op commits if the final Git diff is not independently audited right before `git commit`.
4. **Incomplete end-to-end auditability and cross-team retry alignment:** Downstream reviewers (Gate 2 humans, Team 3 Tester, and Team 4 Orchestrator) need deterministic, machine- and human-readable audit artifacts on *every* terminal outcome—not only successful runs—along with a formally documented `inputs.repair_context` contract for Tester-to-Builder retry routing.

We needed a unified, deterministic enforcement and audit architecture to finalize the Builder Agent for production-ready integration.

---

## 2. Decision Drivers

- **Defense-in-Depth Determinism:** Security and scope policies must be enforced in Python at both pre-write and pre-commit boundaries—never delegated to LLM prompt compliance.
- **Fail-Closed Policy Posture:** Missing `allowed_paths`, unparseable dependency manifests, empty diffs, or unauthorized install commands must block execution with structured `GUARDRAIL_*` error codes and zero committed changes.
- **Separation of Untrusted Data and Trusted Authority:** Task envelopes and `repair_context` defect feedback are untrusted data; Gate 1 plan approvals and `approved_dependencies` must remain immutable and sourced exclusively from trusted out-of-band Orchestrator configuration.
- **Complete Auditability Across All Terminal States:** Every run (`succeeded`, `failed`, `needs_clarification`, `blocked_by_guardrail`) must produce deterministic JSON and Markdown audit reports without crashing if the target repository path is missing or read-only.
- **Cross-Team Contract & CI Readiness:** The finalized Builder Agent must align 1:1 with `schemas/task-envelope-v0.1.json` (including `inputs.repair_context` to unblock Team 4's ADR-0001) and pass deterministic offline CI (`ruff check`, `ruff format --check`, `pytest` in mock mode, and Gitleaks secret scanning).

---

## 3. Considered Options

### Option 1: Dual-Boundary Deterministic Guardrails, Mandatory Pre-Commit Diff Gate, and Universal Audit Reporting (Chosen)
Enforce scope and dependency controls at **two independent boundaries**—before writing patches or executing commands (`LocalSandbox.apply_patch()` / `run_checks()`) and again across the complete staged Git state (`LocalSandbox.validate_final_diff()` / `commit()`)—backed by a dedicated `audit_report.py` module that persists JSON and Markdown audit artifacts on every terminal outcome.

- **Pros:**
  - Prevents unauthorized writes, symlink escapes, and package installations from ever touching the worktree or running in the shell.
  - Catches side-effect files, secret leaks, and unplanned edits introduced during tool execution before a commit can be created.
  - Guarantees the exported `patch.diff` matches the exact validated staged diff committed to the task branch.
  - Produces consistent, structured `GUARDRAIL_*` codes and reviewer-ready JSON/Markdown audit reports across all four Result Envelope statuses.
  - Keeps the 11-module package cleanly partitioned and 100% testable offline via mocked LLMs and real temporary Git repositories.
- **Cons:**
  - Adds strictness that requires tests and workflows mutating the worktree directly to go through `apply_patch()` (or register planned paths) so unplanned-change detection does not false-positive.
  - Increases parser maintenance surface in `guardrails.py` across Python and Node dependency ecosystems.

### Option 2: Post-Hoc Single-Pass Validation Only (Check After Edits and Tool Runs)
Allow patches to apply and checks to execute freely inside the temporary sandbox, then run a single `git diff` validation pass right before committing.

- **Pros:**