"""Organization context: shared memory that grows with every run.

One Markdown document per section: "org" (general profile of the organization)
plus one per area. Before a run every non-empty section goes into the node
prompts; after it, a curator call per touched section merges in what the nodes
decided, so the next task (in any chat) starts from it.
"""

import re
from collections.abc import Iterable, Mapping

from app.ai.prompts import AREA_LABELS

ORG_KEY = "org"
SECTIONS: dict[str, str] = {ORG_KEY: "Perfil de la organización", **AREA_LABELS}
MAX_CHARS = 6000
NO_CHANGE = "SIN_CAMBIOS"
MOCK_MAX_BULLETS = 6

_CURATOR_RULES = """Respondé SOLO con el documento completo actualizado, en Markdown (viñetas cortas, \
subtítulos si hace falta), en español y en no más de 300 palabras. Sin introducciones ni bloques de código.
- Integrá solo lo durable y útil para tareas futuras. Ignorá preguntas, borradores descartables y relleno.
- Si algo nuevo reemplaza o contradice lo anterior, actualizalo: el documento refleja lo vigente, no un historial.
- No inventes datos que no estén en el documento actual ni en lo nuevo.
- Si no hay nada nuevo que valga la pena guardar, respondé exactamente: """ + NO_CHANGE

AREA_CURATOR_SYSTEM = (
    "Sos el curador de la memoria de una organización. Mantenés un documento por área con lo "
    "que la organización ya definió (decisiones, definiciones, números, segmentos, propuestas "
    "elegidas), para que otros especialistas lo usen como base en tareas futuras.\n"
    "Recibís el documento actual del área (puede estar vacío), el pedido del usuario y el "
    "resultado nuevo del especialista.\n" + _CURATOR_RULES
)

ORG_CURATOR_SYSTEM = (
    "Sos el curador de la memoria de una organización. Mantenés su perfil general: qué es, "
    "rubro, producto o servicio, público, ubicación, etapa, objetivos y restricciones.\n"
    "Recibís el perfil actual (puede estar vacío) y el último pedido del usuario. Guardá solo "
    "datos sobre la organización que el usuario haya afirmado; no copies lo que pidió hacer.\n"
    + _CURATOR_RULES
)


def title_of(key: str) -> str:
    return SECTIONS.get(key, key)


def prompt_block(sections: Mapping[str, str], own_area: str | None = None) -> str:
    """Context block for a node's system prompt ("" when the memory is empty)."""
    keys = [k for k in SECTIONS if sections.get(k, "").strip()]
    if not keys:
        return ""
    # Profile first, then the node's own area, then the rest.
    keys.sort(key=lambda k: (k != ORG_KEY, k != own_area))
    body = "\n".join(
        f'<seccion nombre="{title_of(k)}"{" propia" if k == own_area else ""}>\n'
        f"{sections[k].strip()}\n</seccion>"
        for k in keys
    )
    return (
        "Contexto de la organización: memoria compartida con lo que el equipo ya definió en "
        "tareas anteriores. Usalo como base y mantené coherencia con lo ya decidido; si el "
        "pedido contradice algo de acá, decilo. La sección marcada como propia es la de tu área.\n"
        f"<contexto_organizacion>\n{body}\n</contexto_organizacion>"
    )


def area_request(current: str, message: str, results: Iterable[tuple[str, str]]) -> str:
    lines = [
        "Documento actual:",
        current.strip() or "(vacío)",
        "",
        f"Pedido del usuario: {message}",
        "",
        "Resultado nuevo:",
    ]
    lines += [f"## {title}\n{text.strip()}" for title, text in results]
    return "\n".join(lines)


def org_request(current: str, message: str) -> str:
    return f"Perfil actual:\n{current.strip() or '(vacío)'}\n\nÚltimo pedido del usuario: {message}"


_FENCE = re.compile(r"^```[a-zA-Z]*\n(.*)\n```$", re.S)


def parse(text: str) -> str | None:
    """Curator output -> new document, or None to keep the current one. Never raises."""
    text = text.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1).strip()
    if not text or text.startswith(NO_CHANGE):
        return None
    return text[:MAX_CHARS].rstrip()


def mock_merge(current: str, message: str, results: Iterable[tuple[str, str]]) -> str:
    """Deterministic stand-in for the curator (mock provider): latest bullets win."""
    bullets = [line for line in current.splitlines() if line.startswith("- ")]
    request = message if len(message) <= 80 else message[:79] + "…"
    for _, text in results:
        line = f"- {' '.join(text.split())} _(pedido: {request})_"
        if line not in bullets:
            bullets.append(line)
    return "\n".join(bullets[-MOCK_MAX_BULLETS:])
