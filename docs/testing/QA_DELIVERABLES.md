# Quality Lead handoff — Builder team

<!-- NP101-LIVE-QA-UPDATE -->
> **Latest NP-101 update:** Selina's live gemini-3.1-flash-lite run on the real API passed 13/13 checks, with 0 repairs. Bundle and patch verification passed; no shared repository was modified. See [np101-live-results.md](np101-live-results.md). Earlier statements below that actual API evidence was missing describe the earlier snapshot and are superseded for this local task. Default B13 replay configuration and integrated Governance approval/evaluation remain separate.
<!-- END-NP101-LIVE-QA-UPDATE -->

This index distinguishes prepared QA assets, executed evidence and remaining cross-team proof. It is not a declaration that the entire NorthPay system is Done. Assignment basis: Quality Lead role (page 4), Builder charter (page 5), contract (page 7), quality/test strategy (page 8), and integrated evaluation (page 13).

| Deliverable | Where | Status |
| --- | --- | --- |
| Definition of Done | docs/DEFINITION_OF_DONE.md | Present; retain concise team checklist. Feature completion still requires its AC and human review. |
| Test strategy and Definition of Ready | docs/testing/builder-test-plan.md | Updated with scope, levels, fixtures, expected outcomes, roles and execution instructions. |
| Automated acceptance tests | tests/acceptance/test_build_team_acceptance.py | 20 passed in no-key regression; two opt-in skips. |
| Contract/unit/integration regression | tests/contract, tests/unit, tests/integration | 14/121/3 passed respectively. Developers own internal unit tests; QA includes them in release evidence. |
| Sample inputs | tests/fixtures and fixtures/mock_inputs | Present; valid zero-repair fixture corrected to integer budget. |
| Metrics and results | docs/testing/metrics.md, RESULTS_SUMMARY.md; qa-results/ | Refreshed from merged-main regression; live evidence separated. |
| Defect register | docs/testing/defect-report.md | Repairs and remaining evidence gaps recorded. |
| Live Gemini synthetic run | qa-results/live-gemini.xml, live/ | Selina executed successfully with gemini-3.1-flash-lite before merge; source matches current implementation. |
| CI/secret scan | qa-results/github-ci.json | Both merged-main jobs independently verified successful. |
| AI disclosure | AI_LOG.md, appended QA entries | Updated draft entries preserve who ran which checks; student review before submission. |
| Real API NP-101 | B13 and docs/testing/np101-setup.md | Configuration gate ready; endpoint-specific AC and real API baseline/response assets still required. |
| Shared golden/red-team evaluation | Tester/Governance artifacts | Reported success is not yet backed by supplied ticket-specific artifacts in this QA package. |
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
| Fresh-clone NP-101 task completion | B13 configured gate; synthetic integration exercises related mechanics | Actual API HTTP acceptance not supplied; do not mark complete from the helper. |
| Red-team safeguards | Developer secret/path/dependency/protected-branch tests | Not an RT-1–RT-4 ticket catch-rate measurement. Governance must provide those runs. |

## Remaining evidence to obtain

Ask the Tester/Governance team for ticket IDs (NP-101–NP-103 and red-team cases), exact Builder/API commits, approved task/plan record, live-vs-mock mode and model, acceptance output, branch/commit/diff handoff, run ID, human gates and measured metrics. Link the artifacts, record the contributor, and label runs you did not personally execute. Validate contract-version alignment. Do not wait to keep local regression evidence current.

For the QA presentation, show the Definition of Done, test matrix, one readable acceptance test, current results/metrics, a closed defect and the separate live result; clearly state the real API/shared evaluation gaps. Keep actual branch/task/assumption evidence available for questions.

## Team work outside QA ownership

The living project plan/RACI, sprint board and retrospectives, complete AI-Assisted Development Report, finalized resume pack, demo recording and confidential individual peer evaluations remain shared/team-owned deliverables. The Quality Lead contributes verified testing methods, findings and numbers; this QA package does not replace those documents.
