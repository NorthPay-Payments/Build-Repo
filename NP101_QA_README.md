# Run NP-101 without changing the shared repositories

Copy these contents into Build-Repo-QA-connected at the same relative paths. These are new QA files; they do not replace Builder source or Target-Repo files.

In PyCharm Terminal with the virtual environment active:

```sh
python -m pip install -e ".[dev,gemini]"
python scripts/run_np101_qa.py --live
```

Paste your Gemini key when prompted, then press Return. The model is already set to gemini-3.1-flash-lite. Do not send or commit the key.

The runner clones the real Target-Repo into a unique local folder, measures its missing refund behavior, gives the Builder an explicit local QA task and tests the resulting API over HTTP. It separately verifies the delivered Git bundle and patch. Nothing is pushed, merged or deployed.

Results are saved under Downloads/NorthPay-QA-Runs/np101/run-... outside your Build repository. Every run has a new ID and directory. Send the final PASS/FAIL output and run.json summary, without credentials. Keep the entire run folder until its evidence has been reviewed and archived.

The task includes explicit local choices for response codes/request body and a synthetic QA approval; it is not a claim of Planner/Governance approval. Detailed coverage, assumptions, limitations and evidence locations are in docs/testing/np101-real-api-test.md. The assistant validated the setup with a recorded control response, not a live Gemini call. Your --live run supplies that remaining evidence.

Do not run the independent check file directly from Build-Repo's root; it requires cwd to be the cloned Target-Repo and the runner handles that. It is intentionally not collected by normal Build pytest discovery. Do not upload this ZIP itself as code.
