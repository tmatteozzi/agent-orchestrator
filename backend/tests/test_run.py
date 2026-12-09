import json
from types import SimpleNamespace

import pytest

from app.ai import ProviderConfigError, ProviderError
from app.ai.mock import MOCK_RESULTS
from app.config import settings
from app.routers.orchestrator import _history
from tests.test_orchestrator import auth, edge, node, put, register, root, skill


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(settings, "AI_MOCK_DELAY_SCALE", 0)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


def run(client, token, **body):
    body.setdefault("message", "hola")
    return client.post("/orchestrator/run", json=body, headers=auth(token))


def events(r):
    return [json.loads(line) for line in r.text.splitlines() if line]


def graph(client, token):
    put(
        client,
        token,
        [
            root(),
            node("a", area="marketing", title="Marketing"),
            node("b", area="legal", title="Legal"),
            node("c", area="crm", title="CRM"),  # disconnected
        ],
        [edge("e1", "orchestrator", "a"), edge("e2", "a", "b")],
    )


class FakeProvider:
    name = "fake"

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    async def stream(self, *, system, messages):
        self.calls.append((system, messages))
        if self.fail:
            raise ProviderError("x")
        yield "ok"


def fake(monkeypatch, **kw):
    p = FakeProvider(**kw)
    monkeypatch.setattr("app.routers.orchestrator.get_provider", lambda: p)
    return p


def test_requires_auth(client):
    assert client.post("/orchestrator/run", json={"message": "x"}).status_code == 401


def test_full_sequence(client):
    t = register(client)
    graph(client, t)
    r = run(client, t, node_ids=["b", "a"])
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-ndjson")
    assert r.headers["cache-control"] == "no-cache"
    evs = events(r)
    assert evs[0].pop("run_id") == r.headers["x-run-id"]
    assert evs[0] == {
        "type": "plan",
        "nodes": [
            {"id": "a", "area": "marketing", "title": "Marketing", "task": None},
            {"id": "b", "area": "legal", "title": "Legal", "task": None},
        ],
        "reason": None,
        "context": [],
    }
    assert evs[-1] == {"type": "summary", "text": "Marketing y Legal completaron su parte."}
    assert evs[-2] == {
        "type": "context",
        "updated": [{"key": "marketing", "title": "Marketing"}, {"key": "legal", "title": "Legal"}],
    }
    body = evs[1:-2]
    for nid, area in [("a", "marketing"), ("b", "legal")]:
        mine = [e for e in body if e["node_id"] == nid]
        assert mine[0]["type"] == "node_start" and mine[-1]["type"] == "node_done"
        deltas = [e["text"] for e in mine[1:-1]]
        assert deltas and all(e["type"] == "node_delta" for e in mine[1:-1])
        assert mine[-1]["text"] == "".join(deltas) == MOCK_RESULTS[area]
    assert [e["node_id"] for e in body if e["type"] == "node_start"] == ["a", "b"]
    assert body[0]["node_id"] == "a" and body[-1]["node_id"] == "b"


def test_planned_only_reachable_leads_for_general_request(client):
    t = register(client)
    nodes = [root()] + [node(f"n{i}", title=f"N{i}") for i in range(5)] + [node("x")]
    put(client, t, nodes, [edge(f"e{i}", "orchestrator", f"n{i}") for i in range(5)])
    plan = events(run(client, t))[0]
    ids = [n["id"] for n in plan["nodes"]]
    assert ids == ["n0", "n1", "n2", "n3"]  # capped, BFS order, never the unreachable one
    assert all(n["task"] for n in plan["nodes"]) and plan["reason"]


def test_planned_general_request_skips_specialists(client):
    t = register(client)
    graph(client, t)  # b (legal) hangs from a (marketing)
    assert [n["id"] for n in events(run(client, t))[0]["nodes"]] == ["a"]


def test_planned_by_keywords_in_dependency_order(client):
    t = register(client)
    graph(client, t)
    plan = events(run(client, t, message="Lanzá la campaña y revisá los términos legales"))[0]
    assert [n["id"] for n in plan["nodes"]] == ["b", "a"]  # legal before marketing


def test_reversed_edge_reaches(client):
    t = register(client)
    put(client, t, [root(), node("b")], [edge("e", "b", "orchestrator")])
    assert events(run(client, t))[0]["nodes"][0]["id"] == "b"


@pytest.mark.parametrize("ids", [["c"], ["zzz"], ["a", "a"], [], ["a", "c"]])
def test_node_ids_validation(client, ids):
    t = register(client)
    graph(client, t)
    r = run(client, t, node_ids=ids)
    assert r.status_code == 422
    assert r.json()["detail"] == "Nodo no disponible"


def test_no_reachable(client):
    t = register(client)
    put(client, t, [root(), node("a")])
    r = run(client, t)
    assert r.status_code == 422
    assert r.json()["detail"] == "No hay subdisciplinas conectadas al orquestador"


def test_message_validation(client):
    t = register(client)
    graph(client, t)
    assert run(client, t, message="   ").status_code == 422
    assert run(client, t, message="x" * 20001).status_code == 422


def test_isolation(client):
    ta, tb = register(client), register(client, "b@example.com")
    graph(client, ta)
    chat = client.post(
        "/chats", json={"title": "t", "messages": []}, headers=auth(ta)
    ).json()
    put(client, tb, [root(), node("z", area="cx", title="CX")], [edge("e", "orchestrator", "z")])
    assert run(client, tb, chat_id=chat["id"]).status_code == 404
    assert [n["id"] for n in events(run(client, tb))[0]["nodes"]] == ["z"]
    assert run(client, tb, node_ids=["a"]).status_code == 422


def test_skills_in_system_prompt(client, monkeypatch):
    t = register(client)
    graph(client, t)
    skill(client, t, "a", name="Tono", content="Hablá formal")
    p = fake(monkeypatch)
    evs = events(run(client, t, node_ids=["a"], message="pedido"))
    assert evs[-1]["type"] == "summary"
    system, msgs = p.calls[0]
    assert "Tono" in system and "Hablá formal" in system
    assert msgs[-1] == {"role": "user", "content": "pedido"}


def test_history(client, monkeypatch):
    t = register(client)
    graph(client, t)
    msgs = [
        {"role": "orchestrator", "content": "bienvenido"},
        {"role": "user", "content": "uno"},
        {"role": "discipline", "content": "res", "label": "Legal"},
        {"role": "orchestrator", "content": "resumen"},
        {"role": "user", "content": "nuevo"},
    ]
    chat = client.post("/chats", json={"title": "t", "messages": msgs}, headers=auth(t)).json()
    p = fake(monkeypatch)
    run(client, t, node_ids=["a"], message="nuevo", chat_id=chat["id"])
    assert p.calls[0][1] == [
        {"role": "user", "content": "uno"},
        {"role": "assistant", "content": "Legal: res\n\nresumen"},
        {"role": "user", "content": "nuevo"},
    ]
    monkeypatch.setattr(settings, "AI_HISTORY_LIMIT", 2)
    run(client, t, node_ids=["a"], message="nuevo", chat_id=chat["id"])
    assert p.calls[1][1] == [{"role": "user", "content": "nuevo"}]


def m(role, content, label=None):
    return SimpleNamespace(role=role, content=content, label=label)


def test_history_unit():
    out = _history(
        [m("orchestrator", "hi"), m("user", "a"), m("user", "b"), m("discipline", "r", "L"),
         m("orchestrator", "s")],
        "c",
        20,
    )
    assert out == [
        {"role": "user", "content": "a\n\nb"},
        {"role": "assistant", "content": "L: r\n\ns"},
        {"role": "user", "content": "c"},
    ]
    assert _history([], "c", 20) == [{"role": "user", "content": "c"}]
    assert _history([m("user", "c")], "c", 20) == [{"role": "user", "content": "c"}]


def test_provider_error_event(client, monkeypatch):
    t = register(client)
    graph(client, t)
    fake(monkeypatch, fail=True)
    evs = events(run(client, t, node_ids=["a"]))
    assert evs[0]["type"] == "plan"
    assert evs[-1] == {"type": "error", "message": "x"}


def test_unexpected_error_event(client, monkeypatch):
    t = register(client)
    graph(client, t)

    class Boom(FakeProvider):
        async def stream(self, *, system, messages):
            raise RuntimeError("secret")
            yield

    monkeypatch.setattr("app.routers.orchestrator.get_provider", lambda: Boom())
    evs = events(run(client, t, node_ids=["a"]))
    assert evs[-1] == {"type": "error", "message": "Ocurrió un error, intentá de nuevo"}


def test_config_error_single_event(client, monkeypatch):
    t = register(client)
    graph(client, t)

    def boom():
        raise ProviderConfigError("falta la key")

    monkeypatch.setattr("app.routers.orchestrator.get_provider", boom)
    r = run(client, t)
    assert r.status_code == 200
    assert events(r) == [{"type": "error", "message": "falta la key"}]
