"""System prompts (in Spanish, like the product)."""

from collections.abc import Iterable

# Line that carries the area id inside a discipline prompt. The mock provider
# reads it to pick its canned answer; real providers just see plain text.
AREA_TAG = "Área:"

ORCHESTRATOR_SYSTEM = (
    "Sos el orquestador de un equipo de especialistas de negocio. Recibís el pedido "
    "del usuario y los resultados de cada especialista, y respondés con un resumen "
    "breve y accionable en español, sin repetir textualmente cada resultado."
)

# Display name per area id (same as the frontend's SUBDISCIPLINES labels).
AREA_LABELS: dict[str, str] = {
    "marketing": "Marketing",
    "legal": "Legal",
    "crm": "CRM",
    "bm": "Modelo de Negocio",
    "cx": "Éxito del Cliente",
    "ac": "Adquisición de Clientes",
}

# Role description per area id (same ids as the frontend's SUBDISCIPLINES).
AREA_ROLES: dict[str, str] = {
    "marketing": "Especialista en marketing: posicionamiento, mensajes, copy y campañas.",
    "legal": "Especialista legal: requisitos regulatorios, contratos, privacidad y riesgos.",
    "crm": "Especialista en CRM: segmentación de clientes, datos y automatizaciones.",
    "bm": "Especialista en modelo de negocio (Business Model): propuesta de valor, "
    "ingresos y estructura de costos.",
    "cx": "Especialista en Customer Success (CX): onboarding, retención y "
    "experiencia del cliente.",
    "ac": "Especialista en adquisición de clientes (Client Acquisition): canales, "
    "embudos y captación.",
}


def discipline_system(
    area: str, title: str, skills: Iterable[tuple[str, str]] = (), context: str = ""
) -> str:
    """System prompt for a discipline node: role + title + org context + its skills."""
    role = AREA_ROLES.get(area, f"Especialista en {title}.")
    parts = [
        f"Sos parte de un equipo coordinado por un orquestador. Tu rol: {title}.",
        f"{AREA_TAG} {area}",
        role,
        "Respondé en español, de forma concreta y breve, con el resultado de tu parte "
        "del pedido del usuario. Si el orquestador te asignó una tarea, entregá exactamente "
        "eso y apoyate en los resultados de tus compañeros cuando te los pase.",
    ]
    if context:
        parts.append(context)
    skills = list(skills)
    if skills:
        parts.append(
            "Seguí estas skills (instrucciones y conocimiento del equipo) al responder:"
        )
        for name, content in skills:
            parts.append(f'<skill name="{name}">\n{content.strip()}\n</skill>')
    return "\n\n".join(parts)


def summary_request(message: str, results: Iterable[tuple[str, str]]) -> str:
    """User turn for the orchestrator's closing summary: (title, result) pairs."""
    lines = [f"Pedido del usuario: {message}", "", "Resultados de los especialistas:"]
    lines += [f"- {title}: {text}" for title, text in results]
    return "\n".join(lines)


def join_es(items: list[str]) -> str:
    """"a", "a y b", "a, b y c" (same as the frontend's joinEs)."""
    if len(items) <= 1:
        return items[0] if items else ""
    return f"{', '.join(items[:-1])} y {items[-1]}"
