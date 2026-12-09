"""Provider-agnostic types for the AI layer.

Every provider module exposes a class with the same `stream()` signature; the
endpoint only talks to this interface, so switching providers is a setting.
"""

from collections.abc import AsyncIterator
from typing import Literal, Protocol, TypedDict


class ChatTurn(TypedDict):
    role: Literal["user", "assistant"]
    content: str


class ProviderError(Exception):
    """Any failure talking to a provider. `str(e)` is safe to show the user."""


class ProviderConfigError(ProviderError):
    """Misconfiguration (unknown provider, missing API key, missing SDK)."""


class ProviderRefusal(ProviderError):
    """The model declined to answer (e.g. Claude `stop_reason == "refusal"`)."""

    def __init__(self, message: str, category: str | None = None):
        super().__init__(message)
        self.category = category


class ChatProvider(Protocol):
    name: str
    # Providers may also set `model_reported` (model id as the API reported it);
    # callers read it with getattr(provider, "model_reported", None).

    def stream(self, *, system: str, messages: list[ChatTurn]) -> AsyncIterator[str]:
        """Yields text deltas. Implemented as an async generator."""
        ...


async def complete(provider: ChatProvider, *, system: str, messages: list[ChatTurn]) -> str:
    """Whole answer as one string (built on top of `stream`)."""
    return "".join([t async for t in provider.stream(system=system, messages=messages)])
