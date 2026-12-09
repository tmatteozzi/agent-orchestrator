"""Default provider: canned answers per area, streamed with small delays. No network."""

import asyncio
import json
import random
import re
from collections.abc import AsyncIterator

from app.ai.base import ChatTurn
from app.ai.builder import BUILDER_TAG
from app.ai.prompts import AREA_TAG

# Same canned results as the frontend mock run used to show.
MOCK_RESULTS: dict[str, str] = {
    "marketing": "Borrador de copy: “Lanzá tu marca con una propuesta que se entiende "
    "en 5 segundos.”",
    "legal": "Checklist: 4 requisitos detectados (términos, privacidad, facturación, "
    "defensa del consumidor).",
    "crm": "3 segmentos definidos: nuevos, recurrentes y en riesgo de abandono.",
    "bm": "Propuesta de valor: 2 esquemas listos para validar con clientes.",
    "cx": "Plan de seguimiento: 5 puntos de contacto en los primeros 30 días.",
    "ac": "Captación: 3 canales priorizados (referidos, contenido y pauta).",
}
FALLBACK = "Resultado listo para revisar."

# Canned "Crear con IA" answer (same JSON shape the real models must produce).
MOCK_BUILDER = json.dumps(
    {
        "reply": "Modo de prueba (sin IA real): te propongo un equipo base para lanzar "
        "y vender un producto. Conectá un proveedor de IA para propuestas a medida.",
        "proposal": {
            "name": "Lanzamiento de producto",
            "summary": "Coordina el posicionamiento, la captación y los requisitos legales.",
            "nodes": [
                {
                    "key": "mkt",
                    "parent": None,
                    "area": "marketing",
                    "title": "Marketing de lanzamiento",
                    "color": "pink",
                    "purpose": "Define el mensaje central y coordina las campañas.",
                    "skill": "Priorizá mensajes simples y un único llamado a la acción.",
                },
                {
                    "key": "mkt-redes",
                    "parent": "mkt",
                    "area": "marketing",
                    "title": "Contenido para redes",
                    "color": "pink",
                    "purpose": "Arma el calendario y los posts de Instagram.",
                    "skill": None,
                },
                {
                    "key": "mkt-email",
                    "parent": "mkt",
                    "area": "marketing",
                    "title": "Email marketing",
                    "color": "pink",
                    "purpose": "Diseña la secuencia de bienvenida y las promos.",
                    "skill": None,
                },
                {
                    "key": "ac",
                    "parent": None,
                    "area": "ac",
                    "title": "Captación de clientes",
                    "color": "blue",
                    "purpose": "Elige los canales y arma el embudo inicial.",
                    "skill": None,
                },
                {
                    "key": "legal",
                    "parent": None,
                    "area": "legal",
                    "title": "Legal",
                    "color": None,
                    "purpose": "Revisa términos, privacidad y defensa del consumidor.",
                    "skill": None,
                },
            ],
        },
    },
    ensure_ascii=False,
)

# Pacing (seconds) tuned to the old frontend timeline: ~1.8 s "thinking",
# then 2.4–3.1 s per node.
PLAN_DELAY = 1.8
WORK_MIN = 2.4
WORK_JITTER = 0.7

_AREA = re.compile(rf"^{AREA_TAG}\s*(\S+)", re.M)


class MockProvider:
    name = "mock"
    model_reported = "mock"

    def __init__(self, delay_scale: float = 1.0):
        self.delay_scale = delay_scale
        # Read by the run endpoint before sending the plan (mock-only pacing).
        self.plan_delay = PLAN_DELAY * delay_scale

    async def stream(self, *, system: str, messages: list[ChatTurn]) -> AsyncIterator[str]:
        if system.startswith(BUILDER_TAG):
            yield MOCK_BUILDER
            return
        m = _AREA.search(system)
        text = MOCK_RESULTS.get(m.group(1), FALLBACK) if m else FALLBACK
        chunks = re.findall(r"\S+\s*", text)
        total = (WORK_MIN + random.random() * WORK_JITTER) * self.delay_scale
        for chunk in chunks:
            await asyncio.sleep(total / len(chunks))
            yield chunk
