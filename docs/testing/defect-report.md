# QA/CI repair status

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

Still pending: opted-in Gemini run, actual API NP-101 AC, independently evidenced golden runs and full-history Gitleaks verification. A task naming an unchanged out-of-scope file currently triggers context clarification; this parser behavior remains unchanged. A passing synthetic refund-helper integration test does not prove a complete refund HTTP endpoint or cumulative-refund accounting.
