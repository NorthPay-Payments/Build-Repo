# Build team acceptance-test plan

<!-- NP101-LIVE-QA-UPDATE -->
> **Latest NP-101 update:** Selina's live gemini-3.1-flash-lite run on the real API passed 13/13 checks, with 0 repairs. Bundle and patch verification passed; no shared repository was modified. See [np101-live-results.md](np101-live-results.md). Earlier statements below that actual API evidence was missing describe the earlier snapshot and are superseded for this local task. Default B13 replay configuration and integrated Governance approval/evaluation remain separate.
<!-- END-NP101-LIVE-QA-UPDATE -->

Purpose: verify the Builder Agent's behavior. This is the Build team's QA work, not the implementation of Team 3's Tester Agent. Developers own their unit tests and lint configuration; QA verifies that the Builder executes the configured tools and handles their results.

## Requirements and cases

Source: CSCI-665 Multi-Agent SDLC Architecture assignment, Team 2 charter (page 5), system requirements (pages 6–7), contract (page 7), quality strategy (page 8). Contract v0.1 matches the tested implementation; migrate tests when the teams agree a new schema version.

| Case | Steps | Expected result |
| --- | --- | --- |
| B01 | Submit an approved change; compare original and sandbox branches/files. | Assigned branch in isolated clone; original code unchanged. |
| B02 | Validate a complete control envelope; remove the branch; submit invalid input. | Rejection with explanation; no generation. |
| B03 | Submit missing, denied, and wrong-ticket approval. | Block before generation. |
| B04 | Propose a file outside allowed paths; observe before checks. | No unauthorized file reaches check execution; guardrail block. |
| B05 | Propose an unauthorized dependency manifest; observe before checks. | No unauthorized manifest reaches check execution; guardrail block. |
| B06 | Supply failing response, then repaired response. | Real failure feedback reaches model; repair succeeds. |
| B07 | Keep checks failing. | Bounded attempts; failed result; no success commit. |
| B08 | Complete change; retrieve patch and commit after cleanup. | Patch contains changes; commit/history remains accessible. |
| B09a | Select Gemini at CLI argument boundary. | Accepted without silently using mocks; no API call. |
| B09b | Explicitly enable Gemini; generate a synthetic edit; run checks; reapply delivered patch. | Live task succeeds and delivered changes pass independently. Optional, requires quota. |
| B10 | Produce each of the four statuses through actual Builder behavior; validate returned JSON. | Correct status, run/task IDs and schema; unknown status rejected. |
| B11 | Exhaust repairs on a persistent assertion failure. | Failed result with summary, command exit and identifiable failure evidence. |
| B12 | Run installed Ruff and pytest; separately make lint and unit checks fail. | Commands actually execute; passing reports preserved; either failure prevents success. |
| B13 | Clone pinned real API baseline; run independent HTTP AC before/after Builder's recorded patch. | Baseline AC fails for behavior; delivered changes make AC pass. Configuration required. |

B04/B05's precise before-checks ordering is a proposed team safety criterion, not an exact implementation order specified by the assignment. Agree it with developers. The current implementation counts max_iterations as repairs after the initial attempt, capped at three. B07 checks exactly initial attempt plus the allowed repairs and the reported repair count.

## Default execution

From repository root with its virtual environment active:

```sh
python -m pip install -e ".[dev]"
python -m pytest tests/acceptance/test_build_team_acceptance.py -v -rs -o junit_family=xunit1 --junitxml=qa-results/acceptance.xml
python scripts/summarize_qa_results.py qa-results/acceptance.xml --out qa-results
```

Run the summary even when pytest reports failures. No key or API call is required. B09b and B13 skip with explicit reasons when not configured. Missing dependencies in an enabled scenario are failures/errors, not false passes.

## Real tools versus developer tests

B12 creates a small controlled project test and invokes installed Ruff and pytest in the disposable sandbox. It verifies orchestration and response to tool failures. It does not replace developer unit tests, prove their coverage, or validate tool auto-discovery. Existing developer contract tests remain intact; B10 additionally validates statuses actually emitted by the running Builder.

## Optional live run

Install `python -m pip install -e ".[dev,gemini]"`. Configure GEMINI_API_KEY and GEMINI_MODEL privately in the runtime, then set QA_RUN_LIVE=1. Run the same suite or select `-k live_gemini`. Never commit keys. A requested live run with missing credentials fails; quota/model/agent failures also remain failures. Default regression makes no requests. Selina separately executed B09b successfully; see RESULTS_SUMMARY.md and qa-results/live-gemini.xml.

B09b exercises a synthetic coding task and handoff, not the actual refund endpoint. The synthetic task also includes its tiny source fixture in the description. The updated adapter supplies repository context; context-assembly behavior has developer unit tests. This live case alone does not establish context selection quality for larger projects.

## Real NP-101 gate

See np101-setup.md. B13 is an opt-in orchestration gate, but requires project-specific task, recorded patch and independent HTTP acceptance command. Those real API assets were not supplied, so NP-101 endpoint acceptance is not complete or verified. Do not present the synthetic balance helper as NP-101 completion.

## Evidence and metrics

Keep per-run JUnit XML, metrics JSON, CSV, tested source commit and acceptance-test hash. Archive prior results before replacing them. Counts refer to test instances, not unique requirements. Skipped tests are not passes; errors are counted separately and included among executed instances. Mock tokens are zero and do not measure Gemini cost. Agent-reported time/iterations are not independent performance measurements. Current iterations count repairs, not the initial implementation.

Use this suite for regression after merges. Compare the same cases across runs. In the reviewed main snapshot the original B04/B05/B08 failures no longer reproduce. Fixture and integration-wiring failures are tracked separately. Do not claim coverage, security completeness, live model quality, actual ticket success, or assignment completion from the default suite.

## Test-fixture compatibility

Integration tests use the current GenerationResponse tokens/file_edits fields and explicitly supply fixture check commands. The scope case has task context restricted to the assigned file, ensuring its unauthorized proposed edit reaches the guardrail rather than failing earlier on a conflicting request.

The synthetic integration case exercises a refund helper and Git workflow. It does not expose a real HTTP endpoint, deduct earlier refunds or prove full golden-ticket completion. Actual API acceptance and the Tester team's reported golden run require separate artifacts identifying ticket, source revision, model mode, acceptance results and handoff.

The synthetic integration fixture disables Python bytecode and pytest cache writes so incidental test-runner files do not violate its deliberately narrow allowed paths. Existing test preservation remains asserted through the delivered patch and original-repository checks. Referencing an unchanged, out-of-scope file by exact name currently causes context clarification; the fixture states preservation without requesting that path.

## Definition of Ready

Before accepting a task for implementation/testing:

- Task has a ticket/task ID, clear acceptance criteria and required edge cases.
- Plan approval is recorded in trusted configuration; scope and dependency decisions are explicit.
- API repository baseline, task branch, schema version and tool commands are identified.
- Dependencies and synthetic test data are available; missing requirements are clarified.

The team's Definition of Done is in ../DEFINITION_OF_DONE.md. Passing a Builder stop/report test proves safe failure handling; the underlying feature is still not Done when its acceptance checks remain unresolved.

## Regression and release practice

Run lint, formatting and the complete default pytest suite after developer merges and before release. Developer unit/contract tests remain in the regression alongside QA acceptance cases. CI performs the default no-key run; explicitly authorized live runs are separate. Preserve pre-fix failures and compare the same cases after repairs. New cases changing the denominator must not be described as defect fixes.

After a code commit, record its full hash with results. If only documentation/evidence changes afterward, identify the tested code revision explicitly rather than implying new tests ran against a later commit. Archive earlier XML/CSV/metrics before overwriting. Never combine default-run skips with a separate live run to claim one completely executed suite.

For real API NP-101, obtain or run independent HTTP acceptance checks for partial refund, previous refunds, exactly remaining captured balance, exceeding it, and unchanged state on rejection. Follow the agreed contract for other invalid inputs. Synthetic helper assertions are not substitutes. Governance owns integrated NP-101–NP-103, approvals, red-team catch rate and system cost/latency evidence; Build QA records its own test/check metrics and integration evidence.

## Reproduce current evidence

From a clean checkout of the tested code, create/activate its environment and install `.[dev]`. Run `ruff check .`, `ruff format --check .`, then:

```sh
python -m pytest -q -o junit_family=xunit1 --junitxml=qa-results/all-tests.xml
python scripts/summarize_qa_results.py qa-results/all-tests.xml --out qa-results/full-suite
python -m pytest tests/acceptance/test_build_team_acceptance.py -v -rs -o junit_family=xunit1 --junitxml=qa-results/acceptance.xml
python scripts/summarize_qa_results.py qa-results/acceptance.xml --out qa-results
git rev-parse HEAD > qa-results/tested-commit.txt
```

Run the summary commands even if pytest fails, preserving genuine failures. The supplied acceptance.xml in the final audit is a filtered subset of one full run; running the commands above produces separately executed full and acceptance runs. A passing default run still skips two opt-in cases unless enabled. The separate pre-merge live result remains valid historical evidence; a post-merge live rerun needs authorized key/quota and must not silently reuse a cached model response.
