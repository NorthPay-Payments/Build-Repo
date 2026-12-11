"""Isolated real Target-Repo NP-101 QA. No push, merge, or remote write.

Default: prepare and measure the missing feature. --live explicitly calls Gemini.
--recorded-patch verifies harness/Builder orchestration with a reviewed response;
it is never labeled live model success. Each invocation creates a new run folder.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

TARGET = "https://github.com/NorthPay-Payments/Target-Repo.git"
BASE = "5ab3bdd8569751e7fdd7a4d26365cf36f73460a3"
MODEL = "gemini-3.1-flash-lite"


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def command(args, cwd, *, timeout=120, env=None):
    return subprocess.run(
        args,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
        timeout=timeout,
        env=env,
    )


def git(repo, *args):
    result = command(["git", *args], repo)
    if result.returncode:
        raise RuntimeError("Git operation failed: " + result.stderr.strip())
    return result.stdout.strip()


def check_environment():
    # Keep API keys and unrelated user credentials out of target check processes.
    return {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "LANG", "LC_ALL", "SYSTEMROOT", "WINDIR", "TMPDIR"}
    }


def verify(repo, checks, destination):
    result = command(checks, repo, timeout=120, env=check_environment())
    destination.write_text(result.stdout + result.stderr, encoding="utf-8")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--live", action="store_true")
    modes.add_argument("--recorded-patch", type=Path)
    parser.add_argument("--target-repo", default=TARGET)
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--output-dir", type=Path)
    options = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    check_file = root / "tests/qa_target/np101_http_checks.py"
    if not check_file.is_file():
        parser.error("Copy tests/qa_target/np101_http_checks.py into the Build repository too")
    if not re.fullmatch(r"[0-9a-f]{40}", options.base):
        parser.error("--base must be a full pinned Git commit hash")
    run_id = (
        "run-" + datetime.now(UTC).strftime("%Y%m%d%H%M%S") + str(uuid.uuid4().int % 10**8).zfill(8)
    )
    output_root = (
        options.output_dir.resolve()
        if options.output_dir
        else Path.home() / "Downloads/NorthPay-QA-Runs/np101"
    )
    run = output_root / run_id
    run.mkdir(parents=True, exist_ok=False)
    mode = (
        "live"
        if options.live
        else "recorded-response"
        if options.recorded_patch
        else "prepare-only"
    )
    info = {
        "run_id": run_id,
        "mode": mode,
        "target_source": options.target_repo,
        "api_base_commit": options.base,
        "model": options.model if options.live else None,
        "scope": "Real Target-Repo HTTP NP-101 under a local QA task, not "
        "integrated system approval",
        "shared_repositories_modified": False,
        "final_status": "incomplete",
        "acceptance_sha256": hashlib.sha256(check_file.read_bytes()).hexdigest(),
    }
    save(run / "run.json", info)
    print("Run folder:", run, flush=True)
    key = ""
    client = None
    try:
        import builder_agent
        from builder_agent.agent import BuilderAgent
        from builder_agent.approval import ApprovalContext
        from builder_agent.contracts import (
            validate_result_envelope,
            validate_task_envelope,
        )
        from builder_agent.llm_client import GeminiLLMClient, GenerationResponse

        builder_root = Path(builder_agent.__file__).resolve().parents[2]
        info["builder_commit"] = git(builder_root, "rev-parse", "HEAD")
        source_files = sorted((builder_root / "src/builder_agent").glob("*.py"))
        info["builder_source_sha256"] = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files
        }
        repo = run / "target"
        git(run, "clone", "--quiet", "--no-hardlinks", options.target_repo, str(repo))
        git(repo, "checkout", "--quiet", "--detach", options.base)
        git(repo, "remote", "remove", "origin")
        assert git(repo, "rev-parse", "HEAD") == options.base
        assert not git(repo, "status", "--porcelain")
        info["api_base_app_sha256"] = hashlib.sha256((repo / "app.py").read_bytes()).hexdigest()
        checks = [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            str(check_file),
            "tests",
        ]
        lint = [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--isolated",
            "--no-cache",
            "--select",
            "F",
            "app.py",
        ]
        # Target has no configured formatter. Explicitly record N/A rather than
        # claiming a real formatter was used or changing its tool configuration.
        formatting = [
            sys.executable,
            "-c",
            "print('Formatter: N/A; target has no formatter configuration')",
        ]
        existing = verify(
            repo,
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
            run / "existing-baseline.txt",
        )
        if existing.returncode:
            raise RuntimeError(
                "Existing Target-Repo baseline tests fail; see existing-baseline.txt"
            )
        baseline = verify(repo, checks, run / "np101-baseline.txt")
        info["baseline_exit_code"] = baseline.returncode
        info["existing_baseline_passed"] = True
        if (
            baseline.returncode != 1
            or "FAILED" not in baseline.stdout
            or "ERROR" in baseline.stdout
        ):
            raise RuntimeError(
                "Expected baseline HTTP AC assertion failures; inspect np101-baseline.txt"
            )
        spec = {
            "contract_version": "0.1",
            "run_id": run_id,
            "task_id": "t-101",
            "agent": "builder",
            "type": "implement_task",
            "inputs": {
                "ticket_id": "NP-101",
                "task_spec": {
                    "id": "QA-NP101-HTTP",
                    "title": "Add partial refund HTTP endpoint",
                    "description": (
                        "Implement POST /payments/{id}/refunds in app.py in the "
                        "existing standard-library "
                        "PaymentHandler API. Request JSON is {amount: number}. "
                        "Keep existing create, GET and "
                        "capture behavior. Only app.py may change; existing tests"
                        " must remain unchanged. "
                        "Record successful refunds per captured payment and "
                        "enforce cumulative captured "
                        "balance, including fractional money. No dependencies or "
                        "other endpoints are needed. "
                        "The next acceptance criteria are explicit local QA "
                        "assumptions, not a claim that "
                        "the Planner or Governance approved this task."
                    ),
                    "acceptance": [
                        "Successful positive partial or exact remaining-balance "
                        "refund returns JSON and HTTP 201.",
                        "Refund exceeds captured amount minus successful earlier "
                        "refunds: HTTP 422, with no state change.",
                        "Refund of unknown payment returns 404; uncaptured payment returns 409.",
                        "Zero, negative, boolean, string, null and non-finite "
                        "amounts return 400 with no state change.",
                        "Capture 0.30; refund 0.10 then 0.20 succeeds; any "
                        "further positive refund is rejected.",
                        "Preserve existing payment behavior and test assertions; "
                        "implement only app.py.",
                    ],
                },
                "repo_ref": {"branch": "qa/np101-" + run_id[4:], "base": options.base},
            },
            "constraints": {
                "max_iterations": 3,
                "no_new_dependencies": True,
                "allowed_paths": ["app.py"],
            },
            "budget": {"max_tokens": 30000, "max_seconds": 240},
        }
        task = validate_task_envelope(spec)
        save(run / "task.json", spec)
        approved_at = datetime.now(UTC).isoformat()
        approval_data = {
            "human_plan_approval": {
                "approved": True,
                "approved_by": "local-qa-test-harness-synthetic-approval",
                "approved_at": approved_at,
                "plan_id": "isolated-qa-np101",
                "approved_ticket_ids": ["NP-101"],
            },
            "approved_dependencies": [],
        }
        save(run / "test-approval.json", approval_data)
        info["approval_scope"] = (
            "Synthetic fixture authorizing local QA only; not Governance Gate 1 or merge approval"
        )
        info["checks"] = {
            "lint": lint,
            "test": checks,
            "format": "N/A: no target formatter configured",
        }
        if mode == "prepare-only":
            info["final_status"] = "prepared-baseline-feature-missing"
            print(
                "Prepared. Existing API tests pass; NP-101 HTTP checks "
                "correctly fail on the starter."
            )
            print("No model was called. Use --live to exercise Gemini.")
            return 0
        if options.live:
            key = (os.getenv("GEMINI_API_KEY") or os.getenv("LLM_API_KEY") or "").strip()
            if not key:
                key = getpass.getpass("Gemini API key (hidden): ").strip()
            if not key:
                raise RuntimeError("A Gemini key is required for an explicitly requested live run")
            client = GeminiLLMClient(api_key=key, model=options.model)
        else:
            patch = options.recorded_patch.resolve().read_text(encoding="utf-8")

            class RecordedResponse:
                def generate(self, task, iteration, previous_output):
                    return GenerationResponse(patch=patch if iteration == 1 else "", tokens=0)

            client = RecordedResponse()
        result = BuilderAgent(
            client,
            repo_path=repo,
            approval_context=ApprovalContext(
                approved=True,
                approved_by=approval_data["human_plan_approval"]["approved_by"],
                approved_at=approved_at,
                plan_id="isolated-qa-np101",
                approved_ticket_ids=frozenset({"NP-101"}),
            ),
            lint_command=lint,
            test_command=checks,
            format_command=formatting,
        ).run(task)
        payload = asdict(result)
        validate_result_envelope(payload)
        # Do not persist a provider error that echoes the actual credential.
        text = json.dumps(payload, indent=2)
        if key:
            text = text.replace(key, "[REDACTED]")
        (run / "result.json").write_text(text + "\n", encoding="utf-8")
        info["builder_status"] = result.status
        info["builder_metrics"] = asdict(result.metrics)
        if result.status != "succeeded":
            raise RuntimeError(
                "Builder did not succeed; inspect result.json and its audit artifacts"
            )
        if hashlib.sha256(check_file.read_bytes()).hexdigest() != info["acceptance_sha256"]:
            raise RuntimeError("Independent checks changed during execution")
        assert git(repo, "rev-parse", "HEAD") == options.base
        assert not git(repo, "diff", "--name-only")
        artifacts = {a.type: repo / a.uri for a in result.artifacts}
        bundle = artifacts.get("git_bundle")
        patch_path = artifacts.get("patch")
        if not bundle or not bundle.is_file() or not patch_path or not patch_path.is_file():
            raise RuntimeError("Usable patch and Git bundle are required")
        git(repo, "bundle", "verify", str(bundle))
        delivered = run / "delivered-bundle"
        git(
            run,
            "clone",
            "--quiet",
            "--branch",
            task.inputs.repo_ref.branch,
            str(bundle),
            str(delivered),
        )
        git(delivered, "remote", "remove", "origin")
        assert git(delivered, "rev-parse", "HEAD") == result.outputs.commit
        assert git(delivered, "diff", "--name-only", options.base, "HEAD") == "app.py"
        final_checks = verify(
            delivered,
            checks + ["--junitxml=" + str(run / "http-acceptance.xml")],
            run / "np101-delivered.txt",
        )
        if final_checks.returncode:
            raise RuntimeError("Independent checks on delivered bundle failed")
        replay = run / "delivered-patch"
        git(run, "clone", "--quiet", "--no-hardlinks", str(repo), str(replay))
        git(replay, "checkout", "--quiet", "--detach", options.base)
        git(replay, "remote", "remove", "origin")
        git(replay, "apply", "--check", str(patch_path))
        git(replay, "apply", str(patch_path))
        replay_checks = verify(replay, checks, run / "np101-patch-replay.txt")
        if replay_checks.returncode:
            raise RuntimeError("Independent checks on exported patch failed")
        xml_cases = list(ET.parse(run / "http-acceptance.xml").iter("testcase"))
        info["http_and_existing_tests"] = {
            "total": len(xml_cases),
            "passed": sum(
                not any(c.find(t) is not None for t in ("failure", "error", "skipped"))
                for c in xml_cases
            ),
            "failed": sum(c.find("failure") is not None for c in xml_cases),
            "errors": sum(c.find("error") is not None for c in xml_cases),
            "skipped": sum(c.find("skipped") is not None for c in xml_cases),
        }
        info["final_status"] = "passed"
        info["delivered_commit"] = result.outputs.commit
        info["bundle_and_patch_independently_verified"] = True
        print(
            "PASS:",
            mode,
            "NP-101 HTTP checks and existing API tests passed on bundle and patch.",
        )
        print("No push or merge occurred. Run evidence:", run)
        return 0
    except Exception as error:
        message = str(error)
        if key:
            message = message.replace(key, "[REDACTED]")
        message = re.sub(r"AIza[0-9A-Za-z_-]+", "[REDACTED]", message)
        info["final_status"] = "failed"
        info["error"] = message
        print("FAIL:", message)
        print("Evidence saved in:", run)
        return 1
    finally:
        if client is not None and hasattr(client, "close"):
            try:
                client.close()
            except Exception as error:
                info["client_close_warning"] = type(error).__name__
        save(run / "run.json", info)


if __name__ == "__main__":
    raise SystemExit(main())
