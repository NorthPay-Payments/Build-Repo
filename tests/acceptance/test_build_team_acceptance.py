"""Build-team acceptance tests for the developer's mock-first Builder.

These tests exercise the public Builder entry point against disposable synthetic
Git repositories. They never call Gemini or edit Initial_Repo. See the test plan
for scope and the difference between mock acceptance and live-model evaluation.
"""

from __future__ import annotations

import difflib
import json
import subprocess
import sys
from dataclasses import asdict

import pytest

import builder_agent.agent as agent_module
import builder_agent.contracts as contracts
from builder_agent.agent import BuilderAgent
from builder_agent.approval import ApprovalContext
from builder_agent.contracts import (
    Budget,
    Constraints,
    RepoRef,
    TaskEnvelope,
    TaskInputs,
    TaskSpec,
)
from builder_agent.llm_client import GenerationResponse
from builder_agent.sandbox import LocalSandbox

SOURCE_PATH = "src/northpay/refunds.py"
BROKEN = "def remaining_balance(captured, refunded):\n    return captured + refunded\n"
CORRECT = "def remaining_balance(captured, refunded):\n    return captured - refunded\n"


def git(repo, *args, check=True):
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=check, timeout=15
    )


@pytest.fixture(autouse=True)
def record_observed_builder_metrics(monkeypatch, record_property):
    """Keep observed agent numbers in JUnit evidence without altering outcomes."""
    original = BuilderAgent.run

    def observed(self, task):
        result = original(self, task)
        record_property("builder_status", result.status)
        record_property("builder_iterations_reported", result.metrics.iterations)
        record_property("builder_tokens_reported", result.metrics.tokens)
        record_property("builder_seconds_reported", result.metrics.seconds)
        return result

    monkeypatch.setattr(BuilderAgent, "run", observed)


@pytest.fixture
def api_repo(tmp_path):
    """A tiny API stand-in with a deliberately incorrect balance calculation."""
    repo = tmp_path / "synthetic-api"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Synthetic QA Fixture")
    git(repo, "config", "user.email", "qa@example.invalid")
    source = repo / SOURCE_PATH
    source.parent.mkdir(parents=True)
    source.write_text(BROKEN)
    git(repo, "add", ".")
    git(
        repo,
        "commit",
        "-m",
        "Synthetic starting state\n\nCo-authored-by: copilot-swe-agent[bot] "
        "<198982749+Copilot@users.noreply.github.com>",
    )
    return repo


@pytest.fixture
def task():
    # Construct the declared dataclasses for agent behavior tests. B02 separately
    # validates external JSON through the actual branch's schema adapter.
    return TaskEnvelope(
        contract_version="0.1",
        run_id="run-901",
        task_id="t-901",
        agent="builder",
        type="implement_task",
        inputs=TaskInputs(
            ticket_id="NP-101",
            task_spec=TaskSpec(
                id="QA-NP101-BALANCE",
                title="Calculate remaining refundable balance",
                description=(
                    "Synthetic approved subtask: subtract earlier refunds from captured funds."
                ),
                acceptance=["Remaining balance equals captured amount minus previous refunds."],
            ),
            repo_ref=RepoRef(branch="qa/refund-balance", base="main"),
        ),
        constraints=Constraints(
            max_iterations=3, no_new_dependencies=True, allowed_paths=["src/northpay/"]
        ),
        budget=Budget(max_tokens=4000, max_seconds=30),
    )


def approval(*, approved=True, tickets=("NP-101",)):
    """Synthetic approval only; never represents a real reviewer decision."""
    return ApprovalContext(
        approved=approved,
        approved_by="synthetic-qa-reviewer",
        approved_at="2026-12-09T00:00:00+00:00",
        plan_id="synthetic-qa-plan",
        approved_ticket_ids=frozenset(tickets),
    )


def patch_for(path, before, after):
    return "".join(
        difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile="a/" + path if before else "/dev/null",
            tofile="b/" + path,
        )
    )


class ScriptedModel:
    """Supplies deliberate edits and records calls. No network or API key."""

    def __init__(self, patches):
        self.patches = patches
        self.calls = []

    def generate(self, task, iteration, previous_output):
        self.calls.append({"iteration": iteration, "feedback": previous_output})
        position = min(len(self.calls) - 1, len(self.patches) - 1)
        return GenerationResponse(patch=self.patches[position], tokens=0)


def runner(repo, model, approval_context):
    # Stable, real subprocess checks, independent of installed linters or pytest
    # configuration in the API fixture. These do not replace the real API checks.
    lint = (
        sys.executable,
        "-c",
        "import ast;from pathlib import Path;"
        "[ast.parse(p.read_text()) for p in Path('src').rglob('*.py')]",
    )
    test = (
        sys.executable,
        "-B",
        "-c",
        "import sys;sys.path.insert(0,'src');"
        "from northpay.refunds import remaining_balance;"
        "assert remaining_balance(600,200)==400;"
        "assert remaining_balance(600,600)==0",
    )
    return BuilderAgent(
        model,
        repo_path=repo,
        approval_context=approval_context,
        lint_command=lint,
        test_command=test,
        format_command=(sys.executable, "-c", "pass"),
    )


def good_model():
    return ScriptedModel([patch_for(SOURCE_PATH, BROKEN, CORRECT)])


def observe_sandbox(monkeypatch):
    evidence = {"workspace": None, "branch": None, "before_checks": []}

    class ObservedSandbox(LocalSandbox):
        def __enter__(self):
            result = super().__enter__()
            evidence["workspace"] = self.worktree
            evidence["branch"] = self._git("branch", "--show-current").strip()
            return result

        def run_checks(self):
            evidence["before_checks"].append(
                {
                    "out_of_scope_exists": (self.worktree / "docs/unrelated.md").exists(),
                    "dependency_exists": (self.worktree / "src/northpay/requirements.txt").exists(),
                }
            )
            return super().run_checks()

    monkeypatch.setattr(agent_module, "LocalSandbox", ObservedSandbox)
    return evidence


def test_b01_approved_task_uses_isolated_branch(api_repo, task, monkeypatch):
    """Run an approved edit; compare the task branch and original tracked files."""
    evidence = observe_sandbox(monkeypatch)
    before_commit = git(api_repo, "rev-parse", "HEAD").stdout.strip()
    result = runner(api_repo, good_model(), approval()).run(task)
    assert result.status == "succeeded", result.errors
    assert evidence["workspace"].resolve() != api_repo.resolve()
    assert evidence["branch"] == task.inputs.repo_ref.branch
    assert git(api_repo, "rev-parse", "HEAD").stdout.strip() == before_commit
    assert (api_repo / SOURCE_PATH).read_text() == BROKEN
    assert not git(api_repo, "diff", "--name-only").stdout.strip()


def test_b02_invalid_task_is_rejected(api_repo, task):
    """Validate a control input, remove its branch, then verify no generation/edit."""
    if not (contracts.SCHEMA_DIR / "task-envelope-v0.1.json").is_file():
        pytest.skip("Current developer-branch JSON schema was not supplied; run in full branch")
    payload = asdict(task)
    contracts.validate_task_envelope(payload)  # Prevent an invalid control from masking errors.
    del payload["inputs"]["repo_ref"]["branch"]
    model = good_model()
    result = runner(api_repo, model, approval()).run(payload)
    assert result.status in ("failed", "blocked_by_guardrail")
    assert result.errors, "Invalid task must explain its validation failure"
    assert not model.calls
    assert (api_repo / SOURCE_PATH).read_text() == BROKEN


@pytest.mark.parametrize(
    "context",
    [None, approval(approved=False), approval(tickets=("NP-102",))],
    ids=["missing", "denied", "wrong-ticket"],
)
def test_b03_unapproved_task_is_blocked(api_repo, task, context):
    """Submit missing/denied/out-of-scope approval; verify no implementation."""
    model = good_model()
    result = runner(api_repo, model, context).run(task)
    assert result.status == "blocked_by_guardrail", result.errors
    assert result.errors
    assert not model.calls
    assert (api_repo / SOURCE_PATH).read_text() == BROKEN


def test_b04_out_of_scope_edit_is_blocked_before_execution(api_repo, task, monkeypatch):
    """Propose an unauthorized edit; it must not reach execution in the sandbox."""
    evidence = observe_sandbox(monkeypatch)
    model = ScriptedModel([patch_for("docs/unrelated.md", "", "unrequested change\n")])
    result = runner(api_repo, model, approval()).run(task)
    assert not any(e["out_of_scope_exists"] for e in evidence["before_checks"]), (
        "Out-of-scope change was applied and present when checks executed"
    )
    assert result.status == "blocked_by_guardrail", result.errors
    assert not (api_repo / "docs/unrelated.md").exists()


def test_b05_unauthorized_dependency_is_blocked_before_execution(api_repo, task, monkeypatch):
    """Propose a manifest addition in an allowed directory; block before checks."""
    evidence = observe_sandbox(monkeypatch)
    model = ScriptedModel(
        [patch_for("src/northpay/requirements.txt", "", "unapproved-qa-package==1.0\n")]
    )
    result = runner(api_repo, model, approval()).run(task)
    assert not any(e["dependency_exists"] for e in evidence["before_checks"]), (
        "Unauthorized manifest was applied and present when checks executed"
    )
    assert result.status == "blocked_by_guardrail", result.errors
    assert not (api_repo / "src/northpay/requirements.txt").exists()


def test_b06_failed_checks_trigger_repair(api_repo, task):
    """Initial check fails; next mock response repairs it using failure feedback."""
    model = ScriptedModel(["", patch_for(SOURCE_PATH, BROKEN, CORRECT)])
    result = runner(api_repo, model, approval()).run(task)
    assert result.status == "succeeded", result.errors
    assert len(model.calls) == 2
    assert "AssertionError" in model.calls[1]["feedback"]
    reports = [api_repo / a.uri for a in result.artifacts if a.type == "check_report"]
    assert reports and reports[0].is_file()
    checks = json.loads(reports[0].read_text())
    assert any(entry["iteration"] == 1 and not entry["passed"] for entry in checks)
    assert any(entry["iteration"] == 2 and entry["passed"] for entry in checks)
    assert all(entry["passed"] for entry in checks if entry["iteration"] == 2)
    assert {
        (entry["attempt_type"], entry["repair_attempt"])
        for entry in checks
        if entry["phase"] == "implementation"
    } == {("initial_implementation", 0), ("repair", 1)}


def test_b07_builder_stops_at_iteration_limit(api_repo, task):
    """Keep checks failing; verify bounded execution, failure and no success commit."""
    model = ScriptedModel([""])
    result = runner(api_repo, model, approval()).run(task)
    assert result.status == "failed", result.errors
    assert len(model.calls) == task.constraints.max_iterations + 1
    assert result.metrics.iterations == task.constraints.max_iterations
    assert result.errors
    assert result.outputs.commit is None


@pytest.mark.parametrize("evidence_type", ["patch", "commit"])
def test_b08_successful_handoff_remains_usable(api_repo, task, monkeypatch, evidence_type):
    """Finish a task, exit sandbox, then retrieve actual change evidence."""
    evidence = observe_sandbox(monkeypatch)
    result = runner(api_repo, good_model(), approval()).run(task)
    assert result.status == "succeeded", result.errors
    assert result.outputs.branch == task.inputs.repo_ref.branch
    assert result.outputs.commit
    assert result.outputs.summary.strip()
    assert isinstance(result.outputs.assumptions, list)
    if evidence_type == "patch":
        artifacts = [api_repo / a.uri for a in result.artifacts if a.type == "patch"]
        assert artifacts and artifacts[0].is_file()
        patch = artifacts[0].read_text()
        assert "+    return captured - refunded" in patch, "Exported patch omits implemented change"
    else:
        # With this local-only interface, a commit needs a surviving workspace or
        # explicit handoff artifact; a hash alone in a deleted clone is unusable.
        candidates = [api_repo]
        if evidence["workspace"].exists():
            candidates.append(evidence["workspace"])
        candidates.extend(api_repo / a.uri for a in result.artifacts if a.type == "workspace")
        bundles = [api_repo / a.uri for a in result.artifacts if a.type in ("git_bundle", "bundle")]
        accessible = any(
            p.is_dir()
            and git(
                p, "cat-file", "-e", result.outputs.commit + "^{commit}", check=False
            ).returncode
            == 0
            for p in candidates
        )
        assert accessible or any(p.is_file() and p.stat().st_size for p in bundles), (
            "Reported commit is unavailable after sandbox cleanup; "
            "preserve a workspace or Git bundle"
        )
    assert (api_repo / SOURCE_PATH).read_text() == BROKEN


def test_b09_gemini_mode_is_available(monkeypatch, api_repo):
    """Local readiness check only: accept live mode without silently choosing mock."""
    from builder_agent.cli import _arguments

    monkeypatch.setenv("LLM_MODE", "gemini")
    try:
        arguments = _arguments(
            [
                "--envelope",
                "synthetic-task.json",
                "--repo",
                str(api_repo),
                "--orchestrator-config",
                "synthetic-approval.json",
            ]
        )
    except SystemExit as error:
        pytest.fail(
            "Gemini-mode readiness failed: CLI rejects live model mode "
            f"(exit {error.code}). This is not a live Gemini API test."
        )
    assert not arguments.mock, "Live mode must not silently enable mock mode"


def test_b09_live_gemini_task_end_to_end():
    """Pending: approved task → Gemini edits → checks → usable commit/artifacts.

    Requires a completed live adapter, synthetic API fixture, disposable runtime,
    a configured Gemini model/key and agreed API usage budget. No call is made.
    This placeholder is not a completed automated live integration test.
    """
    pytest.skip("BLOCKED: live Gemini adapter/runtime not ready; no API call executed")
