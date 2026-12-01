"""S5-GW model gateway: deterministic stub for tests, HTTP adapter for the real gateway."""

from __future__ import annotations

import json
import os
from typing import Any


class GatewayStub:
    """Deterministic stand-in for S5-GW.

    ``responses`` is a queue consumed in call order (the last entry repeats). Each
    entry is a JSON string or a dict. Every call records the prompt and the error
    hint that was passed, so tests can assert the retry carried the validator error.
    """

    model_name = "s5gw-stub-model"

    def __init__(self, responses: list[Any] | None = None) -> None:
        self.responses: list[Any] = list(responses or [])
        self.calls = 0
        self.prompts: list[str] = []
        self.error_hints: list[str | None] = []

    def complete(self, prompt: str, *, prompt_version: str, error_hint: str | None = None) -> str:
        self.calls += 1
        self.prompts.append(prompt)
        self.error_hints.append(error_hint)
        index = min(self.calls - 1, max(len(self.responses) - 1, 0))
        response = self.responses[index] if self.responses else {}
        if isinstance(response, str):
            return response
        return json.dumps(response, ensure_ascii=False)


class HttpModelGateway:
    """Thin adapter for the real S5-GW endpoint (not exercised by the offline suite)."""

    def __init__(self, endpoint: str | None = None, model_name: str | None = None) -> None:
        self.endpoint = endpoint or os.getenv("SD_GW_URL", "")
        self.model_name = model_name or os.getenv("SD_GW_MODEL", "s5gw-default")

    def complete(self, prompt: str, *, prompt_version: str, error_hint: str | None = None) -> str:
        import httpx

        token = os.getenv("SD_GW_TOKEN", "")
        body = {"prompt": prompt, "prompt_version": prompt_version, "error_hint": error_hint}
        headers = {"content-type": "application/json"}
        if token:
            headers["authorization"] = f"Bearer {token}"
        with httpx.Client(timeout=60) as client:
            response = client.post(self.endpoint, json=body, headers=headers)
            response.raise_for_status()
            return response.json()["text"]