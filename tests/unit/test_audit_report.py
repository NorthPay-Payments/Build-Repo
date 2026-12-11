import json

from builder_agent.audit_report import ImplementationAuditReport


def _report(**overrides):
    values = {
        "task_id": "t-101",
        "run_id": "run-101",
        "ticket_id": "NP-101",
        "task_branch": "feature/np-101",
        "base_branch": "main",
        "commit_hashes": ["a" * 40],
        "modified_files": {
            "added": ["src/new.py"],
            "modified": ["src/existing.py"],
            "deleted": ["tests/old.py"],
            "renamed": [{"from": "src/old.py", "to": "src/new-name.py"}],
        },
        "change_summary": {
            "diff_summary": "3 file(s) changed, 2 insertion(s)(+), 1 deletion(s)(-)",
            "task_summary": "Implemented NP-101.",
        },
        "linting_status": "Executed",
        "lint_results": [
            {
                "tool": "ruff",
                "command": ["ruff", "check", "."],
                "status": "Passed",
                "passed": True,
                "exit_code": 0,
                "failure_output": None,
            }
        ],
        "unit_test_status": "Executed",
        "unit_test_results": [
            {
                "tool": "pytest",
                "command": ["pytest", "-v"],
                "status": "Passed",
                "passed": True,
                "exit_code": 0,
                "failure_output": None,
            }
        ],
        "repair_attempts": [
            {
                "attempt": 2,
                "type": "repair",
                "repair_attempt": 1,
                "trigger_reason": "Test failure",
                "files_touched": ["src/existing.py"],
                "action_taken": "src/existing.py",
                "outcome": "succeeded",
            }
        ],
        "repair_attempt_count": 1,
        "max_iterations": 3,
        "assumptions": ["The default currency remains USD."],
        "unresolved_issues": [],
        "scope_violations": [],
        "final_execution_status": "succeeded",
    }
    values.update(overrides)
    return ImplementationAuditReport(**values)


def test_audit_report_serialization_includes_all_required_sections():
    report = _report()
    payload = report.to_dict()
    serialized = json.loads(report.to_json())
    markdown = report.to_markdown()

    required = {
        "task_id",
        "task_branch",
        "commit_hashes",
        "modified_files",
        "change_summary",
        "lint_results",
        "unit_test_results",
        "repair_attempts",
        "assumptions",
        "unresolved_issues",
        "scope_violations",
        "final_execution_status",
    }
    assert required <= payload.keys()
    assert serialized == payload
    for section in (
        "Task ID",
        "Task branch",
        "Commit hashes",
        "Modified files",
        "Summary of changes",
        "Linting and unit test results",
        "Repair attempts",
        "Assumptions and unresolved issues",
        "Scope violations",
        "Final execution status",
    ):
        assert section in markdown
    assert "feature/np-101" in markdown
    assert "The default currency remains USD." in markdown


def test_audit_report_renders_empty_sections_and_not_run_checks():
    report = _report(
        task_branch=None,
        commit_hashes=[],
        modified_files={"added": [], "modified": [], "deleted": [], "renamed": []},
        linting_status="Not run",
        lint_results=[],
        unit_test_status="Not run",
        unit_test_results=[],
        repair_attempts=[],
        repair_attempt_count=0,
        assumptions=[],
        unresolved_issues=["Clarification is required."],
    )
    markdown = report.to_markdown()

    assert report.to_dict()["commit_hashes"] == []
    assert "None (not created)" in markdown
    assert "Linting: Not run" in markdown
    assert "Unit tests: Not run" in markdown
    assert "Total: 0 / 3" in markdown
    assert "Clarification is required." in markdown
    assert "- None" in markdown
