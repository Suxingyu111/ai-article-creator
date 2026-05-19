from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings


@dataclass(frozen=True)
class AITextDelta:
    text: str


class AIClient:
    def __init__(self, *, settings: Settings) -> None:
        self.settings = settings
        self._client: Any | None = None

    def _get_client(self) -> Any | None:
        if not self.settings.deepseek_api_key:
            return None
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(
                api_key=self.settings.deepseek_api_key,
                base_url=self.settings.deepseek_base_url,
                timeout=self.settings.ai_request_timeout_seconds,
                max_retries=self.settings.ai_transport_max_retries,
            )
        return self._client

    async def complete_json(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        fallback: dict[str, Any],
        temperature: float = 0.4,
    ) -> dict[str, Any]:
        client = self._get_client()
        if client is None:
            return fallback
        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=temperature,
        )
        content = response.choices[0].message.content or ""
        import json

        return json.loads(content)

    async def stream_text(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        fallback_text: str,
        temperature: float = 0.7,
    ) -> AsyncIterator[AITextDelta]:
        client = self._get_client()
        if client is None:
            for chunk in _chunk_text(fallback_text, size=18):
                yield AITextDelta(text=chunk)
            return
        emitted = False
        try:
            async with client.chat.completions.stream(
                model=model,
                messages=messages,
                temperature=temperature,
            ) as stream:
                iterator = stream.__aiter__()
                while True:
                    try:
                        event = await asyncio.wait_for(
                            iterator.__anext__(),
                            timeout=self.settings.ai_stream_read_timeout_seconds,
                        )
                    except StopAsyncIteration:
                        break
                    except TimeoutError:
                        if not emitted:
                            for chunk in _chunk_text(fallback_text, size=18):
                                yield AITextDelta(text=chunk)
                        break

                    text = _stream_event_text(event)
                    if text:
                        emitted = True
                        yield AITextDelta(text=text)
        except Exception:
            if not emitted:
                for chunk in _chunk_text(fallback_text, size=18):
                    yield AITextDelta(text=chunk)


def _chunk_text(text: str, *, size: int) -> list[str]:
    return [text[index : index + size] for index in range(0, len(text), size)]


def _stream_event_text(event: Any) -> str | None:
    if getattr(event, "type", None) != "content.delta":
        return None
    content = getattr(event, "content", None)
    if isinstance(content, str):
        return content
    delta = getattr(event, "delta", None)
    if isinstance(delta, str):
        return delta
    return None
