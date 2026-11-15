import asyncio
import socket
from types import SimpleNamespace

import anthropic
import httpx
import openai
import pytest
from google.genai import errors as gerrors

from app.ai import anthropic_provider, get_provider, google_provider, openai_provider
from app.ai.base import ProviderConfigError, ProviderError, ProviderRefusal
from app.ai.mock import MockProvider
from app.config import settings

MSGS = [
    {"role": "user", "content": "hola"},
    {"role": "assistant", "content": "qué tal"},
    {"role": "user", "content": "contame"},
]
KEYS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", boom)


@pytest.fixture
def no_keys(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    for attr in KEYS[:1] + KEYS[1:2] + KEYS[3:]:
        monkeypatch.setattr(settings, attr, None)


def collect(provider):
    async def go():
        return [t async for t in provider.stream(system="SYS", messages=MSGS)]

    return asyncio.run(go())


def req():
    return httpx.Request("POST", "http://x")


# ---------- Anthropic ----------


class FakeStream:
    def __init__(self, calls, kw, chunks, final, exc=None):
        calls.append(kw)
        self.chunks, self.final, self.exc = chunks, final, exc

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    @property
    def text_stream(self):
        async def gen():
            if self.exc:
                raise self.exc
            for c in self.chunks:
                yield c

        return gen()

    async def get_final_message(self):
        return self.final


def fake_anthropic(monkeypatch, chunks=("a", "b"), final=None, exc=None):
    calls = {"beta": [], "plain": []}
    final = final or SimpleNamespace(stop_reason="end_turn", stop_details=None)

    class Client:
        api_key = "k"

        def __init__(self, **kw):
            self.beta = SimpleNamespace(
                messages=SimpleNamespace(
                    stream=lambda **k: FakeStream(calls["beta"], k, chunks, final, exc)
                )
            )
            self.messages = SimpleNamespace(
                stream=lambda **k: FakeStream(calls["plain"], k, chunks, final, exc)
            )

    monkeypatch.setattr(anthropic_provider.anthropic, "AsyncAnthropic", Client)
    return calls


def test_claude_beta_default(monkeypatch):
    calls = fake_anthropic(monkeypatch)
    out = collect(anthropic_provider.AnthropicProvider())
    assert out == ["a", "b"]
    assert calls["plain"] == []
    kw = calls["beta"][0]
    assert kw["model"] == settings.ANTHROPIC_MODEL
    assert kw["max_tokens"] == settings.ANTHROPIC_MAX_TOKENS
    assert kw["system"] == "SYS"
    assert kw["messages"] == MSGS
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["fallbacks"] == "default"
    assert kw["output_config"] == {"effort": "medium"}
    assert "thinking" not in kw


def test_claude_plain_without_fallback(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_SERVER_FALLBACK", False)
    calls = fake_anthropic(monkeypatch)
    collect(anthropic_provider.AnthropicProvider())
    assert calls["beta"] == []
    kw = calls["plain"][0]
    assert "betas" not in kw and "fallbacks" not in kw and "thinking" not in kw
    assert kw["output_config"] == {"effort": "medium"}


def test_claude_refusal(monkeypatch):
    final = SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"))
    fake_anthropic(monkeypatch, final=final)
    with pytest.raises(ProviderRefusal) as ei:
        collect(anthropic_provider.AnthropicProvider())
    assert ei.value.category == "cyber"


def test_claude_errors(monkeypatch):
    resp = httpx.Response(429, request=req())
    fake_anthropic(monkeypatch, exc=anthropic.RateLimitError("x", response=resp, body=None))
    with pytest.raises(ProviderError, match="límite"):
        collect(anthropic_provider.AnthropicProvider())
    resp = httpx.Response(500, request=req())
    fake_anthropic(monkeypatch, exc=anthropic.InternalServerError("x", response=resp, body=None))
    with pytest.raises(ProviderError, match="500"):
        collect(anthropic_provider.AnthropicProvider())
    fake_anthropic(monkeypatch, exc=anthropic.APIConnectionError(request=req()))
    with pytest.raises(ProviderError, match="conectar"):
        collect(anthropic_provider.AnthropicProvider())


# ---------- Google ----------


def fake_google(monkeypatch, chunks=("x", "", "y"), exc=None):
    seen = {}

    class Models:
        async def generate_content_stream(self, **kw):
            seen.update(kw)
            if exc:
                raise exc

            async def gen():
                for c in chunks:
                    yield SimpleNamespace(text=c)

            return gen()

    class Client:
        def __init__(self, **kw):
            self.aio = SimpleNamespace(models=Models())

    monkeypatch.setattr(google_provider.genai, "Client", Client)
    return seen


def test_google_stream(monkeypatch):
    seen = fake_google(monkeypatch)
    assert collect(google_provider.GoogleProvider()) == ["x", "y"]
    assert seen["model"] == settings.GOOGLE_MODEL
    assert seen["config"].system_instruction == "SYS"
    assert [c.role for c in seen["contents"]] == ["user", "model", "user"]
    assert [c.parts[0].text for c in seen["contents"]] == ["hola", "qué tal", "contame"]


def test_google_errors(monkeypatch):
    fake_google(monkeypatch, exc=gerrors.ClientError(429, {"error": {}}))
    with pytest.raises(ProviderError, match="límite"):
        collect(google_provider.GoogleProvider())
    fake_google(monkeypatch, exc=gerrors.ServerError(503, {"error": {}}))
    with pytest.raises(ProviderError, match="503"):
        collect(google_provider.GoogleProvider())
    fake_google(monkeypatch, exc=httpx.ConnectError("boom"))
    with pytest.raises(ProviderError, match="conectar"):
        collect(google_provider.GoogleProvider())


# ---------- OpenAI ----------


def fake_openai(monkeypatch, events=None, exc=None):
    seen = {}
    events = events if events is not None else [
        SimpleNamespace(type="response.created"),
        SimpleNamespace(type="response.output_text.delta", delta="h"),
        SimpleNamespace(type="response.output_text.delta", delta="i"),
        SimpleNamespace(type="response.completed"),
    ]

    class Responses:
        async def create(self, **kw):
            seen.update(kw)
            if exc:
                raise exc

            async def gen():
                for e in events:
                    yield e

            return gen()

    class Client:
        def __init__(self, **kw):
            self.responses = Responses()

    monkeypatch.setattr(openai_provider.openai, "AsyncOpenAI", Client)
    return seen


def test_openai_stream(monkeypatch):
    seen = fake_openai(monkeypatch)
    assert collect(openai_provider.OpenAIProvider()) == ["h", "i"]
    assert seen["model"] == settings.OPENAI_MODEL
    assert seen["instructions"] == "SYS"
    assert seen["input"] == MSGS
    assert seen["stream"] is True


def test_openai_failed_event(monkeypatch):
    fake_openai(monkeypatch, events=[SimpleNamespace(type="response.failed")])
    with pytest.raises(ProviderError):
        collect(openai_provider.OpenAIProvider())


def test_openai_errors(monkeypatch):
    fake_openai(monkeypatch, exc=openai.RateLimitError("x", response=httpx.Response(429, request=req()), body=None))
    with pytest.raises(ProviderError, match="límite"):
        collect(openai_provider.OpenAIProvider())
    fake_openai(monkeypatch, exc=openai.APIConnectionError(request=req()))
    with pytest.raises(ProviderError, match="conectar"):
        collect(openai_provider.OpenAIProvider())


# ---------- config / factory ----------


@pytest.mark.parametrize(
    "cls",
    [
        anthropic_provider.AnthropicProvider,
        google_provider.GoogleProvider,
        openai_provider.OpenAIProvider,
    ],
)
def test_missing_key_raises(no_keys, cls):
    with pytest.raises(ProviderConfigError):
        cls()


def test_get_provider(monkeypatch, no_keys):
    assert isinstance(get_provider("mock"), MockProvider)
    with pytest.raises(ProviderConfigError):
        get_provider("nope")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert isinstance(get_provider("claude"), anthropic_provider.AnthropicProvider)
