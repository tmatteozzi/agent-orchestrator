import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import Orchestrator, Skill
from tests.conftest import TestingSession


def register(client, email="a@example.com"):
    r = client.post("/auth/register", json={"email": email, "password": "supersecret"})
    return r.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def node(id, x=0, y=0, type="subdiscipline", area="ventas", title="Ventas"):
    if type == "orchestrator":
        area = title = None
    return {"id": id, "type": type, "area": area, "title": title, "position": {"x": x, "y": y}}


def root():
    return node("orchestrator", type="orchestrator")


def edge(id, source, target, sh=None, th=None):
    return {"id": id, "source": source, "target": target, "source_handle": sh, "target_handle": th}


def put(client, token, nodes, edges=()):
    return client.put(
        "/orchestrator/graph", json={"nodes": nodes, "edges": list(edges)}, headers=auth(token)
    )


def skill(client, token, node_id, name="s", content="hola"):
    return client.post(
        f"/orchestrator/nodes/{node_id}/skills",
        json={"name": name, "content": content},
        headers=auth(token),
    )


def test_requires_auth(client):
    sid = "00000000-0000-0000-0000-000000000000"
    for method, path in [
        ("get", "/orchestrator"),
        ("put", "/orchestrator/graph"),
        ("get", "/orchestrator/nodes/x/skills"),
        ("post", "/orchestrator/nodes/x/skills"),
        ("delete", f"/orchestrator/nodes/x/skills/{sid}"),
    ]:
        assert getattr(client, method)(path).status_code == 401


def test_one_orchestrator_per_user(client):
    t = register(client)
    r1 = client.get("/orchestrator", headers=auth(t)).json()
    r2 = client.get("/orchestrator", headers=auth(t)).json()
    assert r1["id"] == r2["id"]
    assert len(r1["nodes"]) == 1 and r1["edges"] == []
    n = r1["nodes"][0]
    assert n["id"] == "orchestrator" and n["type"] == "orchestrator"
    assert n["area"] is None and n["title"] is None
    assert n["position"] == {"x": 0, "y": 0} and n["skills"] == []


def test_unique_orchestrator_per_user_in_db(client):
    t = register(client)
    orch_id = client.get("/orchestrator", headers=auth(t)).json()["id"]
    with TestingSession() as db:
        user_id = db.scalar(select(Orchestrator.user_id).where(Orchestrator.id == orch_id))
        db.add(Orchestrator(user_id=user_id))
        with pytest.raises(IntegrityError):
            db.commit()


def test_isolation_graph_and_skills(client):
    a, b = register(client, "a@example.com"), register(client, "b@example.com")
    put(client, a, [root(), node("ventas-1")])
    sk = skill(client, a, "ventas-1").json()
    ga = client.get("/orchestrator", headers=auth(a)).json()
    gb = client.get("/orchestrator", headers=auth(b)).json()
    assert ga["id"] != gb["id"] and len(gb["nodes"]) == 1
    assert client.get("/orchestrator/nodes/ventas-1/skills", headers=auth(b)).status_code == 404
    assert skill(client, b, "ventas-1").status_code == 404
    r = client.delete(f"/orchestrator/nodes/ventas-1/skills/{sk['id']}", headers=auth(b))
    assert r.status_code == 404
    assert len(client.get("/orchestrator/nodes/ventas-1/skills", headers=auth(a)).json()) == 1


def test_save_and_reload_graph(client):
    t = register(client)
    nodes = [
        node("ventas-2", 10.5, -3, area="ventas", title="B"),
        root(),
        node("ops-1", 200, 300, area="ops", title="A"),
    ]
    edges = [
        edge("e1", "orchestrator", "ventas-2", "right", "left"),
        edge("e2", "orchestrator", "ops-1"),
    ]
    r = put(client, t, nodes, edges)
    assert r.status_code == 200
    got = client.get("/orchestrator", headers=auth(t)).json()
    assert [n["id"] for n in got["nodes"]] == ["ventas-2", "orchestrator", "ops-1"]
    assert got["nodes"][0]["position"] == {"x": 10.5, "y": -3}
    assert got["nodes"][0]["area"] == "ventas" and got["nodes"][0]["title"] == "B"
    assert got["nodes"][2]["area"] == "ops"
    e1 = next(e for e in got["edges"] if e["id"] == "e1")
    assert e1 == edges[0]
    e2 = next(e for e in got["edges"] if e["id"] == "e2")
    assert e2["source_handle"] is None and e2["target_handle"] is None


def test_second_put_keeps_skills_of_surviving_nodes(client):
    t = register(client)
    put(client, t, [root(), node("ventas-1")])
    skill(client, t, "ventas-1")
    r = put(client, t, [root(), node("ventas-1", 50, 60, title="Renombrada")])
    n = r.json()["nodes"][1]
    assert n["title"] == "Renombrada" and n["position"] == {"x": 50, "y": 60}
    assert len(n["skills"]) == 1


@pytest.mark.parametrize(
    "nodes,edges",
    [
        ([node("ventas-1")], []),
        ([root(), node("ventas-1")], [edge("e1", "orchestrator", "nope")]),
        ([root(), node("ventas-1"), node("ventas-1")], []),
        ([root(), node("ventas-1")], [edge("e1", "orchestrator", "ventas-1")] * 2),
        ([root(), node("ventas-1", title=None)], []),
        ([root(), node("ventas-1", area=None)], []),
        ([root(), node("ventas-1", title="x" * 201)], []),
        ([root(), node("ventas-1", x=float("inf"))], []),
    ],
)
def test_graph_validation(client, nodes, edges):
    t = register(client)
    try:
        r = put(client, t, nodes, edges)
    except ValueError:  # JSON no admite inf
        return
    assert r.status_code == 422


def test_graph_validation_messages(client):
    t = register(client)
    assert put(client, t, [node("v")]).json() == {"detail": "Falta el nodo orquestador"}
    r = put(client, t, [root(), node("v"), node("v")])
    assert r.json() == {"detail": "Ids duplicados"}
    r = put(client, t, [root()], [edge("e", "orchestrator", "zz")])
    assert r.json() == {"detail": "Arista con nodo inexistente"}
    assert put(client, t, [root(), node("v", title=None)]).json() == {"detail": "Datos inválidos"}


def test_skills_crud(client):
    t = register(client)
    put(client, t, [root(), node("ventas-1")])
    r = skill(client, t, "ventas-1", name="  Mi skill  ", content="contenido")
    assert r.status_code == 201
    s = r.json()
    assert s["name"] == "Mi skill" and s["node_id"] == "ventas-1" and s["content"] == "contenido"
    skill(client, t, "ventas-1", name="otra")
    lst = client.get("/orchestrator/nodes/ventas-1/skills", headers=auth(t)).json()
    assert [x["name"] for x in lst] == ["Mi skill", "otra"]
    assert skill(client, t, "ventas-1", name="   ").status_code == 422
    assert skill(client, t, "ventas-1", content="").status_code == 422
    path = f"/orchestrator/nodes/ventas-1/skills/{s['id']}"
    assert client.delete(path, headers=auth(t)).status_code == 204
    r = client.delete(path, headers=auth(t))
    assert r.status_code == 404 and r.json() == {"detail": "Skill no encontrada"}
    assert len(client.get("/orchestrator/nodes/ventas-1/skills", headers=auth(t)).json()) == 1


def test_skill_too_large(client):
    t = register(client)
    put(client, t, [root(), node("ventas-1")])
    assert skill(client, t, "ventas-1", content="a" * 200 * 1024).status_code == 201
    r = skill(client, t, "ventas-1", content="a" * (200 * 1024 + 1))
    assert r.status_code == 422 and r.json() == {"detail": "La skill supera el máximo de 200 KB"}


def test_skill_unknown_node(client):
    t = register(client)
    client.get("/orchestrator", headers=auth(t))
    r = skill(client, t, "nope")
    assert r.status_code == 404 and r.json() == {"detail": "Nodo no encontrado"}
    assert client.get("/orchestrator/nodes/nope/skills", headers=auth(t)).status_code == 404


def test_removing_node_deletes_skills_and_edges(client):
    t = register(client)
    put(client, t, [root(), node("v1"), node("v2")], [edge("e1", "orchestrator", "v1")])
    skill(client, t, "v1")
    skill(client, t, "v2")
    r = put(client, t, [root(), node("v2")])
    assert [n["id"] for n in r.json()["nodes"]] == ["orchestrator", "v2"]
    assert r.json()["edges"] == []
    assert client.get("/orchestrator/nodes/v1/skills", headers=auth(t)).status_code == 404
    with TestingSession() as db:
        assert db.scalar(select(func.count()).select_from(Skill).where(Skill.node_id == "v1")) == 0
        assert db.scalar(select(func.count()).select_from(Skill).where(Skill.node_id == "v2")) == 1


def test_node_color_roundtrip(client):
    t = register(client)
    n = node("n1")
    n["color"] = "red"
    assert put(client, t, [root(), n]).status_code == 200
    got = {x["id"]: x for x in client.get("/orchestrator", headers=auth(t)).json()["nodes"]}
    assert got["n1"]["color"] == "red"
    assert got["orchestrator"]["color"] is None
    n["color"] = None
    assert put(client, t, [root(), n]).status_code == 200
    got = {x["id"]: x for x in client.get("/orchestrator", headers=auth(t)).json()["nodes"]}
    assert got["n1"]["color"] is None


@pytest.mark.parametrize("bad", ["magenta", "#ff0000", ""])
def test_node_color_invalid(client, bad):
    t = register(client)
    n = node("n1")
    n["color"] = bad
    assert put(client, t, [root(), n]).status_code == 422
