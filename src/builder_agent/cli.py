"""Local command-line harness for a mock-first Builder Agent run."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from builder_agent.agent import BuilderAgent
from builder_agent.approval import load_approval_context
from builder_agent.contracts import load_task_envelope, serialize_result
from builder_agent.llm_client import (
    GeminiLLMClient,
    LLMClient,
    LLMConfiguration,
    MockLLMClient,
)


def _arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the NorthPay Builder Agent locally.")
    parser.add_argument("--envelope", required=True, help="Path to a Contract v0.1 task JSON.")
    parser.add_argument("--repo", required=True, help="Path to the local Git repository.")
    parser.add_argument(
        "--orchestrator-config",
        required=True,
        help="Path to trusted Orchestrator configuration containing plan approval.",
    )
    parser.add_argument("--mock", action="store_true", help="Use the deterministic mock client.")
    parser.add_argument("--out", help="Write the result envelope to this path instead of stdout.")
    return parser.parse_args(argv)


def _create_llm_client(
    mock: bool,
    configuration: LLMConfiguration,
) -> LLMClient:
    if mock or configuration.mode == "mock":
        return MockLLMClient()
    if configuration.mode != "gemini":
        raise ValueError(f"Unsupported LLM_MODE {configuration.mode!r}; choose 'mock' or 'gemini'.")
    if not configuration.api_key:
        raise ValueError("LLM_MODE=gemini requires GEMINI_API_KEY to be set.")
    return GeminiLLMClient(
        api_key=configuration.api_key,
        model=configuration.primary_model,
    )


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments(argv)
    try:
        task = load_task_envelope(arguments.envelope)
        approval_context = load_approval_context(arguments.orchestrator_config)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2

    try:
        llm_client = _create_llm_client(
            arguments.mock,
            LLMConfiguration.from_environment(),
        )
    except (RuntimeError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2

    agent = BuilderAgent(
        llm_client,
        repo_path=arguments.repo,
        approval_context=approval_context,
    )
    try:
        result = agent.run(task)
    finally:
        if isinstance(llm_client, GeminiLLMClient):
            llm_client.close()
    serialized = serialize_result(result)
    if arguments.out:
        output_path = Path(arguments.out)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(serialized + "\n", encoding="utf-8")
    else:
        print(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
