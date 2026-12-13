"""Load the reference hierarchy (a flow file) into an account.

    python -m eval.load_flow --flujo eval/flujo_referencia.json

Replaces the account's whole graph with the file's: the orchestrator, one lead
per area hanging from it and the specialists hanging from their lead. Every node
gets its area's default skill (as the canvas does when a node is created) plus
the node's own skills; skills already on those nodes are removed first, so
loading twice leaves the same team. Refuses to change an account that already
has bank runs (the team is a controlled variable) unless --forzar.
"""

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError, model_validator

from eval.bank import Area
from eval.client import DEFAULT_API, Api, ApiError, utf8_output

MAX_AGENTS = 14
LEAD_Y, SPECIALIST_Y, GAP_X = 220, 440, 320


class SkillDef(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)


class NodeDef(BaseModel):
    id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    area: Area
    titulo: str = Field(min_length=1, max_length=200)
    lider: str | None = None
    skills: list[SkillDef] = Field(default_factory=list)


class Flow(BaseModel):
    nombre: str = ""
    descripcion: str = ""
    skills_por_area: dict[Area, SkillDef] = Field(default_factory=dict)
    nodos: list[NodeDef] = Field(min_length=1, max_length=MAX_AGENTS)

    @model_validator(mode="after")
    def _hierarchy(self) -> "Flow":
        by_id = {n.id: n for n in self.nodos}
        if len(by_id) != len(self.nodos):
            raise ValueError("ids de nodo repetidos")
        if "orchestrator" in by_id:
            raise ValueError("'orchestrator' es el id reservado del orquestador")
        for n in self.nodos:
            if n.lider is None:
                continue
            lead = by_id.get(n.lider)
            if lead is None:
                raise ValueError(f"{n.id}: el líder {n.lider} no existe")
            if lead.lider is not None:
                raise ValueError(f"{n.id}: la jerarquía admite dos niveles (su líder no cuelga del orquestador)")
            if lead.area != n.area:
                raise ValueError(f"{n.id}: un especialista tiene que ser del área de su líder")
        return self

    @property
    def leads(self) -> list[NodeDef]:
        return [n for n in self.nodos if n.lider is None]

    def specialists(self, lead: str) -> list[NodeDef]:
        return [n for n in self.nodos if n.lider == lead]

    def skills_for(self, node: NodeDef) -> list[SkillDef]:
        default = self.skills_por_area.get(node.area)
        return ([default] if default else []) + node.skills


class FlowError(Exception):
    pass


def load(path: str | Path) -> Flow:
    path = Path(path)
    try:
        return Flow.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError as e:
        raise FlowError(f"No existe el flujo {path}") from e
    except json.JSONDecodeError as e:
        raise FlowError(f"{path} no es JSON válido: {e}") from e
    except ValidationError as e:
        lines = [f"  {'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()]
        raise FlowError(f"Flujo inválido ({path}):\n" + "\n".join(lines)) from e


def graph(flow: Flow) -> dict:
    """The PUT /orchestrator/graph body: leads in a row, specialists under their lead."""
    nodes = [{"id": "orchestrator", "type": "orchestrator", "position": {"x": 0, "y": 0}}]
    edges = []
    leads = flow.leads
    for i, lead in enumerate(leads):
        x = (i - (len(leads) - 1) / 2) * GAP_X
        nodes.append(_node(lead, x, LEAD_Y))
        edges.append(_edge("orchestrator", lead.id))
        specs = flow.specialists(lead.id)
        for j, spec in enumerate(specs):
            dx = (j - (len(specs) - 1) / 2) * (GAP_X / 2)
            nodes.append(_node(spec, x + dx, SPECIALIST_Y + 120 * (j % 2)))
            edges.append(_edge(lead.id, spec.id))
    return {"nodes": nodes, "edges": edges}


def _node(n: NodeDef, x: float, y: float) -> dict:
    return {
        "id": n.id,
        "type": "subdiscipline",
        "area": n.area,
        "title": n.titulo,
        "position": {"x": x, "y": y},
    }


def _edge(source: str, target: str) -> dict:
    return {"id": f"e-{source}-{target}", "source": source, "target": target}


def apply(api: Api, flow: Flow) -> int:
    """Replace the account's graph and skills with the flow's. Returns skills created."""
    saved = api.put_graph(graph(flow))
    created = 0
    for node in saved["nodes"]:
        for skill in node.get("skills", []):
            api.delete_skill(node["id"], skill["id"])
    for n in flow.nodos:
        for skill in flow.skills_for(n):
            api.add_skill(n.id, skill.name, skill.content)
            created += 1
    return created


def main(argv: list[str] | None = None, api: Api | None = None) -> int:
    utf8_output()
    p = argparse.ArgumentParser(prog="python -m eval.load_flow", description=__doc__.split("\n")[0])
    p.add_argument("--flujo", required=True)
    p.add_argument("--api", default=os.environ.get("EVAL_API", DEFAULT_API))
    p.add_argument("--email", default=os.environ.get("EVAL_EMAIL"))
    p.add_argument(
        "--forzar",
        action="store_true",
        help="cargar aunque la cuenta ya tenga corridas del banco",
    )
    a = p.parse_args(argv)
    if not a.email:
        p.error("falta --email (o la variable EVAL_EMAIL)")
    try:
        flow = load(a.flujo)
    except FlowError as e:
        raise SystemExit(str(e))
    api = api or Api(a.api)
    try:
        api.login(a.email, os.environ.get("EVAL_PASSWORD") or getpass.getpass(f"Contraseña de {a.email}: "))
        done = api.runs(bank_only=True)
        if done and not a.forzar:
            raise SystemExit(
                f"La cuenta ya tiene {len(done)} corridas del banco: cambiar el equipo ahora "
                "rompería la comparación entre corridas. Usá otra cuenta o --forzar."
            )
        created = apply(api, flow)
    except ApiError as e:
        raise SystemExit(f"Error de la API: {e}")
    finally:
        api.close()
    print(
        f"Flujo cargado: {len(flow.leads)} líderes y {len(flow.nodos) - len(flow.leads)} "
        f"especialistas ({len(flow.nodos)} agentes), {created} skills."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
