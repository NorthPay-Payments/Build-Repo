# Real Target-Repo NP-101 QA run

<!-- NP101-LIVE-QA-UPDATE -->
> **Latest NP-101 update:** Selina's live gemini-3.1-flash-lite run on the real API passed 13/13 checks, with 0 repairs. Bundle and patch verification passed; no shared repository was modified. See [np101-live-results.md](np101-live-results.md). Earlier statements below that actual API evidence was missing describe the earlier snapshot and are superseded for this local task. Default B13 replay configuration and integrated Governance approval/evaluation remain separate.
<!-- END-NP101-LIVE-QA-UPDATE -->

This is independent Builder-team acceptance testing against the real NorthPay starter API. It does not require Planner connectivity. It is separate from Governance's integrated approval workflow and the earlier tiny balance-helper live test.

## Inputs and scope

- Target: https://github.com/NorthPay-Payments/Target-Repo.git. Initial_Repo redirects to this renamed repository.
- Pinned starter: `5ab3bdd8569751e7fdd7a4d26365cf36f73460a3`.
- Task: implement `POST /payments/{id}/refunds`; successful earlier refunds reduce the captured amount still refundable.
- Allowed implementation file: `app.py` only. Existing tests and dependencies cannot change.
- Each invocation creates a unique numeric run ID, a fresh local clone and new output directory. Cloned Git remotes are removed; the runner has no push/merge operations.
- Independent HTTP checks live outside the editable API clone and are hashed before/after the run. Delivered bundle and patch are reconstructed and checked independently after the Builder sandbox exits.

The assignment gives the endpoint and cumulative refund rule, but not the complete HTTP/body contract. This local QA specification explicitly chooses request JSON `{"amount": number}`, success 201, over-balance 422, unknown payment 404, uncaptured payment 409 and invalid amount 400. These are visible local test assumptions, not claims that Planner/Governance approved those details. Confirm alignment before using this run as shared golden-ticket evidence.

The approval JSON is deliberately labeled a synthetic local-QA fixture. Your authorization to run this isolated test is not represented as a real Governance plan approval or permission to merge API changes. No credentials or real payment data are supplied to the API.

## Independent checks

Eight HTTP cases cover partial refund creation; exactly captured funds; exceeding captured funds; earlier refunds reducing the remaining balance; failed refunds not consuming balance; exhausted funds; a 0.30 minus 0.10 minus 0.20 boundary; uncaptured and missing payments; and invalid zero/negative/boolean/string/null/non-finite amounts. One case has seven invalid-amount subcases. The five existing API tests run alongside them: 13 top-level cases in a successful run.

Lint uses installed Ruff with an isolated F-rule check for app.py, not new project dependencies. The target does not configure a formatter, so the formatter command explicitly prints N/A. This is not reported as real formatting validation, and tool auto-discovery is not what this harness tests. API tests use ephemeral loopback ports; bytecode and pytest cache writes are disabled.

Default Build pytest discovery does not collect `np101_http_checks.py` because its name is intentionally outside `test_*.py` patterns. The runner explicitly executes it in a Target-Repo clone, where app.py exists. Do not rename it to a normal Build test without adapting its target-repository fixture.

## Run

Copy the package files into the same relative paths in Build-Repo-QA-connected. With that checkout's virtual environment active:

```sh
python -m pip install -e ".[dev,gemini]"
python scripts/run_np101_qa.py --live
```

The runner defaults to `gemini-3.1-flash-lite`. It uses a configured environment key or prompts with getpass; typing/pasting is hidden. It does not write the key or prompt text containing it. A direct Gemini client is used, without a response cache. Up to the initial attempt plus three repairs can consume API quota; time/token budgets are recorded in task.json. Failed API calls/checks are failures, never quietly converted to passes.

Outputs are outside the Git checkout, under `~/Downloads/NorthPay-QA-Runs/np101/run-.../`. No new output overwrites a prior run. An optional --output-dir changes only that parent; each invocation still creates a fresh unique child. --base requires a full commit hash. --target-repo can point to a local checkout, which is cloned and not edited. New source changes on Target-Repo do not silently change this pinned test baseline.

Run without --live to clone, verify existing API behavior, confirm NP-101 is missing and save the proposed task/approval/check configuration without calling a model. Exit 0 in this prepare-only mode means setup is ready, not that refunds passed. `--recorded-patch PATH` is an optional no-key replay mode, explicitly labeled recorded-response; it is not live AI success.

The Builder uses Git/workspace isolation, not an operating-system sandbox. Generated code runs locally as it does in the existing Builder runtime. No code is deployed and all HTTP requests are to the local fixture server.

## Evidence

`run.json` records mode, Builder source hashes/commit, API base, assumptions, baseline outcome, Builder status and metrics, final check counts and delivered commit. `task.json` and `test-approval.json` retain the exact local inputs. Baseline, delivered bundle and patch-replay stdout/stderr are separate files. `result.json` and the Builder's audit/check/patch/bundle artifacts preserve handoff evidence. The final HTTP JUnit XML is `http-acceptance.xml`.

A successful live run establishes this Builder's ability to perform the specified NP-101 HTTP task on the real starter under those local QA assumptions. It does not establish Planner handoff, Governance Gate 1/Gate 2, all NP-102/NP-103 behavior or the complete red-team catch rate. Share the resulting folder/evidence with the team after review; do not merge the generated API change merely because the isolated test passes.

## Local verification before delivery

The assistant verified the five existing starter tests pass and that the new endpoint checks fail on the unchanged starter. A controlled recorded implementation passed all 13 checks through the real Builder loop, on the delivered Git bundle and independently reapplied patch. No Gemini request was made during that control run.

Three manually seeded faults were independently caught: ignoring earlier refunds, rejecting exact remaining balance and inaccurate floating-point arithmetic. These are small harness controls, not a claimed production mutation-testing score or live model result. See np101-harness-verification.json for mode and observed summaries. Ruff lint/format checks pass on the new runner/check files. The recorded control implementation itself is not shipped as the AI's answer.
