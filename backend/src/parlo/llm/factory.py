import anthropic

from parlo.config import Settings
from parlo.llm.anthropic_client import AnthropicLLM
from parlo.llm.base import LLMClient
from parlo.llm.fake import FakeLLM


def make_llm(settings: Settings) -> LLMClient:
    if settings.llm_provider == "fake":
        from parlo.tutor.engine import demo_responder

        return FakeLLM(responder=demo_responder)
    return AnthropicLLM(anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=1))
