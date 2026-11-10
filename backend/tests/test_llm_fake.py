import pytest
from pydantic import BaseModel

from parlo.llm.base import ChatMessage, LLMError, StreamDone, SystemPrompt, TextDelta
from parlo.llm.fake import DEFAULT_REPLY, FakeLLM

SYSTEM = SystemPrompt(stable="You are a tutor.")
MESSAGES = [ChatMessage(role="user", content="Hi")]


class Answer(BaseModel):
    text: str


async def collect(llm: FakeLLM) -> list[TextDelta | StreamDone]:
    return [
        ev
        async for ev in llm.stream_text(model="m", system=SYSTEM, messages=MESSAGES, max_tokens=100)
    ]


async def test_fake_streams_reply_then_done() -> None:
    llm = FakeLLM(replies=["Hello there my friend"])
    events = await collect(llm)
    assert isinstance(events[-1], StreamDone)
    assert events[-1].usage.model == "m"
    deltas = [e for e in events[:-1] if isinstance(e, TextDelta)]
    assert len(deltas) == 4
    assert "".join(d.text for d in deltas) == "Hello there my friend"
    assert llm.calls[0]["method"] == "stream_text"
    assert llm.calls[0]["messages"] == MESSAGES


async def test_fake_uses_default_reply_when_empty() -> None:
    events = await collect(FakeLLM())
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == DEFAULT_REPLY


async def test_fake_raises_scripted_exception() -> None:
    llm = FakeLLM(replies=[LLMError("boom")])
    with pytest.raises(LLMError, match="boom"):
        await collect(llm)


async def test_fake_fail_stream_after_chunks_raises_llm_error() -> None:
    llm = FakeLLM(replies=["one two three four"], fail_stream_after_chunks=2)
    received: list[str] = []
    with pytest.raises(LLMError):
        async for ev in llm.stream_text(
            model="m", system=SYSTEM, messages=MESSAGES, max_tokens=100
        ):
            if isinstance(ev, TextDelta):
                received.append(ev.text)
    assert len(received) == 2


async def test_fake_structured_returns_scripted_then_responder() -> None:
    llm = FakeLLM(
        structured_responses=[Answer(text="scripted")],
        responder=lambda schema, messages: schema(text="from responder"),
    )
    first, usage = await llm.structured(
        model="m", system=SYSTEM, messages=MESSAGES, schema=Answer, max_tokens=50
    )
    second, _ = await llm.structured(
        model="m", system=SYSTEM, messages=MESSAGES, schema=Answer, max_tokens=50
    )
    assert first.text == "scripted"
    assert second.text == "from responder"
    assert usage.model == "m"
    assert [c["method"] for c in llm.calls] == ["structured", "structured"]
    assert llm.calls[0]["schema"] is Answer


async def test_fake_structured_raises_scripted_exception() -> None:
    llm = FakeLLM(structured_responses=[LLMError("bad")])
    with pytest.raises(LLMError, match="bad"):
        await llm.structured(
            model="m", system=SYSTEM, messages=MESSAGES, schema=Answer, max_tokens=50
        )


async def test_fake_rejects_history_not_starting_with_user() -> None:
    llm = FakeLLM(structured_responses=[Answer(text="x")])
    bad = [ChatMessage(role="assistant", content="Hi"), ChatMessage(role="user", content="Yo")]
    with pytest.raises(LLMError, match="First message must be user"):
        async for _ in llm.stream_text(model="m", system=SYSTEM, messages=bad, max_tokens=10):
            pass
    with pytest.raises(LLMError, match="First message must be user"):
        await llm.structured(model="m", system=SYSTEM, messages=bad, schema=Answer, max_tokens=10)
