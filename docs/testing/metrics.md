# Build team QA metrics

The summary script computes these from pytest JUnit XML; it does not call Gemini.

| Metric | Calculation | Meaning |
| --- | --- | --- |
| Test instances | All collected JUnit cases | Parameter variations count separately. |
| Executed | Passed + failed + errors | Skipped cases excluded. |
| Pass rate | Passed / executed × 100 | Acceptance checks met among executed cases. |
| Execution rate | Executed / total × 100 | Includes visibility of blocked/not-run cases. |
| Failures | Cases with failed assertions | Evidence of behavior mismatches, not necessarily one unique defect per case. |
| Errors | Setup/collection/runtime test errors | Investigate separately; not passes. |
| Blocked/not-run | Skipped cases and their reasons | May mean optional opt-in disabled or missing integration assets. |
| Test seconds | Sum of JUnit case time | Not necessarily total wall time. |
| Builder iterations/tokens/time | Agent-reported properties | Mock tokens are zero; not independent model billing/performance. |

See RESULTS_SUMMARY.md and qa-results/ for the current measured counts. Earlier reports are historical; do not mix results from different source/test versions.

The default suite does not measure full ticket success, code coverage, red-team catch rate, live model accuracy or cost. The integrated system's evaluation numbers require its own golden/red-team runs. Do not substitute this acceptance-instance pass rate for those assignment-wide metrics.
