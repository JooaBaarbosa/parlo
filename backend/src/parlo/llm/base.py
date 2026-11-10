from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel


class LLMError(Exception):
    """Falha ao chamar o provedor de LLM."""


class LLMInvalidOutput(LLMError):
    """O provedor respondeu, mas a saída não cumpre o schema pedido."""

    def __init__(self, message: str, *, usage: Usage | None = None) -> None:
        super().__init__(message)
        # Tokens cobrados pela resposta inválida, quando o provedor os informa.
        self.usage = usage


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class SystemPrompt:
    """`stable` é a parte cacheável; `volatile` muda a cada chamada."""

    stable: str
    volatile: str = ""


@dataclass(frozen=True)
class Usage:
    """Contagens disjuntas: `input_tokens` exclui leituras e escritas de cache."""

    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class StreamDone:
    usage: Usage


class LLMClient(Protocol):
    def stream_text(
        self,
        *,
        model: str,
        system: SystemPrompt,
        messages: list[ChatMessage],
        max_tokens: int,
    ) -> AsyncIterator[TextDelta | StreamDone]: ...

    async def structured[T: BaseModel](
        self,
        *,
        model: str,
        system: SystemPrompt,
        messages: list[ChatMessage],
        schema: type[T],
        max_tokens: int,
    ) -> tuple[T, Usage]: ...

    async def aclose(self) -> None: ...
