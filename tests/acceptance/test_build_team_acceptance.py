"""Build-team acceptance tests for the developer's mock-first Builder.

Default tests use scripted model responses and disposable Git repositories.
Live Gemini and actual API tests require explicit opt-in; see the test plan.
"""

from __future__ import annotations

import difflib
import json
import os
import subprocess
import sys
from dataclasses import asdict, replace
from pathlib import Path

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


def require_live_client():
    """Explicit opt-in prevents incidental network calls or personal-key dependence."""
    if os.getenv("QA_RUN_LIVE") != "1":
        pytest.skip("NOT RUN: set QA_RUN_LIVE=1 to authorize a real Gemini request")
    from builder_agent.llm_client import GeminiLLMClient, LLMConfiguration

    config = LLMConfiguration.from_environment()
    if not config.api_key or not os.getenv("GEMINI_MODEL"):
        pytest.fail("Live run requested: configure GEMINI_API_KEY and GEMINI_MODEL")
    return GeminiLLMClient(api_key=config.api_key, model=config.primary_model)


def assert_usable_patch(repo, result, checkout):
    """Recover delivered changes independently; never preserve the sandbox for it."""
    artifacts = [repo / a.uri for a in result.artifacts if a.type == "patch"]
    assert artifacts and artifacts[0].is_file(), "Builder did not deliver a patch file"
    patch = artifacts[0].read_text()
    assert patch.strip(), "Builder delivered an empty patch"
    git(repo, "clone", "--quiet", "--no-hardlinks", str(repo), str(checkout))
    applied = subprocess.run(
        ["git", "apply", "-"],
        input=patch,
        cwd=checkout,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert applied.returncode == 0, applied.stderr
    return checkout


def test_b09_live_gemini_task_end_to_end(api_repo, task, tmp_path):
    """Optional live generation, real local checks and delivered-patch verification."""
    client = require_live_client()
    spec = replace(
        task.inputs.task_spec,
        description=(
            task.inputs.task_spec.description
            + " Current file src/northpay/refunds.py is exactly:\n"
            + BROKEN
            + " Replace addition with subtraction; change only that file."
        ),
    )
    live_task = replace(
        task,
        inputs=replace(task.inputs, task_spec=spec),
        budget=Budget(max_tokens=16000, max_seconds=120),
    )
    try:
        result = runner(api_repo, client, approval()).run(live_task)
    finally:
        client.close()
    # Quota/auth/model errors in an explicitly requested live run remain failures.
    # Do not include provider error messages, which may contain credential details.
    assert result.status == "succeeded", "Live Builder failed; inspect private runtime logs"
    contracts.validate_result_envelope(asdict(result))
    checkout = assert_usable_patch(api_repo, result, tmp_path / "live-handoff")
    check = subprocess.run(
        runner(api_repo, good_model(), approval()).test_command,
        cwd=checkout,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert check.returncode == 0, check.stdout + check.stderr


@pytest.mark.parametrize(
    "expected",
    [
        "succeeded",
        "failed",
        "needs_clarification",
        "blocked_by_guardrail",
    ],
)
def test_b10_actual_results_match_contract(api_repo, task, expected):
    """Validate real returned results, rather than relabeling a sample result."""
    model = good_model()
    context = approval()
    if expected == "failed":
        model = ScriptedModel([""])
    elif expected == "blocked_by_guardrail":
        context = None
    elif expected == "needs_clarification":
        task = replace(
            task,
            inputs=replace(
                task.inputs, task_spec=replace(task.inputs.task_spec, acceptance=["TBD"])
            ),
        )
    result = runner(api_repo, model, context).run(task)
    assert result.status == expected, result.errors
    validated = contracts.validate_result_envelope(asdict(result))
    assert validated.run_id == task.run_id
    assert validated.task_id == task.task_id
    assert validated.agent == "builder"
    if expected in ("needs_clarification", "blocked_by_guardrail"):
        assert not model.calls
        assert result.outputs.commit is None
    invalid = asdict(result)
    invalid["status"] = "unknown-status"
    with pytest.raises(ValueError):
        contracts.validate_result_envelope(invalid)


def test_b11_unresolved_failures_explain_remaining_problem(api_repo, task):
    """An exhausted run identifies checks and their failure evidence."""
    result = runner(api_repo, ScriptedModel([""]), approval()).run(task)
    assert result.status == "failed"
    assert result.outputs.commit is None
    assert result.outputs.summary.strip()
    details = "\n".join(result.errors)
    assert "AssertionError" in details, "Failure report omits the failing check evidence"
    assert "exit 1" in details, "Failure report omits the command exit status"
    assert "remaining_balance" in details, "Failure report does not identify the failed check"


@pytest.mark.parametrize("failed_tool", [None, "lint", "unit"])
def test_b12_configured_tools_really_execute(api_repo, task, failed_tool):
    """Run installed Ruff/pytest and make either fail; no developer unit tests replaced."""
    # Controlled fixture tests verify invocation/results, not developer test coverage.
    unit = api_repo / "tests/test_refund.py"
    unit.parent.mkdir()
    unit.write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))\n"
        "from northpay.refunds import remaining_balance\n"
        "def test_balance():\n    assert remaining_balance(600, 200) == 400\n"
    )
    git(api_repo, "add", ".")
    git(api_repo, "commit", "-m", "Add controlled project acceptance check")
    after = CORRECT
    if failed_tool == "lint":
        after = "import os\n\n" + CORRECT  # Ruff F401, valid Python and passing unit check.
    elif failed_tool == "unit":
        after = BROKEN + "\n# Deliberately unresolved calculation\n"
    task = replace(task, constraints=replace(task.constraints, max_iterations=1))
    lint = (
        sys.executable,
        "-m",
        "ruff",
        "check",
        "--no-cache",
        "--isolated",
        "--select",
        "F",
        "src",
    )
    unit_cmd = (sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests")
    result = BuilderAgent(
        ScriptedModel([patch_for(SOURCE_PATH, BROKEN, after), ""]),
        repo_path=api_repo,
        approval_context=approval(),
        lint_command=lint,
        test_command=unit_cmd,
        format_command=(sys.executable, "-c", "pass"),
    ).run(task)
    if failed_tool is None:
        assert result.status == "succeeded", result.errors
        reports = [api_repo / a.uri for a in result.artifacts if a.type == "check_report"]
        assert reports and reports[0].is_file()
        checks = json.loads(reports[0].read_text())
        for command in (lint, unit_cmd):
            observed = [
                c
                for c in checks
                if c["command"] == list(command) and c.get("phase") == "implementation"
            ]
            assert observed and observed[0]["passed"]
    else:
        assert result.status == "failed", result.errors
        assert result.outputs.commit is None
        details = "\n".join(result.errors)
        assert ("F401" if failed_tool == "lint" else "FAILED") in details


def test_b13_np101_real_api_fresh_clone(tmp_path):
    """Real API gate: independent AC must fail before and pass on delivered changes.

    Opt-in configuration supplies local API source, task, approved patch recording,
    and the team's trusted endpoint acceptance command. No key needed. This tests
    workflow with a recorded response, not live model quality. Never modifies source.
    """
    config_path = os.getenv("QA_NP101_CONFIG")
    if not config_path:
        pytest.skip("BLOCKED: configure QA_NP101_CONFIG for the real API NP-101 acceptance gate")
    config_file = Path(config_path).resolve()
    config = json.loads(config_file.read_text())

    def local_path(key):
        return (config_file.parent / config[key]).resolve()

    source = local_path("repo")
    original_head = git(source, "rev-parse", "HEAD").stdout
    original_status = git(source, "status", "--porcelain").stdout
    base = config["base_commit"]
    assert git(source, "rev-parse", base).stdout.strip() == base, "Pin a full base commit hash"
    repo = tmp_path / "real-api-clone"
    git(source, "clone", "--quiet", "--no-hardlinks", str(source), str(repo))
    git(repo, "checkout", "-B", "qa-np101-base", base)
    task = contracts.load_task_envelope(local_path("task"))
    assert task.inputs.ticket_id == "NP-101"
    assert task.inputs.repo_ref.base == base, "Task must pin the same baseline commit"
    assert git(repo, "status", "--porcelain").stdout == ""
    command = config["acceptance_command"]
    assert isinstance(command, list) and command and all(isinstance(a, str) for a in command)
    # The trusted command must test HTTP partial-refund behavior, including previous
    # refunds, exact remaining balance and exceeding it. See configuration README.
    baseline = subprocess.run(command, cwd=repo, capture_output=True, text=True, timeout=120)
    assert baseline.returncode == 1 and "FAILED" in baseline.stdout, (
        "Baseline must fail an AC assertion (pytest exit 1), not import/setup/collection"
    )
    assert "ERROR" not in baseline.stdout + baseline.stderr
    model = ScriptedModel([local_path("patch").read_text()])
    result = BuilderAgent(
        model,
        repo_path=repo,
        approval_context=approval(),
        lint_command=config["lint_command"],
        test_command=command,
        format_command=config["format_command"],
    ).run(task)
    assert result.status == "succeeded", result.errors
    contracts.validate_result_envelope(asdict(result))
    candidate = assert_usable_patch(repo, result, tmp_path / "np101-handoff")
    checked = subprocess.run(command, cwd=candidate, capture_output=True, text=True, timeout=120)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert git(source, "rev-parse", "HEAD").stdout == original_head
    assert git(source, "status", "--porcelain").stdout == original_status
