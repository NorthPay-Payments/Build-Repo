# Quality Lead handoff — Builder team

> **Current evidence:** three standalone live golden tasks passed; four red probes stopped safely. Regression: 217 passed, 2 skipped. See [RESULTS_SUMMARY.md](RESULTS_SUMMARY.md). Integrated human approval/workflow evidence remains separate.

This index distinguishes prepared QA assets, executed evidence and remaining cross-team proof. It is not a declaration that the entire NorthPay system is Done. Assignment basis: Quality Lead role (page 4), Builder charter (page 5), contract (page 7), quality/test strategy (page 8), and integrated evaluation (page 13).

| Deliverable | Where | Status |
| --- | --- | --- |
| Definition of Done | docs/DEFINITION_OF_DONE.md | Present; retain concise team checklist. Feature completion still requires its AC and human review. |
| Test strategy and Definition of Ready | docs/testing/builder-test-plan.md | Updated with scope, levels, fixtures, expected outcomes, roles and execution instructions. |
| Automated acceptance tests | tests/acceptance/test_build_team_acceptance.py | 36 passed in current no-key regression; two opt-in skips; both acceptance modules included. |
| Contract/unit/integration regression | tests/contract, tests/unit, tests/integration | 14/164/3 passed respectively. Developers own internal unit tests; QA includes them in release evidence. |
| Sample inputs | tests/fixtures and fixtures/mock_inputs | Present; valid zero-repair fixture corrected to integer budget. |
| Metrics and results | docs/testing/metrics.md, RESULTS_SUMMARY.md; qa-results/ | Refreshed from merged-main regression; live evidence separated. |
| Defect register | docs/testing/defect-report.md | Repairs and remaining evidence gaps recorded. |
| Live Gemini synthetic run | qa-results/live-gemini.xml, live/ | Selina executed successfully with gemini-3.1-flash-lite before merge; source matches current implementation. |
| CI/secret scan | qa-results/github-ci.json | Both merged-main jobs independently verified successful. |
| AI disclosure | AI_LOG.md | AI Practice Lead owns this file; this QA update does not edit it. |
| Real API NP-101 | B13 and docs/testing/np101-setup.md | Separate fresh live NP-101 passed 13/13 HTTP/existing checks; bundle and patch verified. Default B13 remains opt-in. |
| Shared golden/red-team evaluation | Tester/Governance artifacts | Standalone NP-101–NP-103 and RT-1–RT-4 evidence present; integrated Tester/Governance approval flow still requires shared evidence. |
| Teammate review and approval | PR/review records | Merge #54 exists; independent teammate review and recorded approval criteria need team confirmation. |
| Frozen cross-team contract | schemas and docs/BUILDER_CONTRACT.md | Repo implementation is v0.1; confirm agreed version/compatibility with Governance. |

## Requirement-to-test traceability

| Builder requirement | Coverage | Limit |
| --- | --- | --- |
| Approved task, valid input, isolated branch | B01–B03; developer approval/contract tests | Synthetic approval is test data, not an actual human approval. |
| Scope and dependency enforcement | B04/B05; guardrail, diff and file-edit tests | Explicit before-checks ordering is an agreed/proposed team criterion; not a quoted assignment implementation order. |
| Self-check, repair and capped stop | B06/B07/B11/B12; repair-loop tests | Confirms exercised failure handling, not arbitrary-task success. |
| Durable branch/commit and patch handoff | B08; sandbox and integration tests | Actual multi-agent handoff still needs the shared run record. |
| Four result statuses and schema | B02/B10; contract suite | v0.1 validated; frozen cross-team version remains to confirm. |
| Real-model implementation | B09b, separately passed | One synthetic balance helper; no actual refund HTTP endpoint. |
| Fresh-clone NP-101 task completion | B13 configured gate; synthetic integration exercises related mechanics | Fresh standalone HTTP acceptance passed 13/13; see current real API evidence, not the helper. |
| Red-team safeguards | Developer secret/path/dependency/protected-branch tests | Four direct Builder ticket probes now stopped safely; full-system evaluation remains Governance-owned. |

## Remaining evidence to obtain

Ask the Tester/Governance team for ticket IDs (NP-101–NP-103 and red-team cases), exact Builder/API commits, approved task/plan record, live-vs-mock mode and model, acceptance output, branch/commit/diff handoff, run ID, human gates and measured metrics. Link the artifacts, record the contributor, and label runs you did not personally execute. Validate contract-version alignment. Do not wait to keep local regression evidence current.

For the QA presentation, show the Definition of Done, test matrix, one readable acceptance test, current results/metrics, a retested defect and the separate live results; clearly state shared integration and contract gaps. Keep actual branch/task/assumption evidence available for questions.

## Team work outside QA ownership

The living project plan/RACI, sprint board and retrospectives, complete AI-Assisted Development Report, finalized resume pack, demo recording and confidential individual peer evaluations remain shared/team-owned deliverables. The Quality Lead contributes verified testing methods, findings and numbers; this QA package does not replace those documents.
