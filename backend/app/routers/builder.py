import logging

from fastapi import APIRouter, Depends, HTTPException

from app.ai import ProviderError, complete, get_provider
from app.ai.builder import builder_system, builder_turns, parse_reply
from app.deps import get_current_user
from app.models import User
from app.schemas import BuilderIn, BuilderOut

router = APIRouter(prefix="/orchestrator/builder", tags=["orchestrator"])
log = logging.getLogger(__name__)


@router.post("", response_model=BuilderOut)
async def builder_chat(body: BuilderIn, user: User = Depends(get_current_user)):
    """One turn of the 'Crear con IA' chat. Stateless: the client sends the history.

    Only proposes; applying the proposal goes through PUT /orchestrator/graph.
    """
    turns = builder_turns(body.messages)
    if not turns or turns[-1]["role"] != "user":
        raise HTTPException(422, "Escribí un mensaje")
    try:
        text = await complete(get_provider(), system=builder_system(), messages=turns)
    except ProviderError as e:
        raise HTTPException(502, str(e)) from e
    except Exception as e:
        log.exception("Error en /orchestrator/builder")
        raise HTTPException(502, "Ocurrió un error, intentá de nuevo") from e
    reply, proposal = parse_reply(text)
    if not reply and proposal is None:
        raise HTTPException(502, "La IA no devolvió una respuesta, intentá de nuevo")
    return BuilderOut(reply=reply, proposal=proposal)
