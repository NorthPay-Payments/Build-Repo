# Live NP-101 API acceptance result

**Passed:** 13 of 13 top-level checks, no failures, errors or skips.

| Field | Recorded evidence |
| --- | --- |
| Run | run-2026121106003713956473 |
| Mode / model | Live Gemini / gemini-3.1-flash-lite |
| Builder revision | e7293169a5d43d9fb99ba73a0e47405067936498 |
| Target API baseline | 5ab3bdd8569751e7fdd7a4d26365cf36f73460a3 |
| Delivered API commit | b43cbc3492453a03fe08913399a689fc209a2ad9 |
| Repairs | 0 after the initial implementation |
| Total model tokens | 5861 |
| Builder-reported duration | 11.948 seconds |
| Sum of final JUnit case durations | 1.049 seconds |
| Bundle and patch independently verified | Yes |
| Shared repositories modified | No |

Selina executed this run locally. The Builder changed only app.py in a disposable clone of the actual Target-Repo. Independent HTTP cases and the API's existing tests passed on the delivered Git bundle and on an independently reapplied patch. Eight HTTP cases include seven invalid-amount subcases; the other five cases are existing API tests. Thirteen passing checks describe one implementation run, not thirteen independent Builder runs.

The endpoint checks cover partial refunds, exactly available funds, cumulative prior refunds, rejection without balance consumption, exhausted funds, fractional money, unknown/uncaptured payments, and invalid amounts. The documented local task chooses request JSON amount plus response statuses 201/422/404/409/400. These choices require alignment with the shared Planner/Governance contract before calling this an integrated golden-ticket result.

Approval is explicitly a synthetic local-QA fixture, not Governance Gate 1 or Gate 2. The live model was not cached. No API change was pushed or merged. Target has no configured formatter; its formatting step is recorded N/A. Ruff lint and actual tests ran. Different timing boundaries must not be combined, and token usage is not a measured dollar cost.

Evidence folder: qa-results/np101/run-2026121106003713956473/. It contains run.json, task.json, test-approval.json, result.json, http-acceptance.xml, CSV/metrics, delivered/replay outputs and copied sandbox_runs artifacts including the patch, bundle and audit reports. Exact source/check hashes are in run.json.

## How this relates to the other results

- Default Build regression: 158 passed and two optional skips, separately recorded.
- Earlier live balance-helper case: one synthetic task passed, separately recorded.
- This live real API run: 13 checks passed, with 0 repairs.
- B13's older configurable replay gate may still skip in the default suite; this standalone live runner is separate evidence that the actual HTTP task was exercised.

The local real API NP-101 evidence gap is now addressed under these stated assumptions. Planner-to-Builder handoff, real human gates, Governance NP-102/NP-103 and full shared red-team evaluation remain separate. Existing historical reports are not rewritten as though this result existed at their earlier run times.
