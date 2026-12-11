# Apply the QA and CI fixes

These files are based on main commit d8bdeacf2ef606486be23719b8ac6a2c4a11e73a. They have not been pushed. Apply on a QA branch; do not overwrite newer teammate changes without reviewing the diff.

1. Back up or commit your local work and sync the repository.
2. Copy the contents of this package into the repository at the same relative paths. Merge folders and replace matching files; do not replace entire folders.
3. Review git diff. Four production files have formatting-only changes, verified through AST comparison. Functional edits are in tests/fixtures and QA tooling; the agent runtime logic is unchanged.
4. With the correct virtual environment active, run:

```sh
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
python -m pytest -q -o junit_family=xunit1 --junitxml=qa-results/all-tests.xml
python -m pytest tests/acceptance/test_build_team_acceptance.py -v -rs -o junit_family=xunit1 --junitxml=qa-results/acceptance.xml
python scripts/summarize_qa_results.py qa-results/acceptance.xml --out qa-results
```

Archive old results first. Run the summary even when pytest fails. The package includes assistant-run evidence; rerun before recording personal verification. The base commit plus supplied file hashes identifies the tested working tree. Once committed, rerun against your exact commit and update provenance accordingly.

Expected local snapshot: full suite 158 passed, 2 skipped; acceptance 20 passed, 2 skipped. Skips are live Gemini opt-in and actual API NP-101 setup. No decimal negative fixture or test is included. Existing unrelated negative tests are retained. No key is needed for the default suite.

The team's golden-ticket and Governance reports are separate evidence; do not claim this package independently verified them. GitHub CI reruns only after commit/push. Full-history Gitleaks is not verified locally.

Includes current metrics, test plan, defect report, hashes, XML/CSV evidence and README guidance. Project plan/sprint artifacts, the full AI-assisted development report, resume pack, demo video and confidential peer evaluations remain team-wide deliverables, outside these code fixes.
