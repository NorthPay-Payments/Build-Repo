# QA/CI repair status

<!-- NP101-LIVE-QA-UPDATE -->
> **Latest NP-101 update:** Selina's live gemini-3.1-flash-lite run on the real API passed 13/13 checks, with 0 repairs. Bundle and patch verification passed; no shared repository was modified. See [np101-live-results.md](np101-live-results.md). Earlier statements below that actual API evidence was missing describe the earlier snapshot and are superseded for this local task. Default B13 replay configuration and integrated Governance approval/evaluation remain separate.
<!-- END-NP101-LIVE-QA-UPDATE -->

Local verification now has no failing tests. This does not assert security completeness or live ticket success.

| Finding | Repair | Verification |
| --- | --- | --- |
| Result fixture lookup had a leading space | Correct references to sample-result-succeeded.json. | Contract tests pass. |
| Valid zero-repair fixture used fractional max_seconds | Set 120, matching the integer-only schema. No new decimal negative case retained. | Valid-fixture test passes. |
| Integration response used obsolete fields | Use tokens and file_edits; remove unsupported assumptions argument. | Three integration cases pass. |
| Fixture tool discovery did not configure formatting | Supply explicit controlled formatter command. | Integration cases pass. |
| Fixture task requested paths inconsistent with its scope | Keep its task limited to the intended edit and preserve existing-test expectations. | Scope case reaches and exercises the guardrail. |
| Pytest produced out-of-scope cache files | Disable bytecode and pytest cache for controlled fixture commands. | Scope enforcement remains active; integration cases pass. |
| Repair response replayed an already applied patch | Use an empty subsequent response to retain the deliberately failing implementation. | Real lint/unit failure checks pass. |
| Ruff lint/format failures | Sort imports and format flagged files; production AST unchanged. | Ruff lint and format checks pass. |

The earlier B04/B05/B08 production defects no longer reproduce on the reviewed agent. Acceptance tests retain their expectations. Test logs distinguish baseline failures from final implementation results. Repair-count assertions match current initial-attempt-plus-repairs semantics.

B09b live synthetic execution passed in Selina's separate run. The merged-main GitHub test and Gitleaks jobs passed (run 48716996430). Still pending: actual API NP-101 acceptance assets and independently evidenced golden runs; these are not inferred from synthetic tests. A task naming an unchanged out-of-scope file currently triggers context clarification; this parser behavior remains unchanged. A passing synthetic refund-helper integration test does not prove a complete refund HTTP endpoint or cumulative-refund accounting.

## Closure evidence and remaining limitations

The merged-main default regression has 158 passed and 2 opt-in skips. Earlier scope/dependency/handoff failures are closed for the exercised cases; corrected fixture/wiring cases now execute and pass. The initial Gitleaks failure was intentional fake Stripe-format test data; the exception is limited to the exact historical finding. No general scan disablement or real-key exception was introduced.

Open integration evidence: Tester/Governance golden-ticket artifacts, matching schema-version agreement, actual API endpoint acceptance, and recorded review/approval evidence. The repository still labels the implementation Contract v0.1; confirm this agrees with Governance's frozen interface before claiming assignment-wide contract completion. No version is changed by this QA audit.
