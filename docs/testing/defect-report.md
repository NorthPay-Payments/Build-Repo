# Reproduced defects and unfinished functionality

Local source: uploaded developer files, identified in reviewed-source-sha256.json. No remote branch commit was provided. Test assertions and local execution provide the evidence below; the developer source was not modified.

| ID | Evidence | Actual behavior | Expected behavior / proposed fix |
| --- | --- | --- | --- |
| QA-01 | B04 | Out-of-scope file exists when checks run. When checks fail, the policy validation inside the all-checks-passed block is never reached. | Validate a proposed patch before applying or executing it, and recheck final scope. Agree the before-execution acceptance criterion with the team. |
| QA-02 | B05 | Unauthorized dependency manifest exists when checks run; failed checks bypass the final dependency policy block. | Reject unauthorized dependency proposals before executing changed code. This test does not install a package. |
| QA-03 | B08 patch | Reported success has an empty patch artifact. | Export actual staged/worktree changes or export after committing; include added files. agent.run exports before commit while export_patch compares base...HEAD. |
| QA-04 | B08 commit | Returned commit has no surviving local workspace or bundle after cleanup. | Preserve an accessible branch/commit, or provide a portable Git bundle and agreed handoff location. A hash alone is insufficient. |
| QA-05 | B09a | CLI rejects LLM_MODE=gemini with 'Live model clients are not configured'. | Implement Gemini client and CLI selection. This is a missing-feature/readiness failure, not a failed live API request. |

## Blockers rather than reproduced agent defects

- B02: the current developer-branch JSON schemas were not included in the new upload. The test automatically runs when its schema file is present; it first validates a complete control input so an outdated schema cannot create a false positive.
- B09b: actual live Gemini integration, credentials, an agreed model, disposable execution environment and approved request budget are not ready. The test is explicitly a skipped placeholder, not finished live automation.

## Not yet an issue filed by the user

These findings have not been posted to GitHub or sent to teammates. Review their expected behavior and reproduce the tests in the full developer branch before filing or presenting them as your own verified results.
