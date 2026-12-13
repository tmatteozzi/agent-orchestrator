import pytest

from app.ai import context as ctx
from app.ai.mock import MOCK_RESULTS
from app.config import settings
from tests.test_orchestrator import auth, edge, node, put, register, root
from tests.test_run import FakeProvider, events, run


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(settings, "AI_MOCK_DELAY_SCALE", 0)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


def get(client, token):
    return client.get("/orchestrator/context", headers=auth(token))


def save(client, token, key, content):
    return client.put(
        f"/orchestrator/context/{key}", json={"content": content}, headers=auth(token)
    )


def bm_graph(client, token):
    put(
        client,
        token,
        [
            root(),
            node("bm", area="bm", title="Modelo de Negocio"),
            node("m", area="marketing", title="Marketing"),
        ],
        [edge("e1", "orchestrator", "bm"), edge("e2", "orchestrator", "m")],
    )


def test_requires_auth(client):
    assert client.get("/orchestrator/context").status_code == 401
    assert client.put("/orchestrator/context/org", json={"content": "x"}).status_code == 401
    assert client.delete("/orchestrator/context/org").status_code == 401


def test_manual_crud(client):
    t = register(client)
    assert get(client, t).json() == []
    r = save(client, t, "org", "  Cafetería en Palermo  ")
    assert r.status_code == 200
    body = r.json()
    assert body["key"] == "org" and body["title"] == "Perfil de la organización"
    assert body["content"] == "Cafetería en Palermo" and body["source"] == "manual"
    assert body["chat_id"] is None and body["updated_at"]
    save(client, t, "bm", "Suscripción mensual")
    save(client, t, "org", "Cafetería y tostadero")
    assert [(e["key"], e["content"]) for e in get(client, t).json()] == [
        ("org", "Cafetería y tostadero"),
        ("bm", "Suscripción mensual"),
    ]
    assert client.delete("/orchestrator/context/bm", headers=auth(t)).status_code == 204
    assert [e["key"] for e in get(client, t).json()] == ["org"]


def test_validation(client):
    t = register(client)
    assert save(client, t, "nope", "x").status_code == 404
    assert client.delete("/orchestrator/context/nope", headers=auth(t)).status_code == 404
    assert save(client, t, "org", "   ").status_code == 422
    assert save(client, t, "org", "x" * 6001).status_code == 422


def test_isolation(client):
    ta, tb = register(client), register(client, "b@example.com")
    save(client, ta, "org", "secreto")
    assert get(client, tb).json() == []


def test_run_writes_and_next_run_reads(client, monkeypatch):
    t = register(client)
    bm_graph(client, t)
    chat = client.post("/chats", json={"title": "t", "messages": []}, headers=auth(t)).json()

    evs = events(run(client, t, node_ids=["bm"], message="Armá el business model",
                     chat_id=chat["id"]))
    assert evs[0]["context"] == []
    assert evs[-2] == {"type": "context", "updated": [{"key": "bm", "title": "Modelo de Negocio"}]}
    [entry] = get(client, t).json()
    assert entry["key"] == "bm" and entry["source"] == "ai" and entry["chat_id"] == chat["id"]
    assert MOCK_RESULTS["bm"] in entry["content"] and "Armá el business model" in entry["content"]

    # Next task, other node: it receives the Modelo de Negocio in its prompt.
    save(client, t, "org", "Cafetería de especialidad")
    p = FakeProvider()
    monkeypatch.setattr("app.routers.orchestrator.get_provider", lambda: p)
    evs = events(run(client, t, node_ids=["m"], message="Campaña de lanzamiento"))
    assert evs[0]["context"] == ["Perfil de la organización", "Modelo de Negocio"]
    system = p.calls[0][0]
    assert "<contexto_organizacion>" in system
    assert MOCK_RESULTS["bm"] in system and "Cafetería de especialidad" in system
    assert system.index("Cafetería de especialidad") < system.index(MOCK_RESULTS["bm"])


def test_same_result_twice_is_no_change(client):
    t = register(client)
    bm_graph(client, t)
    events(run(client, t, node_ids=["bm"], message="x"))
    evs = events(run(client, t, node_ids=["bm"], message="x"))
    assert all(e["type"] != "context" for e in evs)
    assert evs[-1]["type"] == "summary"


def test_curator_failure_does_not_break_run(client, monkeypatch):
    t = register(client)
    bm_graph(client, t)

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(ctx, "mock_merge", boom)
    evs = events(run(client, t, node_ids=["bm"]))
    assert evs[-1]["type"] == "summary"
    assert all(e["type"] != "context" for e in evs)
    assert get(client, t).json() == []


def test_real_curator_prompts(client, monkeypatch):
    """Non-mock path: one curator call per touched area plus one for the profile."""
    monkeypatch.setattr(settings, "AI_PROVIDER", "claude")
    t = register(client)
    bm_graph(client, t)
    save(client, t, "bm", "Viejo")

    class Curator(FakeProvider):
        async def stream(self, *, system, messages):
            self.calls.append((system, messages))
            if system == ctx.ORG_CURATOR_SYSTEM:
                yield ctx.NO_CHANGE
            elif system == ctx.AREA_CURATOR_SYSTEM:
                yield "```markdown\n- Nuevo BM\n```"
            else:
                yield "resultado"

    p = Curator()
    monkeypatch.setattr("app.routers.orchestrator.get_provider", lambda: p)
    evs = events(run(client, t, node_ids=["bm"], message="pedido"))
    assert evs[-2] == {"type": "context", "updated": [{"key": "bm", "title": "Modelo de Negocio"}]}
    area_call = next(m for s, m in p.calls if s == ctx.AREA_CURATOR_SYSTEM)
    assert "Viejo" in area_call[0]["content"] and "resultado" in area_call[0]["content"]
    assert [e["content"] for e in get(client, t).json()] == ["- Nuevo BM"]


def test_parse():
    assert ctx.parse("  SIN_CAMBIOS ") is None
    assert ctx.parse("") is None
    assert ctx.parse("```\n- a\n```") == "- a"
    assert len(ctx.parse("x" * 10000)) == ctx.MAX_CHARS


def test_prompt_block():
    assert ctx.prompt_block({}) == ""
    assert ctx.prompt_block({"bm": "  "}) == ""
    block = ctx.prompt_block({"legal": "L", "bm": "B", "org": "O"}, own_area="legal")
    assert block.index("O") < block.index('"Legal" propia') < block.index('"Modelo de Negocio"')


def test_mock_merge_keeps_latest():
    doc = ""
    for i in range(10):
        doc = ctx.mock_merge(doc, f"p{i}", [("T", f"r{i}")])
    lines = doc.splitlines()
    assert len(lines) == ctx.MOCK_MAX_BULLETS and "r9" in lines[-1] and "r3" not in doc
