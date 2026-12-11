# Builder QA results

<!-- NP101-LIVE-QA-UPDATE -->
> **Latest NP-101 update:** Selina's live gemini-3.1-flash-lite run on the real API passed 13/13 checks, with 0 repairs. Bundle and patch verification passed; no shared repository was modified. See [np101-live-results.md](np101-live-results.md). Earlier statements below that actual API evidence was missing describe the earlier snapshot and are superseded for this local task. Default B13 replay configuration and integrated Governance approval/evaluation remain separate.
<!-- END-NP101-LIVE-QA-UPDATE -->

Tested merged main: **84b571db2debd4259d43f33308b2251c80f1cb4b**. This summary separates local regression, a live synthetic task and GitHub CI. It does not claim full golden-ticket acceptance.

| Run | Passed | Failed/errors | Skipped | Evidence |
| --- | --- | --- | --- | --- |
| Full default regression after merge | 158 | 0 | 2 | qa-results/all-tests.xml; full-suite/ |
| Acceptance subset of that same regression | 20 | 0 | 2 | qa-results/acceptance.xml; metrics.json; test-results.csv |
| Selina's pre-merge live Gemini synthetic task | 1 | 0 | 0 | qa-results/live-gemini.xml; live/ |
| GitHub CI on merged main | test and secret-scan jobs succeeded | 0 failed jobs | — | qa-results/github-ci.json |

The full suite includes 121 developer unit, 14 contract, 3 synthetic integration and 22 acceptance instances. The acceptance subset is not an additional 22 executions. Default full-suite execution rate is 98.75%; default acceptance execution rate is 90.91%; both have 100% pass rate among executed cases. Skips are never passes.

## Live evidence

Selina ran B09b with gemini-3.1-flash-lite; the provided console reported one passed, 21 deselected, in 5.52 seconds. The committed JUnit case records 4.505 seconds, Builder-reported 3.62 seconds, zero repair iterations and 881 total model tokens. These are different timing boundaries; do not treat them as equivalent or infer a dollar cost. One run is not a statistical model-quality success rate.

The test verifies real model generation for a synthetic balance calculation, passing local checks, result schema validation and independent reapplication/checking of the exported patch. It does not implement the actual HTTP refund endpoint, establish full NP-101 correctness, or verify human Gate 2 approval. The XML was committed in e522d1e; its exact execution commit was not embedded. Application and acceptance files in that evidence commit match the merged revision. No live request was made by the assistant during this final audit.

B09b remains skipped in the default no-key regression by design even though a separate live run passed. B13 remains blocked until the actual API baseline, task, recorded patch and independent HTTP AC are configured. The actual golden-ticket run reported by the Tester team needs its own artifacts; Governance's NP-101–NP-103 system results are not supplied here.

## CI and evidence provenance

The merged-main GitHub run [48716996430](https://github.com/NorthPay-Payments/Build-Repo/actions/runs/48716996430) completed successfully; its test and secret-scan jobs were independently checked through GitHub's public API. The configured Gitleaks history scan retains narrowly scoped exceptions for deliberate fake test credentials. Passing this configured scan does not prove all security properties.

Ruff lint and formatting also passed in the assistant's local merged-main audit. No production logic, tests, schemas or CI configuration changed during this documentation refresh. tested-commit.txt now identifies the merged revision; provenance.json and reviewed-source-sha256.json identify exact tested inputs. The CSV summarizer's line-ending fix is included in this source revision.

Older qa-results/history/pre-merge-d8bdeac/, docs/testing/local-results.xml and docs/testing/results/ are historical evidence, not current measurements. Only results explicitly attributed to Selina were personally executed by her; this new merged-main regression was assistant-run.
