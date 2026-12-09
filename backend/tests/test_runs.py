import json

import pytest

from app.ai import planner
from app.config import settings
from tests.test_orchestrator import auth, edge, node, put, register, root
from tests.test_run import events, graph, run


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(settings, "AI_MOCK_DELAY_SCALE", 0)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


class Scripted:
    """Fake real provider: the planner call gets `plan`, every other call `answer`."""

    name = "fake"
    model_reported = "fake-2026-12"

    def __init__(self, plan, answer="entregable", fail=False):
        self.plan, self.answer, self.fail = plan, answer, fail

    async def stream(self, *, system, messages):
        if system.startswith(planner.PLANNER_TAG):
            yield self.plan
            return
        if self.fail:
            from app.ai import ProviderError

            raise ProviderError("se cortó")
        yield self.answer


def real(monkeypatch, provider):
    monkeypatch.setattr(settings, "AI_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "gpt-6.1-terra")
    monkeypatch.setattr("app.routers.orchestrator.get_provider", lambda: provider)


def runs(client, token, **params):
    r = client.get("/runs", params=params, headers=auth(token))
    assert r.status_code == 200
    return r.json()


def plan_json(*assignments, reply=None):
    return json.dumps(
        {
            "reason": "porque sí",
            "assignments": [{"node_id": n, "task": f"tarea {n}"} for n in assignments],
            "reply": reply,
        }
    )


def test_requires_auth(client):
    assert client.get("/runs").status_code == 401


def test_mock_run_is_recorded(client):
    t = register(client)
    graph(client, t)
    r = run(client, t, message="Lanzá la campaña y revisá los términos legales")
    evs = events(r)
    assert evs[-1]["type"] == "summary"
    [rec] = runs(client, t)
    assert rec["id"] == r.headers["x-run-id"] == evs[0]["run_id"]
    assert rec["status"] == "completed" and rec["error"] is None
    assert rec["plan_source"] == "mock"
    assert rec["provider"] == "mock" and rec["model"] == "mock"
    assert rec["model_reported"] == "mock"
    assert rec["persist_context"] is True and rec["intervention"] is False
    assert rec["summary"] == evs[-1]["text"]
    assert rec["started_at"] <= rec["planned_at"] <= rec["finished_at"]
    assert [(n["node_id"], n["area"], n["parent_id"]) for n in rec["nodes"]] == [
        ("b", "legal", "a"),
        ("a", "marketing", "orchestrator"),
    ]
    for n in rec["nodes"]:
        assert n["task"] and n["output"]
        assert rec["planned_at"] <= n["started_at"] <= n["finished_at"] <= rec["finished_at"]
    assert len(rec["graph_hash"]) == len(rec["context_hash"]) == 64


def test_model_plan_recorded(client, monkeypatch):
    t = register(client)
    graph(client, t)
    real(monkeypatch, Scripted(plan_json("b")))
    evs = events(run(client, t, message="pedido", persist_context=False))
    assert evs[-1]["type"] == "summary"
    [rec] = runs(client, t)
    assert rec["plan_source"] == "model" and rec["plan_reason"] == "porque sí"
    assert rec["plan_raw"] == plan_json("b")
    assert rec["model"] == "gpt-6.1-terra" and rec["model_reported"] == "fake-2026-12"
    assert [(n["node_id"], n["task"], n["output"]) for n in rec["nodes"]] == [
        ("b", "tarea b", "entregable")
    ]


def test_fallback_recorded(client, monkeypatch):
    t = register(client)
    graph(client, t)
    real(monkeypatch, Scripted("esto no es JSON"))
    run(client, t, message="revisá los términos legales", persist_context=False)
    [rec] = runs(client, t)
    assert rec["plan_source"] == "fallback"
    assert rec["plan_raw"] == "esto no es JSON"
    assert [n["node_id"] for n in rec["nodes"]] == ["b"]
    assert rec["status"] == "completed"


def test_reply_without_assignments_recorded(client, monkeypatch):
    t = register(client)
    graph(client, t)
    real(monkeypatch, Scripted(plan_json(reply="Hola, soy el orquestador")))
    evs = events(run(client, t, message="hola", persist_context=False))
    assert evs[-1] == {"type": "summary", "text": "Hola, soy el orquestador"}
    [rec] = runs(client, t)
    assert rec["plan_source"] == "reply" and rec["nodes"] == []
    assert rec["reply"] == "Hola, soy el orquestador"


def test_explicit_nodes_recorded(client):
    t = register(client)
    graph(client, t)
    run(client, t, node_ids=["a"])
    assert runs(client, t)[0]["plan_source"] == "explicit"


def test_provider_error_recorded(client, monkeypatch):
    t = register(client)
    graph(client, t)
    real(monkeypatch, Scripted(plan_json("a", "b"), fail=True))
    evs = events(run(client, t, persist_context=False))
    assert evs[-1] == {"type": "error", "message": "se cortó"}
    [rec] = runs(client, t)
    assert rec["status"] == "error" and rec["error"] == "se cortó"
    assert rec["finished_at"] is not None and rec["summary"] is None
    first, second = rec["nodes"]
    assert first["started_at"] and first["finished_at"] is None and first["output"] is None
    assert second["started_at"] is None


def test_evaluation_mode_keeps_context(client):
    t = register(client)
    graph(client, t)
    h = auth(t)
    client.put("/orchestrator/context/org", json={"content": "Startup de prueba"}, headers=h)
    before = client.get("/orchestrator/context", headers=h).json()
    for rep in (1, 2):
        evs = events(
            run(
                client,
                t,
                message="Lanzá la campaña",
                persist_context=False,
                bank_task_id="MKT-01",
                repetition=rep,
            )
        )
        assert evs[-1]["type"] == "summary"
        assert all(e["type"] != "context" for e in evs)
    assert client.get("/orchestrator/context", headers=h).json() == before
    recs = runs(client, t, bank_task_id="MKT-01")
    assert [(r["bank_task_id"], r["repetition"], r["persist_context"]) for r in recs] == [
        ("MKT-01", 1, False),
        ("MKT-01", 2, False),
    ]
    assert recs[0]["context_hash"] == recs[1]["context_hash"]
    assert recs[0]["graph_hash"] == recs[1]["graph_hash"]
    # An ordinary run still curates the memory.
    evs = events(run(client, t, message="Lanzá la campaña"))
    assert any(e["type"] == "context" for e in evs)
    assert len(runs(client, t, bank_only=True)) == 2
    assert len(runs(client, t)) == 3


@pytest.mark.parametrize(
    "extra", [{"bank_task_id": "con espacios"}, {"bank_task_id": ""}, {"repetition": 0}]
)
def test_evaluation_fields_validation(client, extra):
    t = register(client)
    graph(client, t)
    assert run(client, t, **extra).status_code == 422


def test_follow_up_marks_intervention(client):
    t = register(client)
    graph(client, t)
    h = auth(t)
    chat = client.post("/chats", json={"title": "t", "messages": []}, headers=h).json()
    other = client.post("/chats", json={"title": "o", "messages": []}, headers=h).json()
    run(client, t, message="uno", chat_id=chat["id"])
    run(client, t, message="otro", chat_id=other["id"])
    assert [r["intervention"] for r in runs(client, t)] == [False, False]
    run(client, t, message="corregí esto", chat_id=chat["id"])
    first, untouched, follow = runs(client, t)
    assert first["intervention"] is True
    assert untouched["intervention"] is False and follow["intervention"] is False
    assert [r["id"] for r in runs(client, t, chat_id=chat["id"])] == [first["id"], follow["id"]]
    # The observer can correct it either way.
    r = client.patch(f"/runs/{first['id']}", json={"intervention": False}, headers=h)
    assert r.status_code == 200 and r.json()["intervention"] is False
    assert client.get(f"/runs/{first['id']}", headers=h).json()["intervention"] is False


def test_isolation(client):
    ta, tb = register(client), register(client, "b@example.com")
    graph(client, ta)
    run(client, ta)
    [rec] = runs(client, ta)
    assert runs(client, tb) == []
    assert client.get(f"/runs/{rec['id']}", headers=auth(tb)).status_code == 404
    r = client.patch(f"/runs/{rec['id']}", json={"intervention": True}, headers=auth(tb))
    assert r.status_code == 404


def test_graph_limit_14_agents(client):
    t = register(client)
    leads = [node(f"l{i}", area="marketing", title=f"L{i}") for i in range(6)]
    specs = [node(f"s{i}", area="marketing", title=f"S{i}") for i in range(8)]
    edges = [edge(f"el{i}", "orchestrator", f"l{i}") for i in range(6)]
    edges += [edge(f"es{i}", f"l{i % 6}", f"s{i}") for i in range(8)]
    assert put(client, t, [root(), *leads, *specs], edges).status_code == 200
    r = put(client, t, [root(), *leads, *specs, node("x")], edges)
    assert r.status_code == 422
    assert r.json()["detail"] == "El espacio de trabajo admite hasta 14 agentes"


def test_graph_two_levels(client):
    t = register(client)
    nodes = [root(), node("a"), node("b"), node("c")]
    ok = [edge("e1", "orchestrator", "a"), edge("e2", "a", "b")]
    assert put(client, t, nodes, ok).status_code == 200
    r = put(client, t, nodes, [*ok, edge("e3", "b", "c")])
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "La jerarquía admite dos niveles: líderes de área y sus especialistas"
    )
    # Reversed edge direction counts the same; a shortcut to the orchestrator is fine.
    assert put(client, t, nodes, [*ok, edge("e3", "c", "b"), edge("e4", "c", "orchestrator")]).status_code == 200
