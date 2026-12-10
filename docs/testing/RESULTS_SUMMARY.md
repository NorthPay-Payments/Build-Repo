# Observed local acceptance results

Against the uploaded developer Python snapshot: **6 passed, 5 failed, 2 blocked/not-run** out of 13 test instances.

Pass rate among executed instances: **54.55%**. Execution rate: **84.62%**. These are acceptance-test metrics, not live Gemini accuracy or end-to-end ticket success.

Failures: B04 unauthorized file reaches checks; B05 unauthorized manifest reaches checks; B08 empty patch; B08 inaccessible commit; B09a Gemini mode rejected.

Blocked: B02 needs current developer schemas; B09b live Gemini workflow is not implemented.

The XML and CSV contain observed agent statuses, iteration counts, zero mock token usage and elapsed time. This local run was executed by the assistant; reproduce it in the full branch before recording personal verification.
