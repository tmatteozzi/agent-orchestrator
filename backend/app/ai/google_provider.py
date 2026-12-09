"""Gemini via the google-genai SDK (streaming)."""

from collections.abc import AsyncIterator

import httpx
from google import genai
from google.genai import errors, types

from app.ai.base import ChatTurn, ProviderConfigError, ProviderError
from app.config import settings

try:  # the SDK may raise httpx2 transport errors
    import httpx2

    _CONN_ERRORS: tuple[type[Exception], ...] = (httpx.TransportError, httpx2.TransportError)
except ImportError:
    _CONN_ERRORS = (httpx.TransportError,)

_ROLES = {"user": "user", "assistant": "model"}


class GoogleProvider:
    name = "google"
    # Model version as the API reported it (set while streaming).
    model_reported: str | None = None

    def __init__(self) -> None:
        kwargs = {"api_key": settings.GEMINI_API_KEY} if settings.GEMINI_API_KEY else {}
        try:
            self.client = genai.Client(**kwargs)
        except Exception as e:  # genai raises ValueError when no key is found
            raise ProviderConfigError(
                "No se pudo configurar el cliente de Gemini: revisá GEMINI_API_KEY"
            ) from e

    async def stream(self, *, system: str, messages: list[ChatTurn]) -> AsyncIterator[str]:
        contents = [
            types.Content(role=_ROLES[t["role"]], parts=[types.Part.from_text(text=t["content"])])
            for t in messages
        ]
        try:
            stream = await self.client.aio.models.generate_content_stream(
                model=settings.GOOGLE_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(system_instruction=system),
            )
            async for chunk in stream:
                version = getattr(chunk, "model_version", None)
                if isinstance(version, str) and version:
                    self.model_reported = version
                if chunk.text:
                    yield chunk.text
        except errors.APIError as e:
            if e.code == 429:
                raise ProviderError(
                    "Se alcanzó el límite de uso del proveedor de IA, probá en un rato"
                ) from e
            raise ProviderError(f"El proveedor de IA respondió con un error ({e.code})") from e
        except _CONN_ERRORS as e:
            raise ProviderError("No se pudo conectar con el proveedor de IA") from e
