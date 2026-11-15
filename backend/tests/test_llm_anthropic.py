import json
from collections.abc import AsyncIterator, Callable

import anthropic
import httpx2 as httpx
import pytest
from pydantic import BaseModel

from parlo.llm.anthropic_client import AnthropicLLM
from parlo.llm.base import (
    ChatMessage,
    LLMError,
    LLMInvalidOutput,
    StreamDone,
    SystemPrompt,
    TextDelta,
)

MODEL = "claude-haiku-5-5"
USAGE = {
    "input_tokens": 12,
    "output_tokens": 1,
    "cache_read_input_tokens": 7,
    "cache_creation_input_tokens": 5,
}


class Verdict(BaseModel):
    score: int
    note: str


def make_llm(handler: Callable[[httpx.Request], httpx.Response]) -> AnthropicLLM:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0)
    return AnthropicLLM(client)


def message_json(text: str) -> dict[str, object]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {**USAGE, "output_tokens": 9},
    }


def sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def sse_stream() -> str:
    start: dict[str, object] = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": USAGE,
    }
    parts = [
        sse("message_start", {"type": "message_start", "message": start}),
        sse(
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        ),
        sse("ping", {"type": "ping"}),
    ]
    for chunk in ("Hello", " there"):
        parts.append(
            sse(
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": chunk},
                },
            )
        )
    parts += [
        sse("content_block_stop", {"type": "content_block_stop", "index": 0}),
        sse(
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": 42},
            },
        ),
        sse("message_stop", {"type": "message_stop"}),
    ]
    return "".join(parts)


async def test_request_marks_stable_system_block_cacheable() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=message_json('{"score": 3, "note": "ok"}'))

    llm = make_llm(handler)
    await llm.structured(
        model=MODEL,
        system=SystemPrompt(stable="STABLE", volatile="VOLATILE"),
        messages=[ChatMessage("user", "hi")],
        schema=Verdict,
        max_tokens=100,
    )
    body = seen[0]
    assert body["model"] == MODEL
    assert body["system"] == [
        {"type": "text", "text": "STABLE", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "VOLATILE"},
    ]
    assert body["messages"] == [{"role": "user", "content": "hi"}]


async def test_volatile_block_omitted_when_empty() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=message_json('{"score": 3, "note": "ok"}'))

    await make_llm(handler).structured(
        model=MODEL,
        system=SystemPrompt(stable="STABLE"),
        messages=[ChatMessage("user", "hi")],
        schema=Verdict,
        max_tokens=100,
    )
    assert seen[0]["system"] == [
        {"type": "text", "text": "STABLE", "cache_control": {"type": "ephemeral"}}
    ]


async def test_stream_yields_deltas_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse_stream())

    llm = make_llm(handler)
    events = [
        e
        async for e in llm.stream_text(
            model=MODEL,
            system=SystemPrompt(stable="S"),
            messages=[ChatMessage("user", "hi")],
            max_tokens=100,
        )
    ]
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Hello", " there"]
    done = events[-1]
    assert isinstance(done, StreamDone)
    assert done.usage.model == MODEL
    assert done.usage.input_tokens == 12
    assert done.usage.output_tokens == 42
    assert done.usage.cache_read_tokens == 7
    assert done.usage.cache_write_tokens == 5


async def test_structured_validates_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        output_format = body["output_config"]["format"]
        assert output_format["type"] == "json_schema"
        assert set(output_format["schema"]["required"]) == {"score", "note"}
        assert output_format["schema"]["additionalProperties"] is False
        return httpx.Response(200, json=message_json('{"score": 3, "note": "ok"}'))

    result, usage = await make_llm(handler).structured(
        model=MODEL,
        system=SystemPrompt(stable="S"),
        messages=[ChatMessage("user", "hi")],
        schema=Verdict,
        max_tokens=100,
    )
    assert result == Verdict(score=3, note="ok")
    assert (usage.input_tokens, usage.output_tokens) == (12, 9)
    assert (usage.cache_read_tokens, usage.cache_write_tokens) == (7, 5)


async def test_structured_invalid_output_raises_llm_invalid_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=message_json('{"score": "high"}'))

    with pytest.raises(LLMInvalidOutput) as exc_info:
        await make_llm(handler).structured(
            model=MODEL,
            system=SystemPrompt(stable="S"),
            messages=[ChatMessage("user", "hi")],
            schema=Verdict,
            max_tokens=100,
        )
    usage = exc_info.value.usage
    assert usage is not None
    assert (usage.model, usage.input_tokens, usage.output_tokens) == (MODEL, 12, 9)


async def test_structured_truncated_output_carries_billed_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = {**message_json('{"score": 3, "no'), "stop_reason": "max_tokens"}
        body["usage"] = {**USAGE, "output_tokens": 100}
        return httpx.Response(200, json=body)

    with pytest.raises(LLMInvalidOutput) as exc_info:
        await make_llm(handler).structured(
            model=MODEL,
            system=SystemPrompt(stable="S"),
            messages=[ChatMessage("user", "hi")],
            schema=Verdict,
            max_tokens=100,
        )
    assert "max_tokens" in str(exc_info.value)
    usage = exc_info.value.usage
    assert usage is not None
    assert (usage.model, usage.input_tokens, usage.output_tokens) == (MODEL, 12, 100)
    assert (usage.cache_read_tokens, usage.cache_write_tokens) == (7, 5)


async def test_missing_structured_output_carries_billed_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={**message_json(""), "content": []})

    with pytest.raises(LLMInvalidOutput) as exc_info:
        await make_llm(handler).structured(
            model=MODEL,
            system=SystemPrompt(stable="S"),
            messages=[ChatMessage("user", "hi")],
            schema=Verdict,
            max_tokens=100,
        )
    usage = exc_info.value.usage
    assert usage is not None
    assert (usage.model, usage.input_tokens, usage.output_tokens) == (MODEL, 12, 9)


async def test_api_error_becomes_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500, json={"type": "error", "error": {"type": "api_error", "message": "boom"}}
        )

    llm = make_llm(handler)
    with pytest.raises(LLMError):
        await llm.structured(
            model=MODEL,
            system=SystemPrompt(stable="S"),
            messages=[ChatMessage("user", "hi")],
            schema=Verdict,
            max_tokens=100,
        )
    with pytest.raises(LLMError):
        [
            e
            async for e in llm.stream_text(
                model=MODEL,
                system=SystemPrompt(stable="S"),
                messages=[ChatMessage("user", "hi")],
                max_tokens=100,
            )
        ]


def _stream_kwargs() -> dict[str, object]:
    return {
        "model": MODEL,
        "system": SystemPrompt(stable="S"),
        "messages": [ChatMessage("user", "hi")],
        "max_tokens": 100,
    }


async def _drain(llm: AnthropicLLM) -> list[object]:
    return [e async for e in llm.stream_text(**_stream_kwargs())]  # type: ignore[arg-type]


class _BrokenBody(httpx.AsyncByteStream):
    def __init__(self, head: str) -> None:
        self._head = head

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._head.encode()
        raise httpx.ReadError("connection reset")


async def test_mid_stream_transport_error_becomes_llm_error() -> None:
    head = sse_stream().split("event: content_block_stop")[0]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=_BrokenBody(head)
        )

    with pytest.raises(LLMError):
        await _drain(make_llm(handler))


async def test_connect_error_becomes_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(LLMError):
        await _drain(make_llm(handler))


async def test_sse_error_event_mid_stream_becomes_llm_error() -> None:
    head = sse_stream().split("event: content_block_stop")[0]
    error = sse("error", {"type": "error", "error": {"type": "overloaded_error", "message": "x"}})

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=head + error)

    with pytest.raises(LLMError):
        await _drain(make_llm(handler))


async def test_timeout_reaches_request() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.extensions["timeout"]))
        return httpx.Response(200, json=message_json('{"score": 3, "note": "ok"}'))

    await make_llm(handler).structured(schema=Verdict, **_stream_kwargs())  # type: ignore[arg-type]
    assert seen[0] == {"connect": 60.0, "read": 60.0, "write": 60.0, "pool": 60.0}


async def test_read_timeout_becomes_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    llm = make_llm(handler)
    with pytest.raises(LLMError):
        await llm.structured(schema=Verdict, **_stream_kwargs())  # type: ignore[arg-type]
    with pytest.raises(LLMError):
        await _drain(llm)
