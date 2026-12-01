# NorthPay Builder Agent

Team 2's Builder Agent turns a Planner task into a tested, committed feature
branch in a local repository. The project is contract-first and mock-first:
Contract v0.1 is defined by JSON Schema, and local runs, tests, and CI use a
deterministic client with no model or network calls.

## Setup

Use Python 3.11 or newer in a fresh clone:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Tests and checks

```bash
pytest tests/contract tests/unit
ruff check .
ruff format --check .
pytest -v
```

## Local mock harness

The harness clones the supplied local Git repository into a temporary
workspace, checks out the safe branch from `repo_ref`, applies a mock-generated
patch, runs Ruff and pytest, checks guardrails, and commits only in that
temporary clone. A patch artifact is exported under `sandbox_runs/` in the
supplied repository.

```bash
LLM_MODE=mock python -m builder_agent.cli \
  --envelope fixtures/np-101-task.json \
  --repo /path/to/local/git/repository \
  --mock
```

Use `--out result.json` to write the result envelope to a file. The result
status and any errors are returned as Contract v0.1 JSON; the CLI itself exits
successfully after producing a structured result.

## Contract v0.1

`schemas/task-envelope-v0.1.json` describes task identity, Builder inputs,
constraints, and execution budget. `schemas/result-envelope-v0.1.json`
describes the agent status, outputs, artifacts, metrics, and errors. The
`builder_agent.contracts` module is the only JSON adapter boundary and
converts validated envelopes into internal dataclasses.

The implementation never pushes to a remote. The protected-branch,
allowed-paths, dependency, secret-scan, and budget checks are deterministic
and run before a successful change is committed to the sandbox branch.
