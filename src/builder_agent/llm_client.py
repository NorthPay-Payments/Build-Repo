"""Model boundary with a deterministic zero-network client for tests and CI."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from builder_agent.contracts import TaskEnvelope


@dataclass(frozen=True)
class GenerationResponse:
    patch: str
    tokens: int = 0


class LLMClient(Protocol):
    def generate(
        self, task: TaskEnvelope, iteration: int, previous_output: str
    ) -> GenerationResponse:
        """Return a unified diff for the next implementation attempt."""


class MockLLMClient:
    """Deterministic implementation that never performs network requests."""

    def __init__(self, responses: list[GenerationResponse] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls = 0

    def generate(
        self, task: TaskEnvelope, iteration: int, previous_output: str
    ) -> GenerationResponse:
        del previous_output
        self.calls += 1
        if iteration <= len(self.responses):
            return self.responses[iteration - 1]
        if iteration == 1 and task.inputs.ticket_id == "NP-101" and not self.responses:
            return GenerationResponse(
                patch=(
                    "diff --git a/src/northpay/refunds.py b/src/northpay/refunds.py\n"
                    "new file mode 100644\n"
                    "index 0000000..47f6e2d\n"
                    "--- /dev/null\n"
                    "+++ b/src/northpay/refunds.py\n"
                    "@@ -0,0 +1,3 @@\n"
                    "+def validate_refund(amount: int, original_amount: int) -> bool:\n"
                    '+    """Return whether a refund amount is valid for its payment."""\n'
                    "+    return 0 < amount <= original_amount\n"
                ),
                tokens=32,
            )
        return GenerationResponse(patch="", tokens=0)


@dataclass(frozen=True)
class LLMConfiguration:
    mode: str = "mock"
    primary_model: str = ""
    fallback_model: str = ""
    api_key: str = ""

    @classmethod
    def from_environment(cls) -> LLMConfiguration:
        return cls(
            mode=os.getenv("LLM_MODE", "mock"),
            primary_model=os.getenv("PRIMARY_MODEL", ""),
            fallback_model=os.getenv("FALLBACK_MODEL", ""),
            api_key=os.getenv("LLM_API_KEY", ""),
        )


class CachingLLMClient:
    """Small local response cache wrapper; cache keys include the full request."""

    def __init__(self, client: LLMClient, cache_dir: str | Path = ".llm_cache") -> None:
        self.client = client
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self, task: TaskEnvelope, iteration: int, previous_output: str
    ) -> GenerationResponse:
        key_data = json.dumps(
            {
                "task_id": task.task_id,
                "ticket_id": task.inputs.ticket_id,
                "iteration": iteration,
                "previous_output": previous_output,
            },
            sort_keys=True,
        )
        key = hashlib.sha256(key_data.encode()).hexdigest()
        cache_file = self.cache_dir / f"{key}.json"
        if cache_file.exists():
            return GenerationResponse(**json.loads(cache_file.read_text(encoding="utf-8")))
        response = self.client.generate(task, iteration, previous_output)
        cache_file.write_text(json.dumps(response.__dict__), encoding="utf-8")
        return response
