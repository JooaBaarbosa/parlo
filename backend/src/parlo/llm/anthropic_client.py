from collections.abc import AsyncIterator
from typing import Any

import anthropic
import httpx2
from anthropic.types import JSONOutputFormatParam, OutputConfigParam
from pydantic import BaseModel, ValidationError

from parlo.llm.base import (
    ChatMessage,
    LLMError,
    LLMInvalidOutput,
    StreamDone,
    SystemPrompt,
    TextDelta,
    Usage,
)

# Per-phase timeout (connect/read/write/pool); the read timeout applies per chunk,
# so this is not a total deadline for a stream.
REQUEST_TIMEOUT_SECONDS = 60.0


def _system_blocks(system: SystemPrompt) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [
        {"type": "text", "text": system.stable, "cache_control": {"type": "ephemeral"}}
    ]
    if system.volatile:
        blocks.append({"type": "text", "text": system.volatile})
    return blocks


def _message_params(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    return [{"role": m.role, "content": m.content} for m in messages]


def _usage(model: str, usage: anthropic.types.Usage) -> Usage:
    return Usage(
        model=model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
    )


class AnthropicLLM:
    def __init__(self, client: anthropic.AsyncAnthropic) -> None:
        self._client = client

    async def stream_text(
        self,
        *,
        model: str,
        system: SystemPrompt,
        messages: list[ChatMessage],
        max_tokens: int,
    ) -> AsyncIterator[TextDelta | StreamDone]:
        try:
            async with self._client.messages.stream(
                model=model,
                max_tokens=max_tokens,
                system=_system_blocks(system),  # type: ignore[arg-type]
                messages=_message_params(messages),  # type: ignore[arg-type]
                timeout=REQUEST_TIMEOUT_SECONDS,
            ) as stream:
                async for text in stream.text_stream:
                    yield TextDelta(text)
                final = await stream.get_final_message()
        except (anthropic.AnthropicError, httpx2.HTTPError) as exc:
            raise LLMError(str(exc)) from exc
        yield StreamDone(_usage(model, final.usage))

    async def structured[T: BaseModel](
        self,
        *,
        model: str,
        system: SystemPrompt,
        messages: list[ChatMessage],
        schema: type[T],
        max_tokens: int,
    ) -> tuple[T, Usage]:
        # `messages.create` + manual validation instead of `messages.parse`: `parse` raises a
        # bare `ValidationError` on invalid or truncated JSON and the billed usage is lost.
        try:
            response = await self._client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=_system_blocks(system),  # type: ignore[arg-type]
                messages=_message_params(messages),  # type: ignore[arg-type]
                output_config=OutputConfigParam(
                    format=JSONOutputFormatParam(
                        type="json_schema", schema=anthropic.transform_schema(schema)
                    )
                ),
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        except (anthropic.AnthropicError, httpx2.HTTPError) as exc:
            raise LLMError(str(exc)) from exc
        usage = _usage(model, response.usage)
        if response.stop_reason == "max_tokens":
            raise LLMInvalidOutput("Structured output truncated at max_tokens", usage=usage)
        text = next((block.text for block in response.content if block.type == "text"), None)
        if text is None:
            raise LLMInvalidOutput("Model returned no structured output", usage=usage)
        try:
            parsed = schema.model_validate_json(text)
        except ValidationError as exc:
            raise LLMInvalidOutput(str(exc), usage=usage) from exc
        return parsed, usage

    async def aclose(self) -> None:
        await self._client.close()
