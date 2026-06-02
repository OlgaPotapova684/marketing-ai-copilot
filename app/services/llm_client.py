from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from typing import Any

from openai import OpenAI

from app.config import get_settings


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMUsage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass(frozen=True)
class LLMResult:
    content: str
    usage: LLMUsage


def _jittered_sleep(seconds: float) -> None:
    time.sleep(seconds * (0.75 + random.random() * 0.5))


class LLMClient:
    """
    Minimal wrapper for OpenAI-compatible ProxyAPI.
    - one call per button click (handled by caller)
    - strict JSON output enforced by prompts (handled by caller)
    - retry/backoff on transient failures
    """

    def __init__(self) -> None:
        s = get_settings()
        if not s.proxyapi_key:
            raise LLMError("PROXYAPI_KEY is not set")
        if not s.proxyapi_base_url:
            raise LLMError("PROXYAPI_BASE_URL is not set")
        self.model = s.model
        self._client = OpenAI(api_key=s.proxyapi_key, base_url=s.proxyapi_base_url)

    def chat_json(
        self,
        *,
        system: str,
        user: str,
        max_retries: int = 3,
        timeout_s: float = 45.0,
    ) -> LLMResult:
        last_err: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=0.4,
                    timeout=timeout_s,
                )

                content = (resp.choices[0].message.content or "").strip()
                usage = resp.usage
                if usage is None:
                    usage_obj = LLMUsage(0, 0, 0)
                else:
                    usage_obj = LLMUsage(
                        int(getattr(usage, "prompt_tokens", 0) or 0),
                        int(getattr(usage, "completion_tokens", 0) or 0),
                        int(getattr(usage, "total_tokens", 0) or 0),
                    )
                return LLMResult(content=content, usage=usage_obj)
            except Exception as e:  # network/timeouts/proxy errors
                last_err = e
                if attempt >= max_retries:
                    break
                _jittered_sleep(0.8 * (2**attempt))

        raise LLMError(f"LLM request failed after retries: {last_err!r}")


def parse_strict_json(text: str) -> Any:
    """
    Parse model output as JSON.
    Caller should ensure the model returns ONLY JSON, but this provides
    a single place to fail fast in tests.
    """
    return json.loads(text)

