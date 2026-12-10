from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import builder_agent.cli as cli
from builder_agent.contracts import load_task_envelope
from builder_agent.guardrails import GuardrailViolation
from builder_agent.llm_client import GeminiLLMClient, LLMConfiguration, MockLLMClient
from builder_agent.repository_context import ContextFile, RepositoryContext

ROOT = Path(__file__).resolve().parents[2]


class FakeModels:
    def __init__(self, response: object) -> None:
        self.response = response
        self.model: str | None = None
        self.contents: str | None = None

    def generate_content(self, *, model: str, contents: str) -> object:
        self.model = model
        self.contents = contents
        return self.response


class FakeGeminiClient:
    def __init__(self, response: object) -> None:
        self.models = FakeModels(response)
        self.closed = False

    def close(self) -> None:
        self.closed = True


def test_llm_configuration_reads_gemini_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODE", "Gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    configuration = LLMConfiguration.from_environment()

    assert configuration.mode == "gemini"
    assert configuration.api_key == "test-key"
    assert configuration.primary_model == "test-model"


def test_cli_accepts_gemini_mode_without_making_a_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    created: list[tuple[str, str]] = []

    class ClientStub:
        def __init__(self, api_key: str, model: str) -> None:
            created.append((api_key, model))

    monkeypatch.setattr(cli, "GeminiLLMClient", ClientStub)
    arguments = cli._arguments(
        [
            "--envelope",
            "task.json",
            "--repo",
            "repo",
            "--orchestrator-config",
            "approval.json",
        ]
    )
    client = cli._create_llm_client(
        arguments.mock,
        LLMConfiguration.from_environment(),
    )

    assert isinstance(client, ClientStub)
    assert created == [("test-key", "test-model")]


def test_cli_requires_gemini_api_key() -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        cli._create_llm_client(
            False,
            LLMConfiguration(mode="gemini", primary_model="test-model"),
        )


def test_mock_flag_overrides_gemini_mode() -> None:
    client = cli._create_llm_client(
        True,
        LLMConfiguration(mode="gemini"),
    )

    assert isinstance(client, MockLLMClient)


def test_gemini_client_sends_task_and_returns_patch_without_network() -> None:
    task = load_task_envelope(ROOT / "fixtures/mock_inputs/np-101-task.json")
    response = SimpleNamespace(
        text="diff --git a/example.py b/example.py\n",
        usage_metadata=SimpleNamespace(total_token_count=19),
    )
    fake_client = FakeGeminiClient(response)
    client = GeminiLLMClient("test-key", "test-model", client=fake_client)
    repository_context = RepositoryContext(
        relevant_files=(
            ContextFile(
                path="src/northpay/refunds.py",
                score=100,
                symbols=("validate_refund",),
                imports=("decimal",),
                content="def validate_refund(amount): ...",
                truncated=False,
            ),
        ),
        conventions=(),
        dependencies=("pytest",),
        assumptions=(),
        missing_information=(),
        constraint_conflicts=(),
    )

    generated = client.generate(
        task,
        iteration=2,
        previous_output="pytest failed",
        context=repository_context,
    )

    assert generated.patch == "diff --git a/example.py b/example.py"
    assert generated.tokens == 19
    assert fake_client.models.model == "test-model"
    assert fake_client.models.contents is not None
    request = json.loads(
        fake_client.models.contents.split("Task and latest check output:\n", maxsplit=1)[1]
    )
    assert request["task"]["inputs"]["ticket_id"] == "NP-101"
    assert request["iteration"] == 2
    assert request["previous_check_output"] == "pytest failed"
    assert request["repository_context"]["relevant_files"][0]["path"] == "src/northpay/refunds.py"

    client.close()
    assert fake_client.closed


def test_gemini_client_rejects_missing_patch_or_usage_metadata() -> None:
    task = load_task_envelope(ROOT / "fixtures/mock_inputs/np-101-task.json")
    missing_patch = GeminiLLMClient(
        "test-key",
        "test-model",
        client=FakeGeminiClient(
            SimpleNamespace(text=None, usage_metadata=SimpleNamespace(total_token_count=1))
        ),
    )
    missing_usage = GeminiLLMClient(
        "test-key",
        "test-model",
        client=FakeGeminiClient(SimpleNamespace(text="diff --git ...", usage_metadata=None)),
    )

    with pytest.raises(RuntimeError, match="no patch text"):
        missing_patch.generate(task, iteration=1, previous_output="")
    with pytest.raises(RuntimeError, match="omitted token usage"):
        missing_usage.generate(task, iteration=1, previous_output="")


def test_gemini_client_blocks_secret_context_before_request() -> None:
    task = load_task_envelope(ROOT / "fixtures/mock_inputs/np-101-task.json")
    fake_client = FakeGeminiClient(
        SimpleNamespace(
            text="diff --git a/example.py b/example.py",
            usage_metadata=SimpleNamespace(total_token_count=1),
        )
    )
    client = GeminiLLMClient("test-key", "test-model", client=fake_client)
    context = RepositoryContext(
        relevant_files=(
            ContextFile(
                path="src/northpay/refunds.py",
                score=100,
                symbols=("validate_refund",),
                imports=(),
                content="api_key = 'abcdefghijklmnopqrstuvwxyz'",
                truncated=False,
            ),
        ),
        conventions=(),
        dependencies=(),
        assumptions=(),
        missing_information=(),
        constraint_conflicts=(),
    )

    with pytest.raises(GuardrailViolation, match="Potential secret detected"):
        client.generate(task, 1, "", context)
    assert fake_client.models.model is None


def test_gemini_client_requires_api_key() -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiLLMClient("", "test-model")
