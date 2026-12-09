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
    "configured_model",
    "get_provider",
]


def configured_model(name: str | None = None) -> str:
    """Model id the settings ask for (what a run is configured to use)."""
    name = name or settings.AI_PROVIDER
    return {
        "mock": "mock",
        "claude": settings.ANTHROPIC_MODEL,
        "google": settings.GOOGLE_MODEL,
        "openai": settings.OPENAI_MODEL,
    }.get(name, name)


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
