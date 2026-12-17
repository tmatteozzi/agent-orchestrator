"""Orchestrator planning: who does what, in which order.

Before the nodes run, the orchestrator reads the request (plus the chat history),
the organization context and the reachable team, and returns an ordered list of
assignments, each with a concrete task. Nodes run in that order and every node
receives the results of the ones before it, so dependencies (e.g. business model
before the launch campaign) flow through the run.

The model's output is untrusted: `parse_plan` never raises and keeps only
reachable nodes. When the model fails to produce a usable plan, and in mock
mode, `keyword_plan` routes deterministically by area keywords and node titles.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from app.ai.base import ChatTurn
from app.ai.builder import _json_object
from app.ai.prompts import AREA_LABELS, AREA_ROLES

PLANNER_TAG = "[orquestador-plan]"
MAX_ASSIGNMENTS = 4
MAX_TASK_CHARS = 1000
SKILL_EXCERPT = 280
# Typical dependency order between areas (inputs first).
AREA_ORDER = ["bm", "legal", "crm", "ac", "marketing", "cx"]


@dataclass
class Candidate:
    id: str
    area: str
    title: str
    lead: str | None = None  # title of the node it hangs from (None = connected to the orchestrator)
    skills: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Assignment:
    node_id: str
    task: str | None


@dataclass
class Plan:
    assignments: list[Assignment]
    reason: str = ""
    # Direct answer from the orchestrator when no node is needed.
    reply: str | None = None


# --- model planning ---


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= SKILL_EXCERPT else text[: SKILL_EXCERPT - 1] + "…"


def _team(candidates: list[Candidate]) -> str:
    lines = []
    for c in candidates:
        where = f'especialista bajo "{c.lead}"' if c.lead else "líder de área, conectado a vos"
        lines.append(
            f'- node_id "{c.id}": {c.title} (área: {AREA_LABELS.get(c.area, c.area)}; {where})'
        )
        lines.append(f"  Rol: {AREA_ROLES.get(c.area, f'Especialista en {c.title}.')}")
        for name, content in c.skills:
            lines.append(f"  Skill «{name}»: {_excerpt(content)}")
    return "\n".join(lines)


def planner_system(candidates: list[Candidate], context: str = "") -> str:
    ctx = context or "(Todavía no hay contexto guardado sobre la organización.)"
    return f"""{PLANNER_TAG}
Sos el agente orquestador de un equipo de especialistas de negocio. Tu trabajo es decidir quién hace qué: leés el pedido del usuario (y la conversación previa), el contexto de la organización y el equipo disponible, y repartís el trabajo.

# Equipo disponible
{_team(candidates)}

# Contexto de la organización
{ctx}

# Cómo repartir
- Elegí solo los nodos que realmente aportan al pedido, entre 1 y {MAX_ASSIGNMENTS}. Menos es mejor: no sumes nodos "por las dudas" ni por cubrir áreas que el pedido no toca. Ante la duda, asigná un solo nodo, el del área principal del pedido; sumá otro solo si el pedido necesita un entregable propio de esa otra área.
- Para una tarea concreta, preferí al especialista más específico. Usá al líder de área cuando el pedido es amplio dentro de su área o no hay un especialista que encaje. No asignes a un líder y a su especialista la misma cosa.
- A cada nodo asignale una tarea concreta y distinta, sin superposiciones, escrita como instrucción directa: qué tiene que entregar, con los datos del pedido y del contexto que necesite.
- Ordená las asignaciones según dependencias: primero lo que otros necesitan como insumo (por ejemplo, el modelo de negocio o los segmentos antes que la campaña). Cada nodo recibe los resultados de los anteriores.
- Si el pedido es un saludo, una pregunta sobre cómo funcionás o algo que podés responder sin especialistas, no asignes a nadie y respondé vos en "reply". Si ningún nodo sirve para el pedido, tampoco asignes: explicalo en "reply" y sugerí qué área agregar.

# Formato (obligatorio)
Respondé SOLO con un objeto JSON válido, sin texto fuera de él y sin bloques de código:
{{"reason": "una oración: por qué repartiste así", "assignments": [{{"node_id": "...", "task": "..."}}], "reply": null}}
o, sin asignaciones:
{{"reason": "...", "assignments": [], "reply": "tu respuesta al usuario, en Markdown y en español"}}"""


def _text(value: object, limit: int) -> str:
    return value.strip()[:limit].strip() if isinstance(value, str) else ""


def parse_plan(text: str, candidates: list[Candidate]) -> Plan | None:
    """Plan from the model's raw answer, or None when it's unusable. Never raises."""
    data = _json_object(text)
    if data is None:
        return None
    known = {c.id: c for c in candidates}
    raw = data.get("assignments")
    assignments: list[Assignment] = []
    for a in raw if isinstance(raw, list) else []:
        if not isinstance(a, dict):
            continue
        node_id = a.get("node_id")
        if node_id not in known or any(x.node_id == node_id for x in assignments):
            continue
        task = _text(a.get("task"), MAX_TASK_CHARS) or None
        assignments.append(Assignment(node_id, task))
        if len(assignments) == MAX_ASSIGNMENTS:
            break
    reason = _text(data.get("reason"), 500)
    reply = _text(data.get("reply"), 20000) or None
    if assignments:
        return Plan(assignments, reason)
    if reply:
        return Plan([], reason, reply)
    return None


# --- deterministic routing (mock mode and fallback) ---

KEYWORDS: dict[str, list[str]] = {
    "bm": [
        "modelo de negocio", "business model", "propuesta de valor", "precio", "pricing",
        "ingreso", "costo", "rentab", "margen", "monetiz", "suscripcion", "plan de negocio",
    ],
    "marketing": [
        "marketing", "campana", "lanzamiento", "redes", "instagram", "tiktok", "contenido",
        "publicidad", "anuncio", "copy", "marca", "branding", "posicionamiento", "slogan",
        "email", "newsletter", "post",
    ],
    "legal": [
        "legal", "contrato", "termino", "condiciones", "privacidad", "ley", "regulac",
        "factura", "impuesto", "sociedad", "habilitac", "marca registrada", "datos personales",
    ],
    "crm": [
        "crm", "segment", "base de clientes", "base de datos", "automatiz", "fideliz",
        "historial de clientes", "pipeline",
    ],
    "cx": [
        "onboarding", "retencion", "soporte", "experiencia", "satisfaccion", "reclamo",
        "postventa", "atencion al cliente", "churn", "nps", "seguimiento",
    ],
    "ac": [
        "captacion", "captar", "adquisicion", "conseguir clientes", "nuevos clientes", "leads",
        "embudo", "funnel", "ventas", "vender", "canales", "prospect", "referidos",
    ],
}
_STOP = {
    "para", "como", "sobre", "desde", "entre", "hacia", "hasta", "este", "esta", "estos",
    "estas", "nuestro", "nuestra", "quiero", "necesito", "armar", "hacer", "tener", "todo",
    "toda", "todos", "cada", "mejor", "nuevo", "nueva", "area", "lider", "equipo",
}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _norm(text)) if len(w) >= 4 and w not in _STOP}


def _stem(word: str) -> str:
    return word[:5]


def keyword_plan(message: str, candidates: list[Candidate]) -> Plan:
    msg = _norm(message)
    msg_stems = {_stem(w) for w in _words(message)}
    area_hits = {a: sum(k in msg for k in kws) for a, kws in KEYWORDS.items()}
    generic = {_stem(w) for label in AREA_LABELS.values() for w in _words(label)}

    def title_hits(c: Candidate) -> int:
        return len(({_stem(w) for w in _words(c.title)} - generic) & msg_stems)

    # 1) Nodes whose own title matches the request (most specific first).
    chosen = [c for c in candidates if title_hits(c) > 0]
    # 2) Areas the request talks about and no chosen node covers yet: their lead.
    covered = {c.area for c in chosen}
    for area, hits in area_hits.items():
        if hits and area not in covered:
            same = [c for c in candidates if c.area == area]
            if same:
                chosen.append(next((c for c in same if c.lead is None), same[0]))
                covered.add(area)
    why = "según lo que pide tu mensaje"
    # 3) Nothing specific: a broad request goes to the area leads.
    if not chosen:
        chosen = [c for c in candidates if c.lead is None] or candidates[:]
        why = "porque el pedido es general"

    index = {c.id: i for i, c in enumerate(candidates)}

    def order(c: Candidate) -> tuple[int, int]:
        area = AREA_ORDER.index(c.area) if c.area in AREA_ORDER else len(AREA_ORDER)
        return area, index[c.id]

    chosen = sorted(chosen, key=order)[:MAX_ASSIGNMENTS]
    return Plan(
        [
            Assignment(c.id, f"Resolvé la parte de {c.title} de este pedido: {message}")
            for c in chosen
        ],
        f"Elegí a {', '.join(c.title for c in chosen)} {why}, en orden de dependencias.",
    )


# --- node input ---


def node_turns(
    turns: list[ChatTurn],
    message: str,
    task: str | None,
    previous: list[tuple[str, str]],
) -> list[ChatTurn]:
    """Conversation for one node: the last user turn carries its assignment and the
    results of the nodes that ran before it in this same task."""
    if not task and not previous:
        return turns
    parts = [f"Pedido del usuario: {message}"]
    if task:
        parts.append(f"Tu tarea, asignada por el orquestador: {task}")
    if previous:
        parts.append(
            "Resultados de tus compañeros en esta misma tarea (usalos como insumo y mantené "
            "coherencia; no los repitas):\n"
            + "\n\n".join(f"## {title}\n{text.strip()}" for title, text in previous)
        )
    return [*turns[:-1], {"role": "user", "content": "\n\n".join(parts)}]
