"""'Crear con IA': a chat that designs an orchestrator from the node catalog.

The model always answers with a JSON object {"reply": str, "proposal": obj | null}.
Its output is untrusted: `parse_reply` never raises and keeps only nodes from
the catalog, trimmed to the schema limits.
"""

import json
from typing import Any, get_args

from app.ai.base import ChatTurn
from app.ai.prompts import AREA_LABELS, AREA_ROLES
from app.schemas import BuilderMessage, BuilderNode, BuilderProposal, NodeColor

# First line of the system prompt; the mock provider reads it to answer as the builder.
BUILDER_TAG = "[crear-con-ia]"
MAX_NODES = 14
MAX_SKILL_CHARS = 8000
HISTORY_LIMIT = 30
COLORS: tuple[str, ...] = get_args(NodeColor)
FALLBACK_REPLY = "Te armé esta propuesta. Revisala y, si querés, pedime cambios."


def _catalog() -> str:
    return "\n".join(f"- {a} ({AREA_LABELS[a]}): {role}" for a, role in AREA_ROLES.items())


def builder_system() -> str:
    # Imported here: the planner imports this module, so a top-level import would be circular.
    from app.ai.planner import MAX_ASSIGNMENTS

    return f"""{BUILDER_TAG}
Sos el asistente "Crear con IA" de Agent Orchestrator Playground. Ayudás a la persona a diseñar un orquestador: un agente coordinador que recibe tareas y las reparte entre subdisciplinas (agentes especialistas) conectadas a él.

# Cómo funciona el sistema
- Hay un único nodo "Agente orquestador", fijo. Las subdisciplinas son nodos de un área del catálogo y forman un árbol de dos niveles:
  - Líderes de área: conectados directamente al orquestador (parent: null). Coordinan su área.
  - Especialistas: conectados a un líder (parent: key del líder). Cada uno se ocupa de un frente concreto dentro del área, por ejemplo "Contenido para Instagram", "Email marketing" o "Pauta paga" debajo de "Marketing".
- Cuando la persona le manda una tarea, el orquestador elige hasta {MAX_ASSIGNMENTS} nodos alcanzables (líderes o especialistas). Cada uno responde según su área, su título y sus skills, y el orquestador cierra con un resumen.
- El título del nodo define su rol concreto, así que tiene que ser específico. Se puede repetir un área con títulos distintos.
- Cada nodo recibe automáticamente la skill por defecto de su área. Además le escribís una skill de contexto con el negocio y cómo tiene que trabajar ese nodo en este orquestador.

# Catálogo de áreas (usá exactamente estos ids)
{_catalog()}

Colores opcionales para los nodos: {", ".join(COLORS)}. Usá el mismo color para un líder y sus especialistas, así el área se distingue en el lienzo.

# Cómo diseñar el orquestador
- Diseñalo de forma integral: cubrí todas las áreas que el negocio necesita para sus objetivos, no solo las que la persona nombró.
- Elegí entre 3 y 5 áreas con un líder cada una. Debajo de las áreas más importantes para el objetivo, sumá de 2 a 3 especialistas con frentes distintos y sin superponerse. Las áreas de apoyo pueden quedar solo con su líder.
- Apuntá a un total de 8 a 12 nodos (máximo {MAX_NODES}). Cada nodo tiene que tener una función clara; si dos nodos harían lo mismo, unilos.
- Un especialista suele ser de la misma área que su líder, pero puede ser de otra si tiene sentido (por ejemplo, un especialista de CRM debajo de Éxito del Cliente).

# Cómo conversar
- Respondé en español rioplatense, de forma breve y amable.
- Si falta información clave (qué es el negocio o proyecto, para qué tareas va a usar el orquestador, público, objetivos), hacé como máximo 3 preguntas concretas antes de proponer. Si ya hay contexto suficiente o la persona te pide que propongas, proponé directamente.
- Si la persona pide cambios sobre una propuesta, devolvé la propuesta completa actualizada.
- Si la persona pide algo que el catálogo no cubre, explicalo y ofrecé la alternativa más cercana.

# Formato de respuesta (obligatorio)
Respondé SOLO con un objeto JSON válido, sin texto fuera de él y sin bloques de código:
{{"reply": "...", "proposal": null}}
o bien
{{"reply": "...", "proposal": {{"name": "...", "summary": "...", "nodes": [
  {{"key": "mkt", "parent": null, "area": "marketing", "title": "Marketing", "color": "pink", "purpose": "...", "skill": "..."}},
  {{"key": "mkt-ig", "parent": "mkt", "area": "marketing", "title": "Contenido para Instagram", "color": "pink", "purpose": "...", "skill": "..."}}
]}}}}

- reply: tu mensaje para la persona, en Markdown. Si incluís una propuesta, explicá en pocas líneas cómo la organizaste; no repitas la lista de nodos, que se muestra aparte.
- proposal: null mientras sigas preguntando.
- proposal.name: nombre corto del orquestador. proposal.summary: una oración sobre para qué sirve.
- nodes[].key: id corto y único dentro de la propuesta. nodes[].parent: null para un líder, o la key de su líder para un especialista. Listá cada líder seguido de sus especialistas.
- nodes[].purpose: una oración sobre qué hace ese nodo en este orquestador.
- nodes[].skill: Markdown con el contexto del negocio y las instrucciones específicas para ese nodo (máximo 900 caracteres), o null."""


def builder_turns(messages: list[BuilderMessage]) -> list[ChatTurn]:
    """History for the provider: starts with a user turn, alternates roles.

    Assistant turns are re-serialized in the same JSON shape the model must
    produce, so it sees (and can revise) its own earlier proposals.
    """
    turns: list[ChatTurn] = []
    for m in messages[-HISTORY_LIMIT:]:
        if m.role == "assistant":
            proposal = m.proposal.model_dump() if m.proposal else None
            content = json.dumps({"reply": m.content, "proposal": proposal}, ensure_ascii=False)
        else:
            content = m.content.strip()
        if not content:
            continue
        if turns and turns[-1]["role"] == m.role:
            turns[-1] = {"role": m.role, "content": f"{turns[-1]['content']}\n\n{content}"}
        else:
            turns.append({"role": m.role, "content": content})
    while turns and turns[0]["role"] == "assistant":
        turns.pop(0)
    return turns


def _text(value: Any, limit: int) -> str:
    return value.strip()[:limit].strip() if isinstance(value, str) else ""


def _json_object(text: str) -> dict | None:
    candidates = [text.strip()]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for c in candidates:
        try:
            data = json.loads(c)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None


def _key(value: Any, index: int, used: set[str]) -> str:
    base = _text(value, 40) or f"n{index + 1}"
    key, n = base, 2
    while key in used:
        key = f"{base[:36]}-{n}"
        n += 1
    used.add(key)
    return key


def _proposal(raw: Any) -> BuilderProposal | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("nodes"), list):
        return None
    items = [n for n in raw["nodes"] if isinstance(n, dict) and n.get("area") in AREA_ROLES]
    items = items[:MAX_NODES]
    used: set[str] = set()
    keys = [_key(n.get("key"), i, used) for i, n in enumerate(items)]
    raw_parent = {
        k: n["parent"] if isinstance(n.get("parent"), str) and n["parent"] in used else None
        for k, n in zip(keys, items)
    }

    def lead_of(key: str) -> str | None:
        """Top of `key`'s parent chain, or None when the chain loops."""
        seen = {key}
        while (up := raw_parent[key]) is not None:
            if up in seen:
                return None
            seen.add(up)
            key = up
        return key

    # Two levels only: a node hangs from the lead at the top of its parent's chain.
    parent: dict[str, str | None] = {}
    for k in keys:
        up = raw_parent[k]
        top = lead_of(up) if up is not None else None
        parent[k] = top if top is not None and top != k and lead_of(k) is not None else None

    def build(k: str, n: dict) -> BuilderNode:
        area = n["area"]
        return BuilderNode(
            key=k,
            parent=parent[k],
            area=area,
            title=_text(n.get("title"), 200) or AREA_LABELS[area],
            color=n.get("color") if n.get("color") in COLORS else None,
            purpose=_text(n.get("purpose"), 500),
            skill=_text(n.get("skill"), MAX_SKILL_CHARS) or None,
        )

    built = {k: build(k, n) for k, n in zip(keys, items)}
    # Each lead followed by its specialists (the order the UI and layout expect).
    ordered: list[BuilderNode] = []
    for k in keys:
        if parent[k] is None:
            ordered.append(built[k])
            ordered += [built[c] for c in keys if parent[c] == k]
    if not ordered:
        return None
    return BuilderProposal(
        name=_text(raw.get("name"), 120) or "Mi orquestador",
        summary=_text(raw.get("summary"), 500),
        nodes=ordered,
    )


def parse_reply(text: str) -> tuple[str, BuilderProposal | None]:
    """(reply, proposal) from the model's raw answer. Plain text becomes the reply."""
    data = _json_object(text)
    if data is None:
        return text.strip(), None
    proposal = _proposal(data.get("proposal"))
    reply = _text(data.get("reply"), 20000)
    if not reply:
        reply = FALLBACK_REPLY if proposal else text.strip()
    return reply, proposal
