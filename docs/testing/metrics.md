# Build team QA metrics

<!-- NP101-LIVE-QA-UPDATE -->
> **Latest NP-101 update:** Selina's live gemini-3.1-flash-lite run on the real API passed 13/13 checks, with 0 repairs. Bundle and patch verification passed; no shared repository was modified. See [np101-live-results.md](np101-live-results.md). Earlier statements below that actual API evidence was missing describe the earlier snapshot and are superseded for this local task. Default B13 replay configuration and integrated Governance approval/evaluation remain separate.
<!-- END-NP101-LIVE-QA-UPDATE -->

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

## Current measured snapshot

| Population | Instances | Executed | Passed | Failed/errors | Skipped | Execution rate | Pass rate among executed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Merged-main default full regression | 160 | 158 | 158 | 0 | 2 | 98.75% | 100% |
| Acceptance subset | 22 | 20 | 20 | 0 | 2 | 90.91% | 100% |
| Separate pre-merge live synthetic case | 1 | 1 | 1 | 0 | 0 | 100% | 100% of one case |

B09b is skipped by default but passed in Selina's separately enabled live run; B13 needs actual API assets. Do not add the subset counts to the full-suite counts. Do not call 100% acceptance-instance pass rate a golden-ticket success rate.

Live XML records 881 model tokens and zero repairs for one task. Builder time is 3.62s, JUnit case time 4.505s and console wall time 5.52s. Each metric has its own boundary; no cost estimate or population latency conclusion is claimed. Model name comes from Selina's execution command, since the XML does not encode it.

The reportable unresolved system metrics are actual NP-101–NP-103 end-to-end success, guardrail catch/false-positive rate on shared red-team tickets, human interventions and cost/latency across comparable runs. Obtain these from Governance's evaluation harness; local pytest totals do not supply them. The older failing snapshots establish development history but use different test populations, so they are not a controlled sprint-to-sprint quality comparison.
