import re
from collections.abc import AsyncIterator, Callable
from typing import Any

from pydantic import BaseModel

from parlo.llm.base import (
    ChatMessage,
    LLMError,
    StreamDone,
    SystemPrompt,
    TextDelta,
    Usage,
)

DEFAULT_REPLY = "That sounds great. Tell me more."


class FakeLLM:
    def __init__(
        self,
        replies: list[str | Exception] | None = None,
        structured_responses: list[BaseModel | Exception] | None = None,
        responder: Callable[[type[BaseModel], list[ChatMessage]], BaseModel] | None = None,
        fail_stream_after_chunks: int | None = None,
    ) -> None:
        self._replies = list(replies or [])
        self._structured = list(structured_responses or [])
        self._responder = responder
        self._fail_after = fail_stream_after_chunks
        self.calls: list[dict[str, Any]] = []

    async def stream_text(
        self,
        *,
        model: str,
        system: SystemPrompt,
        messages: list[ChatMessage],
        max_tokens: int,
    ) -> AsyncIterator[TextDelta | StreamDone]:
        self.calls.append(
            {
                "method": "stream_text",
                "model": model,
                "system": system,
                "messages": messages,
                "schema": None,
            }
        )
        self._check_messages(messages)
        reply = self._replies.pop(0) if self._replies else DEFAULT_REPLY
        if isinstance(reply, Exception):
            raise reply
        chunks = re.findall(r"\S+\s*", reply)
        for index, chunk in enumerate(chunks):
            if self._fail_after is not None and index >= self._fail_after:
                raise LLMError("Simulated stream failure")
            yield TextDelta(chunk)
        if self._fail_after is not None and len(chunks) <= self._fail_after:
            raise LLMError("Simulated stream failure")
        yield StreamDone(self._usage(model, system, messages, reply))

    async def structured[T: BaseModel](
        self,
        *,
        model: str,
        system: SystemPrompt,
        messages: list[ChatMessage],
        schema: type[T],
        max_tokens: int,
    ) -> tuple[T, Usage]:
        self.calls.append(
            {
                "method": "structured",
                "model": model,
                "system": system,
                "messages": messages,
                "schema": schema,
            }
        )
        self._check_messages(messages)
        if self._structured:
            item = self._structured.pop(0)
        elif self._responder is not None:
            item = self._responder(schema, messages)
        else:
            raise LLMError("FakeLLM has no structured response configured")
        if isinstance(item, Exception):
            raise item
        if not isinstance(item, schema):
            raise LLMError(f"Scripted response is not a {schema.__name__}")
        return item, self._usage(model, system, messages, item.model_dump_json())

    async def aclose(self) -> None:
        pass

    @staticmethod
    def _check_messages(messages: list[ChatMessage]) -> None:
        # Mirrors the Anthropic Messages API: the first message must come from the user.
        if not messages or messages[0].role != "user":
            raise LLMError("First message must be user")

    @staticmethod
    def _usage(model: str, system: SystemPrompt, messages: list[ChatMessage], output: str) -> Usage:
        prompt_chars = len(system.stable) + len(system.volatile)
        prompt_chars += sum(len(m.content) for m in messages)
        return Usage(
            model=model,
            input_tokens=max(1, prompt_chars // 4),
            output_tokens=max(1, len(output) // 4),
        )
