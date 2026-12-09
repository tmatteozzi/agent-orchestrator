"""OpenAI via the Responses API (streaming)."""

from collections.abc import AsyncIterator

import openai

from app.ai.base import ChatTurn, ProviderConfigError, ProviderError
from app.config import settings


class OpenAIProvider:
    name = "openai"
    # Model id as the API reported it (set while streaming).
    model_reported: str | None = None

    def __init__(self) -> None:
        kwargs = {"api_key": settings.OPENAI_API_KEY} if settings.OPENAI_API_KEY else {}
        try:
            self.client = openai.AsyncOpenAI(**kwargs)
        except openai.OpenAIError as e:
            raise ProviderConfigError(
                "No se pudo configurar el cliente de OpenAI: revisá OPENAI_API_KEY"
            ) from e

    async def stream(self, *, system: str, messages: list[ChatTurn]) -> AsyncIterator[str]:
        try:
            events = await self.client.responses.create(
                model=settings.OPENAI_MODEL,
                instructions=system,
                input=[{"role": t["role"], "content": t["content"]} for t in messages],
                stream=True,
            )
            async for event in events:
                if event.type == "response.output_text.delta":
                    yield event.delta
                elif event.type in ("response.created", "response.completed"):
                    model = getattr(getattr(event, "response", None), "model", None)
                    if isinstance(model, str) and model:
                        self.model_reported = model
                elif event.type in ("response.failed", "error"):
                    raise ProviderError("El proveedor de IA devolvió un error durante la respuesta")
        except openai.RateLimitError as e:
            raise ProviderError(
                "Se alcanzó el límite de uso del proveedor de IA, probá en un rato"
            ) from e
        except openai.APIStatusError as e:
            raise ProviderError(
                f"El proveedor de IA respondió con un error ({e.status_code})"
            ) from e
        except openai.APIConnectionError as e:
            raise ProviderError("No se pudo conectar con el proveedor de IA") from e
