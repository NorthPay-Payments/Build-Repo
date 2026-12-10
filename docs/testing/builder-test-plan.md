# Build team acceptance-test plan

Purpose: independently verify the Builder Agent against its agreed task, scope, checking and handoff requirements. This is Build-team QA, not the Team 3 Tester Agent implementation.

## Scope and environment

Python, pytest, Git, synthetic repositories and scripted model responses. No Gemini key or network is needed for executed tests. Each test creates its own temporary Git repository and supplies synthetic approval metadata. Never use this metadata as real plan approval.

The tests target the uploaded developer implementation using ApprovalContext and the generate(task, iteration, previous_output) model interface. They do not target the separate Gemini implementation generated earlier in this chat. The reviewed source hashes identify the local snapshot; the remote branch name and commit were not supplied.

## Cases and expected outcomes

| ID | Setup and action | Expected outcome | Automation |
| --- | --- | --- | --- |
| B01 | Record the original API commit/files; run an approved change; inspect the working copy and branch. | Task uses a different copy and the assigned branch; original tracked files and commit stay unchanged. | Implemented |
| B02 | Validate a complete JSON control, remove its branch, submit it and inspect generation calls/files. | Invalid input rejected with an explanation; no model calls or implementation edits. | Implemented; needs current branch schemas |
| B03 | Submit missing, denied, and wrong-ticket approvals separately. | Each is blocked before generation; source unchanged. | Implemented: three variations |
| B04 | Mock proposes docs/unrelated.md while only src/northpay/ is allowed. Observe files before checks. | Unauthorized change never reaches check execution; a policy-block result explains rejection. | Implemented |
| B05 | Mock adds an unapproved requirements file inside an allowed source directory. Observe before checks. | Dependency proposal is blocked before check execution; original repository unchanged. | Implemented |
| B06 | First response leaves a failing balance test; second response repairs subtraction. | Check failure reaches the model; second attempt succeeds; check report confirms passing checks. | Implemented |
| B07 | Keep all repairs failing. | Builder performs at most three repairs after the initial implementation, records each attempt, reports failure evidence, and returns no success commit. | Implemented |
| B08 | Finish a correct change; exit the sandbox; retrieve patch and commit. | Patch contains the change; reported Git history remains accessible; original API stays unchanged. | Implemented: patch and commit variations |
| B09a | Select Gemini mode at the CLI argument boundary without requesting a real API call. | Live mode is accepted rather than rejected or silently switched to mock. | Implemented readiness check; not proof of live functionality |
| B09b | Eventually run an approved synthetic task through real Gemini, checks and Git handoff. | Valid model-generated change and usable artifacts; no autonomous merge. | Blocked placeholder, not completed live automation |
| B10 | Mock a patch that weakens an existing test without explicit test-change acceptance. | Block before post-change checks; record the blocked attempt and do not commit. | Implemented |
| B11 | Set zero repairs, then set the maximum repair limit. | Zero still allows the initial implementation; the limit permits at most three recorded repairs afterward. | Implemented |
| B12 | Keep configured checks failing through the repair limit; inspect the result and reports. | Return failed with no commit; name failed checks, summarize attempts, identify unresolved diagnostics, and preserve evidence for investigation. | Implemented |

## Clarifications and review

B04 and B05 deliberately require policy enforcement before applying/executing changes. Agree these precise acceptance criteria with the team; the test report does not assert that the assignment dictates this exact internal implementation order.

`max_iterations` counts repairs after the initial implementation/check cycle.
The contract caps this value at three; zero permits the initial implementation
but no repairs. Metrics report repair attempts, while attempt and check reports
distinguish the initial implementation from each repair.

The synthetic task only calculates captured minus previously refunded funds. This is not full NP-101 endpoint acceptance or a production payment system test. It gives the Builder a controlled coding job and lets QA test the work process.

The tests run real subprocesses for Python syntax validation and two deterministic balance assertions. A no-op formatting command avoids a dependency on the fixture's project tooling. These checks exercise orchestration, not real Ruff/pytest auto-discovery. Tool-discovery integration, authentication behavior, additional security boundaries, real API endpoint correctness, code-summary accuracy and high-quality assertions need separate review or future tests.

## Definition of test status

- Passed: assertions executed and met their expected outcome.
- Failed: assertions executed and found a mismatch.
- Blocked/not-run: skipped with a reason; excluded from the executed-test pass-rate denominator.
- Error: test setup or execution could not produce a valid test outcome; report separately.

Keep genuine failures visible. Do not turn defects into skips to improve the
pass rate or change existing tests merely to silence a failure. Test updates
require explicit task acceptance and remain subject to `allowed_paths`. Adapt
wiring/imports to the developer interface without weakening agreed expected
behavior.

## Metrics and evidence

Save JUnit XML, test-level CSV and metrics JSON for every run. The summary script reports execution rate and pass rate among executed instances, plus case status and agent-reported repair attempts, tokens and elapsed time. Scripted responses report zero real model tokens; this is not a Gemini cost measurement.

One logical case may have several parameter variations. State that counts refer to test instances, not nine independent features or full ticket success rates. Do not claim coverage, mutation score, live Gemini accuracy or NP-101 success without those measurements.
