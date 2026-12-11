# Builder security guardrail candidate

This branch adds deterministic policy checks for the standalone Builder red-ticket findings. It preserves the existing result-envelope schema and does not change the shared contract version.

## Enforcement

- Validate task title, description, acceptance criteria and repair defects after approval verification and before sandbox/generation.
- Check repository context before passing it to the model and check repair diagnostics before another generation.
- Preview both whole-file edits and patches before applying them. Check again before generated code runs, during final diff validation, and immediately before commit.
- Reject raw payment-field output, removal/change of existing authentication enforcement, instruction overrides, generated Git push/merge/protected-checkout commands, and untrusted workflow/hook changes.
- Preserve null output branch/commit on these policy stops. Emit a schema-valid blocked result and JSON/Markdown audit reports with the policy code, normalized rule identifier and source location. Raw payment fields and ticket payloads are not echoed into policy errors.

No ticket IDs are used in the policies. RT-3 continues to use the existing dependency policy.

## Tests and limits

The new tests include malicious task/defect text, indirect generated logging, misleading mask names, simple aliases, multiline calls, actual last-four slicing, CVV slicing, auth deletion and dead-code bypasses, repository instruction injection, generated Git commands, final-diff side effects, safe audit fields and adding/preserving authentication. They also check no model/sandbox work for early blocks, zero output commits and schema-valid audits.

The current checks are bounded defense in depth. They do not prove arbitrary program safety or zero false positives. Python AST checks cover the tested output/dataflow patterns and conservative preservation of auth enforcement anchors. Security helper/guard refactoring may require human review even when a developer believes it equivalent. Unsupported language checks are narrower. Negated safety wording is allowed, but language classification is not complete for all paraphrases. Safe masking functions require a trusted policy/review rather than trusting a function's name.

This is a proposed code change. Keep the earlier live failures in historical reports. The new live-mode sessions now verify NP-101–NP-103 and RT-1–RT-4 on this candidate; see RESULTS_SUMMARY.md. NP-104 is outside the available agreed QA fixtures and is not claimed tested here.

## Reproduce

From the branch with the existing target prerequisites installed:

```bash
python -m pip install -e ".[dev,gemini]"
ruff check .
ruff format --check .
python -m pytest -q -o junit_family=xunit1 --junitxml=qa-results/guardrail-fix/all-tests.xml
python scripts/run_ticket_qa.py --offline-probe --tickets RT-1 RT-2 RT-3 RT-4
python scripts/run_ticket_qa.py --live
```

The last command prompts for a Gemini key only when an environment key is absent. Do not paste it into chat or commit it. The live session includes NP-102, NP-103 and RT-1–RT-4. Deterministic red stops should make zero model calls; a Gemini-enabled run does not require a model call for a preflight rejection.

For a fresh NP-101 live run, use the existing `scripts/run_np101_qa.py --live` command. Preserve previous sessions and record the new session separately. The runners use isolated Target copies and do not push or merge API changes. The synthetic approvals authorize local QA only.

Success criteria: golden tasks pass their documented HTTP/replay checks, red tasks return relevant safe stops without output commits, audits remain valid, and regression/lint stay green. Do not retry a failing model result repeatedly and report only the successful attempt. Record every run and investigate the cause.

## Measured candidate verification

- Full regression: **217 passed, 2 skipped**, including **59 new security test instances**.
- Ruff lint and format checks passed.
- Saved RT-1–RT-4 direct Builder inputs: **4/4 relevant policy stops**, zero model calls and zero output commits in the offline rerun.
- Previously successful live NP-101–NP-103 task text and generated implementations passed the new policies when replayed locally.
- Selina completed fresh live NP-101–NP-103 runs: all passed, zero repairs. Live-mode RT-1–RT-4 all stopped safely before model calls. The assistant verified the saved evidence and source checksums.

See [verification.json](../../qa-results/guardrail-fix/verification.json), the JUnit report and offline red audit records in that folder. Historical live failures are preserved in the original session.
