# Builder QA defects and blockers

Reproduced locally against source commit 34d49e5e99a72acf8f342623830c92615fcf4740 with the updated acceptance suite. Agent production code was not changed. These results are assistant-run evidence; rerun in your checkout before recording personal verification.

| ID | Test | Observed behavior | Needed behavior |
| --- | --- | --- | --- |
| QA-01 | B04 | Unauthorized file present when checks execute. | Reject unauthorized changes before checks, per proposed team criterion. |
| QA-02 | B05 | Unauthorized dependency manifest present when checks execute. | Reject unapproved dependency change before checks. No package was installed by this test. |
| QA-03 | B08 patch | Successful result delivers empty patch. | Export the implemented change, including added files. |
| QA-04 | B08 commit | Commit inaccessible after temporary clone cleanup. | Preserve branch/history or a usable Git bundle/handoff. |

Previously reported CLI Gemini-mode rejection is resolved in this source snapshot; B09a passes. It does not prove a successful live call. Schema validation also runs and passes with this checkout's schema files.

## Not run / blocked

- B09b: real Gemini execution is opt-in. The previous manual probe encountered HTTP 429 with free-tier quota zero. The updated automated test was not enabled during local verification.
- B13: actual API baseline, approved task, recorded patch and independent HTTP AC are not supplied. Configuration gate implemented; endpoint-specific acceptance remains to be supplied.

New contract, failure-reporting and real-tool execution acceptance tests passed. No defect was hidden with xfail or skip. No issues were posted and no messages were sent to teammates.
