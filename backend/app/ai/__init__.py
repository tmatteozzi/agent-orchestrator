"""AI layer. `get_provider()` is the single switch, driven by `AI_PROVIDER`.

SDKs are imported lazily inside each branch, so mock mode needs neither the
SDKs nor any API key.
"""

from app.ai.base import (
    ChatProvider,
    ChatTurn,
    ProviderConfigError,
    ProviderError,
    ProviderRefusal,
    complete,
)
from app.config import settings

__all__ = [
    "ChatProvider",
    "ChatTurn",
    "ProviderConfigError",
    "ProviderError",
    "ProviderRefusal",
    "complete",
    "get_provider",
]


def get_provider(name: str | None = None) -> ChatProvider:
    name = name or settings.AI_PROVIDER
    if name == "mock":
        from app.ai.mock import MockProvider

        return MockProvider(delay_scale=settings.AI_MOCK_DELAY_SCALE)
    if name == "claude":
        from app.ai.anthropic_provider import AnthropicProvider

        return AnthropicProvider()
    if name == "google":
        from app.ai.google_provider import GoogleProvider

        return GoogleProvider()
    if name == "openai":
        from app.ai.openai_provider import OpenAIProvider

        return OpenAIProvider()
    raise ProviderConfigError(
        f"AI_PROVIDER desconocido: {name!r} (usá mock, claude, google u openai)"
    )
