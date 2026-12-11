# Verified local results after QA/CI fixes

Full suite: **158 passed, 0 failed, 2 skipped**, 160 instances. Acceptance subset: **20 passed, 0 failed, 2 skipped**, 22 instances. Contract: 14 passed. Integration: 3 passed. Unit: 121 passed.

Ruff lint and formatting checks pass. The four changed production Python modules are formatting-only; AST comparison against the base revision confirmed unchanged structure. Test/fixture wiring is corrected, and the expanded acceptance checks are restored while retaining the current baseline-history and exact repair-count assertions.

The valid zero-repair fixture uses an integer max_seconds=120. There is no separate decimal negative fixture/test in this update, as requested. Existing unrelated negative validation tests remain.

Evidence: qa-results/all-tests.xml and full-suite/ contain full-suite evidence; acceptance.xml, metrics.json and test-results.csv contain acceptance-only evidence. Do not mix those denominators. tested-commit.txt identifies the base Git commit, not a new published revision. provenance.json and reviewed-source-sha256.json identify the tested working-tree snapshot with these fixes applied. After committing, rerun locally and update the tested commit and evidence.

Skipped: live Gemini is explicitly opt-in; the actual API NP-101 gate needs its project-specific configuration and independent HTTP acceptance assets. Neither is counted as passed. These local results do not establish live model quality or real end-to-end ticket success.

The Tester team's reported golden-ticket run is separate evidence. Obtain its ticket ID, tested source commit, mock/live mode, acceptance output and handoff artifact before incorporating it. Governance's NP-101–NP-103 results and system-level metrics must be added separately when confirmed.

Verification was performed by the assistant on the local reviewed checkout. GitHub CI and the full-history Gitleaks job have not been rerun by this update. Older docs/testing/local-results.xml, results/, and verification-update/ entries are historical snapshots; this summary supersedes their counts.
