"""Claude via the Anthropic SDK (streaming)."""

from collections.abc import AsyncIterator

import anthropic

from app.ai.base import ChatTurn, ProviderConfigError, ProviderError, ProviderRefusal
from app.config import settings

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "claude"
    # Model id as the API reported it (set after each answer).
    model_reported: str | None = None

    def __init__(self) -> None:
        kwargs = {"api_key": settings.ANTHROPIC_API_KEY} if settings.ANTHROPIC_API_KEY else {}
        msg = "No se pudo configurar el cliente de Claude: revisá ANTHROPIC_API_KEY"
        try:
            self.client = anthropic.AsyncAnthropic(**kwargs)
        except Exception as e:
            raise ProviderConfigError(msg) from e
        # The SDK only complains about a missing key at request time.
        if not (self.client.api_key or getattr(self.client, "auth_token", None)):
            raise ProviderConfigError(msg)

    async def stream(self, *, system: str, messages: list[ChatTurn]) -> AsyncIterator[str]:
        params = dict(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=settings.ANTHROPIC_MAX_TOKENS,
            system=system,
            messages=[{"role": t["role"], "content": t["content"]} for t in messages],
            output_config={"effort": settings.ANTHROPIC_EFFORT},
        )
        try:
            if settings.ANTHROPIC_SERVER_FALLBACK:
                cm = self.client.beta.messages.stream(
                    **params, betas=[FALLBACK_BETA], fallbacks="default"
                )
            else:
                cm = self.client.messages.stream(**params)
            async with cm as stream:
                async for text in stream.text_stream:
                    yield text
                msg = await stream.get_final_message()
                if isinstance(getattr(msg, "model", None), str):
                    self.model_reported = msg.model
        except anthropic.RateLimitError as e:
            raise ProviderError(
                "Se alcanzó el límite de uso del proveedor de IA, probá en un rato"
            ) from e
        except anthropic.APIStatusError as e:
            raise ProviderError(
                f"El proveedor de IA respondió con un error ({e.status_code})"
            ) from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("No se pudo conectar con el proveedor de IA") from e
        if msg.stop_reason == "refusal":
            category = getattr(getattr(msg, "stop_details", None), "category", None)
            raise ProviderRefusal("El modelo se negó a responder este pedido.", category=category)
