import json

import pytest

from app.ai import ProviderError
from app.ai.builder import BUILDER_TAG, FALLBACK_REPLY, MAX_NODES, builder_turns, parse_reply
from app.config import settings
from app.schemas import BuilderMessage
from tests.test_orchestrator import auth, register

PROPOSAL = {
    "name": "Tienda online",
    "summary": "Vende ropa por Instagram.",
    "nodes": [
        {"key": "mkt", "parent": None, "area": "marketing", "title": "Marketing",
         "color": "pink", "purpose": "Coordina.", "skill": "Tono juvenil."},
        {"key": "mkt-ig", "parent": "mkt", "area": "marketing", "title": "Instagram",
         "color": "pink", "purpose": "Copy para posts.", "skill": None},
        {"key": "legal", "parent": None, "area": "legal", "title": "Legal", "color": None,
         "purpose": "Términos.", "skill": None},
    ],
}


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(settings, "AI_MOCK_DELAY_SCALE", 0)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


class FakeProvider:
    name = "fake"

    def __init__(self, text="", fail=False):
        self.text, self.fail, self.calls = text, fail, []

    async def stream(self, *, system, messages):
        self.calls.append((system, messages))
        if self.fail:
            raise ProviderError("Se alcanzó el límite de uso del proveedor de IA")
        yield self.text


def fake(monkeypatch, **kw):
    p = FakeProvider(**kw)
    monkeypatch.setattr("app.routers.builder.get_provider", lambda: p)
    return p


def chat(client, token, messages):
    return client.post("/orchestrator/builder", json={"messages": messages}, headers=auth(token))


def test_requires_auth(client):
    r = client.post("/orchestrator/builder", json={"messages": [{"role": "user", "content": "x"}]})
    assert r.status_code == 401


def test_mock_returns_valid_proposal(client):
    r = chat(client, register(client), [{"role": "user", "content": "Una cafetería"}])
    assert r.status_code == 200
    body = r.json()
    assert body["reply"]
    nodes = body["proposal"]["nodes"]
    assert [(n["key"], n["parent"]) for n in nodes] == [
        ("mkt", None), ("mkt-redes", "mkt"), ("mkt-email", "mkt"), ("ac", None), ("legal", None),
    ]


def test_real_provider_shape_and_prompt(client, monkeypatch):
    p = fake(monkeypatch, text=json.dumps({"reply": "Listo", "proposal": PROPOSAL}))
    t = register(client)
    r = chat(client, t, [
        {"role": "user", "content": "Tengo una tienda"},
        {"role": "assistant", "content": "¿Qué vendés?"},
        {"role": "user", "content": "Ropa"},
    ])
    assert r.status_code == 200
    assert r.json() == {"reply": "Listo", "proposal": PROPOSAL}
    system, turns = p.calls[0]
    assert system.startswith(BUILDER_TAG)
    for area in ("marketing", "legal", "crm", "bm", "cx", "ac"):
        assert f"- {area} (" in system
    assert [t["role"] for t in turns] == ["user", "assistant", "user"]
    assert json.loads(turns[1]["content"]) == {"reply": "¿Qué vendés?", "proposal": None}


def test_plain_text_answer_is_reply(client, monkeypatch):
    fake(monkeypatch, text="¿Para qué tipo de tareas lo vas a usar?")
    r = chat(client, register(client), [{"role": "user", "content": "hola"}])
    assert r.json() == {"reply": "¿Para qué tipo de tareas lo vas a usar?", "proposal": None}


def test_provider_error_is_502(client, monkeypatch):
    fake(monkeypatch, fail=True)
    r = chat(client, register(client), [{"role": "user", "content": "hola"}])
    assert r.status_code == 502
    assert r.json()["detail"] == "Se alcanzó el límite de uso del proveedor de IA"


def test_needs_a_user_turn_last(client, monkeypatch):
    p = fake(monkeypatch, text="x")
    t = register(client)
    r = chat(client, t, [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}])
    assert r.status_code == 422 and p.calls == []
    assert chat(client, t, []).status_code == 422


def test_parse_fenced_json_and_filters_untrusted_nodes():
    raw = {
        "reply": "Acá va",
        "proposal": {
            "name": "  X  ",
            "nodes": [
                {"area": "hacking", "title": "Nope"},
                {"area": "crm", "title": "", "color": "black", "skill": "   "},
                "not a node",
            ]
            + [{"area": "cx", "title": f"CX {i}"} for i in range(20)],
        },
    }
    reply, proposal = parse_reply("```json\n" + json.dumps(raw) + "\n```")
    assert reply == "Acá va"
    assert proposal.name == "X" and len(proposal.nodes) == MAX_NODES
    crm = proposal.nodes[0]
    assert (crm.area, crm.title, crm.color, crm.skill) == ("crm", "CRM", None, None)
    assert crm.key == "n1" and crm.parent is None


def test_parse_edge_cases():
    assert parse_reply("hola") == ("hola", None)
    assert parse_reply('{"reply": "sin nodos", "proposal": {"nodes": []}}') == ("sin nodos", None)
    reply, proposal = parse_reply(json.dumps({"proposal": PROPOSAL}))
    assert reply == FALLBACK_REPLY and proposal.name == "Tienda online"
    long_skill = {"area": "bm", "title": "BM", "skill": "a" * 20000}
    _, p = parse_reply(json.dumps({"reply": "r", "proposal": {"nodes": [long_skill]}}))
    assert len(p.nodes[0].skill) == 8000 and p.name == "Mi orquestador"


def test_turns_merge_and_start_with_user():
    msgs = [
        BuilderMessage(role="assistant", content="Hola, ¿qué armamos?"),
        BuilderMessage(role="user", content="a"),
        BuilderMessage(role="user", content="b"),
        BuilderMessage(role="assistant", content="ok", proposal=PROPOSAL),
        BuilderMessage(role="user", content="  "),
        BuilderMessage(role="user", content="cambiá legal por crm"),
    ]
    turns = builder_turns(msgs)
    assert [t["role"] for t in turns] == ["user", "assistant", "user"]
    assert turns[0]["content"] == "a\n\nb"
    assert json.loads(turns[1]["content"])["proposal"]["name"] == "Tienda online"


def _tree(nodes):
    raw = {"reply": "r", "proposal": {"name": "T", "nodes": nodes}}
    return [(n.key, n.parent) for n in parse_reply(json.dumps(raw))[1].nodes]


def n(key, parent=None, area="marketing"):
    return {"key": key, "parent": parent, "area": area, "title": key}


def test_tree_is_two_levels_and_grouped():
    assert _tree([
        n("a"),
        n("b"),
        n("a1", "a"),
        n("a1x", "a1"),  # grandchild: hangs from the lead instead
        n("b1", "b"),
        n("ghost", "nope"),  # unknown parent: becomes a lead
        n("self", "self"),  # its own parent: lead
    ]) == [
        ("a", None), ("a1", "a"), ("a1x", "a"),
        ("b", None), ("b1", "b"),
        ("ghost", None), ("self", None),
    ]


def test_tree_cycles_and_duplicate_keys():
    assert _tree([n("x", "y"), n("y", "x"), n("z", "x")]) == [("x", None), ("y", None), ("z", None)]
    assert _tree([n("k"), n("k", "k"), n(None, "k")]) == [("k", None), ("k-2", "k"), ("n3", "k")]
