# Updated observed acceptance results

Assistant-run verification against developer source commit `34d49e5e99a72acf8f342623830c92615fcf4740` and the updated acceptance suite: **16 passed, 4 failed, 2 skipped**, 22 instances; 80% executed-instance pass rate and 90.91% execution rate.

The four failures remain B04 unauthorized file before checks, B05 unauthorized dependency before checks, B08 empty patch and B08 inaccessible commit. New contract, failure-reporting and configured Ruff/pytest invocation checks pass.

Skipped: B09b real Gemini execution is not enabled; B13 requires the actual API baseline and endpoint-specific test assets. Neither is counted as passed. The old unconditional live placeholder has been replaced with executable opt-in automation. Real API acceptance still requires configuration and independent endpoint checks.

Current evidence is in `verification-update/`: XML, CSV, metrics JSON and source/test fingerprints. Older `local-results.xml`, `results/` and `reviewed-source-sha256.json`, if present in your checkout, are historical evidence from the earlier uploaded snapshot; do not attribute their results to this run.

Ruff check and formatting check pass on both changed Python files. These results do not establish a working live agent or successful real NP-101 implementation. The higher percentage reflects additional passing checks, not fixes to the four original defects. Rerun on your checkout before recording your own verification.
