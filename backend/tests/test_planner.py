import json

import pytest

from app.ai import planner
from app.ai.planner import Candidate
from app.config import settings
from tests.test_orchestrator import auth, edge, node, put, register, root, skill
from tests.test_run import events, run


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(settings, "AI_MOCK_DELAY_SCALE", 0)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


TEAM = [
    Candidate("bm", "bm", "Modelo de Negocio"),
    Candidate("mkt", "marketing", "Marketing"),
    Candidate("ig", "marketing", "Contenido para Instagram", lead="Marketing"),
    Candidate("mail", "marketing", "Email marketing", lead="Marketing"),
    Candidate("legal", "legal", "Legal"),
]


def ids(plan):
    return [a.node_id for a in plan.assignments]


# --- keyword routing (mock / fallback) ---


def test_keyword_specialist_beats_lead():
    assert ids(planner.keyword_plan("Armá 5 posts para Instagram", TEAM)) == ["ig"]


def test_keyword_area_goes_to_lead():
    assert ids(planner.keyword_plan("Necesito una campaña de publicidad", TEAM)) == ["mkt"]


def test_keyword_dependency_order():
    plan = planner.keyword_plan("Definí el pricing y armá la campaña de lanzamiento", TEAM)
    assert ids(plan) == ["bm", "mkt"]
    assert all(a.task for a in plan.assignments)


def test_keyword_general_request_goes_to_leads():
    assert ids(planner.keyword_plan("Ayudame con mi emprendimiento", TEAM)) == [
        "bm", "legal", "mkt",
    ]


# --- model plan parsing ---


def test_parse_plan_validates():
    text = json.dumps(
        {
            "reason": "r",
            "assignments": [
                {"node_id": "zzz", "task": "x"},
                {"node_id": "bm", "task": " precio "},
                {"node_id": "bm", "task": "dup"},
                {"node_id": "ig"},
                "basura",
                {"node_id": "mkt", "task": "a"},
                {"node_id": "legal", "task": "b"},
                {"node_id": "mail", "task": "c"},
            ],
        }
    )
    plan = planner.parse_plan("Acá va:\n" + text, TEAM)
    assert [(a.node_id, a.task) for a in plan.assignments] == [
        ("bm", "precio"), ("ig", None), ("mkt", "a"), ("legal", "b"),
    ]
    assert plan.reason == "r" and plan.reply is None


def test_parse_plan_direct_reply_and_garbage():
    plan = planner.parse_plan('{"assignments": [], "reply": "¡Hola!"}', TEAM)
    assert plan.assignments == [] and plan.reply == "¡Hola!"
    assert planner.parse_plan("no es json", TEAM) is None
    assert planner.parse_plan('{"assignments": [{"node_id": "zzz"}]}', TEAM) is None


def test_node_turns():
    turns = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
             {"role": "user", "content": "pedido"}]
    assert planner.node_turns(turns, "pedido", None, []) == turns
    out = planner.node_turns(turns, "pedido", "Hacé X", [("BM", "Suscripción")])
    assert out[:2] == turns[:2]
    last = out[-1]["content"]
    assert "Pedido del usuario: pedido" in last and "Hacé X" in last
    assert "## BM\nSuscripción" in last


def test_planner_system_lists_team_and_context():
    team = [Candidate("ig", "marketing", "Instagram", lead="Marketing",
                      skills=[("Tono", "Hablá " * 200)])]
    system = planner.planner_system(team, "CTX")
    assert system.startswith(planner.PLANNER_TAG)
    assert 'node_id "ig"' in system and 'especialista bajo "Marketing"' in system
    assert "Skill «Tono»" in system and "CTX" in system
    assert "Hablá " * 200 not in system  # skills are excerpted


# --- end to end with a (fake) real model ---


class Model:
    """Answers as the planner with `plan`, and as each node with its title."""

    name = "fake"

    def __init__(self, plan):
        self.plan = plan
        self.calls = []

    async def stream(self, *, system, messages):
        self.calls.append((system, messages))
        if system.startswith(planner.PLANNER_TAG):
            yield self.plan if isinstance(self.plan, str) else json.dumps(self.plan)
        elif system.startswith("Sos parte de un equipo"):
            yield "resultado de " + system.split("Tu rol: ")[1].split(".")[0]
        else:
            yield "SIN_CAMBIOS"


def team_graph(client, token):
    put(
        client,
        token,
        [
            root(),
            node("bm", area="bm", title="Modelo de Negocio"),
            node("mkt", area="marketing", title="Marketing"),
            node("ig", area="marketing", title="Contenido para Instagram"),
        ],
        [edge("e1", "orchestrator", "bm"), edge("e2", "orchestrator", "mkt"),
         edge("e3", "mkt", "ig")],
    )


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "claude")

    def make(plan):
        m = Model(plan)
        monkeypatch.setattr("app.routers.orchestrator.get_provider", lambda: m)
        return m

    return make


def test_model_plan_drives_run(client, model):
    t = register(client)
    team_graph(client, t)
    skill(client, t, "ig", name="Tono IG", content="Cercano y con emojis")
    m = model({
        "reason": "Primero el modelo, después los posts.",
        "assignments": [
            {"node_id": "bm", "task": "Definí precio y propuesta de valor"},
            {"node_id": "ig", "task": "Armá 3 posts usando ese precio"},
        ],
    })
    evs = events(run(client, t, message="Quiero lanzar con posts en Instagram"))
    assert evs[0]["nodes"] == [
        {"id": "bm", "area": "bm", "title": "Modelo de Negocio",
         "task": "Definí precio y propuesta de valor"},
        {"id": "ig", "area": "marketing", "title": "Contenido para Instagram",
         "task": "Armá 3 posts usando ese precio"},
    ]
    assert evs[0]["reason"] == "Primero el modelo, después los posts."
    assert [e["node_id"] for e in evs if e["type"] == "node_start"] == ["bm", "ig"]

    plan_system, plan_turns = m.calls[0]
    assert 'node_id "ig"' in plan_system and "Tono IG" in plan_system
    assert plan_turns[-1]["content"] == "Quiero lanzar con posts en Instagram"

    nodes = [(s, msgs) for s, msgs in m.calls if s.startswith("Sos parte de un equipo")]
    first, second = nodes[0][1][-1]["content"], nodes[1][1][-1]["content"]
    assert "Definí precio y propuesta de valor" in first and "compañeros" not in first
    assert "Armá 3 posts usando ese precio" in second
    assert "## Modelo de Negocio\nresultado de Modelo de Negocio" in second  # chained result


def test_model_direct_reply_runs_no_node(client, model):
    t = register(client)
    team_graph(client, t)
    model({"reason": "Es un saludo.", "assignments": [], "reply": "¡Hola! ¿En qué te ayudo?"})
    evs = events(run(client, t, message="hola"))
    assert evs[0]["nodes"] == [] and evs[0]["reason"] == "Es un saludo."
    assert not [e for e in evs if e["type"].startswith("node_")]
    assert evs[-1] == {"type": "summary", "text": "¡Hola! ¿En qué te ayudo?"}


def test_model_garbage_falls_back_to_keywords(client, model):
    t = register(client)
    team_graph(client, t)
    model("no sé, que lo haga marketing")
    evs = events(run(client, t, message="Armá contenido para Instagram"))
    assert [n["id"] for n in evs[0]["nodes"]] == ["ig"]
    assert evs[-1]["type"] == "summary"


def test_explicit_node_ids_skip_planning(client, model):
    t = register(client)
    team_graph(client, t)
    m = model({"assignments": [{"node_id": "bm", "task": "x"}]})
    evs = events(run(client, t, node_ids=["mkt"]))
    assert [n["id"] for n in evs[0]["nodes"]] == ["mkt"]
    assert not any(s.startswith(planner.PLANNER_TAG) for s, _ in m.calls)


def test_planning_error_event(client, model, monkeypatch):
    from app.ai import ProviderError

    t = register(client)
    team_graph(client, t)

    class Down(Model):
        async def stream(self, *, system, messages):
            raise ProviderError("caído")
            yield

    monkeypatch.setattr("app.routers.orchestrator.get_provider", lambda: Down(None))
    assert events(run(client, t)) == [{"type": "error", "message": "caído"}]
    assert client.get("/orchestrator", headers=auth(t)).status_code == 200
