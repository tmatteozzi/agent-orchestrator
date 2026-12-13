import asyncio
import hashlib
import json
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import (
    ChatProvider,
    ChatTurn,
    ProviderError,
    complete,
    configured_model,
    get_provider,
    prompts,
)
from app.ai import context as ctx
from app.ai import planner
from app.ai.builder import MAX_NODES as MAX_AGENTS
from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.models import (
    Chat,
    ChatMessage,
    FlowEdge,
    FlowNode,
    Orchestrator,
    OrgContext,
    Run,
    RunNode,
    Skill,
    User,
)
from app.schemas import (
    AiConfigOut,
    ContextIn,
    ContextOut,
    EdgeOut,
    GraphIn,
    NodeIn,
    NodeOut,
    OrchestratorOut,
    PositionIn,
    RunIn,
    SkillIn,
    SkillOut,
)

router = APIRouter(prefix="/orchestrator", tags=["orchestrator"])

MAX_SKILL_BYTES = 200 * 1024
log = logging.getLogger(__name__)
NODE_NOT_FOUND = HTTPException(404, "Nodo no encontrado")
# Two-level hierarchy: area leads (depth 1) and their specialists (depth 2).
MAX_DEPTH = 2


def _get_or_create(db: Session, user: User) -> Orchestrator:
    orch = db.scalar(select(Orchestrator).where(Orchestrator.user_id == user.id))
    if orch is not None:
        return orch
    orch = Orchestrator(user_id=user.id)
    db.add(orch)
    db.flush()
    db.add(
        FlowNode(
            orchestrator_id=orch.id,
            id="orchestrator",
            type="orchestrator",
            position_x=0,
            position_y=0,
            sort_order=0,
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.scalars(select(Orchestrator).where(Orchestrator.user_id == user.id)).one()
    db.refresh(orch)
    return orch


def _out(db: Session, orch: Orchestrator) -> OrchestratorOut:
    skills: dict[str, list[SkillOut]] = {}
    for s in db.scalars(
        select(Skill)
        .where(Skill.orchestrator_id == orch.id)
        .order_by(Skill.created_at, Skill.id)
    ):
        skills.setdefault(s.node_id, []).append(SkillOut.model_validate(s))
    nodes = db.scalars(
        select(FlowNode).where(FlowNode.orchestrator_id == orch.id).order_by(FlowNode.sort_order)
    )
    edges = db.scalars(
        select(FlowEdge).where(FlowEdge.orchestrator_id == orch.id).order_by(FlowEdge.id)
    )
    return OrchestratorOut(
        id=orch.id,
        updated_at=orch.updated_at,
        nodes=[
            NodeOut(
                id=n.id,
                type=n.type,
                area=n.area,
                title=n.title,
                color=n.color,
                position=PositionIn(x=n.position_x, y=n.position_y),
                skills=skills.get(n.id, []),
            )
            for n in nodes
        ],
        edges=[
            EdgeOut(
                id=e.id,
                source=e.source,
                target=e.target,
                source_handle=e.source_handle,
                target_handle=e.target_handle,
            )
            for e in edges
        ],
    )


def _validate(body: GraphIn) -> None:
    ids = [n.id for n in body.nodes]
    root = [n for n in body.nodes if n.id == "orchestrator"]
    if not root or root[0].type != "orchestrator":
        raise HTTPException(422, "Falta el nodo orquestador")
    if len(set(ids)) != len(ids) or len({e.id for e in body.edges}) != len(body.edges):
        raise HTTPException(422, "Ids duplicados")
    for n in body.nodes:
        if n.type == "orchestrator" and n.id != "orchestrator":
            raise HTTPException(422, "Datos inválidos")
        if n.type == "subdiscipline" and not (
            n.area and n.area.strip() and n.title and n.title.strip()
        ):
            raise HTTPException(422, "Datos inválidos")
    known = set(ids)
    for e in body.edges:
        if e.source not in known or e.target not in known:
            raise HTTPException(422, "Arista con nodo inexistente")
    if sum(n.type == "subdiscipline" for n in body.nodes) > MAX_AGENTS:
        raise HTTPException(422, f"El espacio de trabajo admite hasta {MAX_AGENTS} agentes")
    # Depth from the orchestrator, edges in either direction (like `_reachable`).
    depth = {"orchestrator": 0}
    queue = ["orchestrator"]
    while queue:
        cur = queue.pop(0)
        for e in body.edges:
            other = e.target if e.source == cur else e.source if e.target == cur else None
            if other is not None and other not in depth:
                depth[other] = depth[cur] + 1
                queue.append(other)
    if any(d > MAX_DEPTH for d in depth.values()):
        raise HTTPException(
            422, "La jerarquía admite dos niveles: líderes de área y sus especialistas"
        )


def _fill(row: FlowNode, n: NodeIn, order: int) -> None:
    is_sub = n.type == "subdiscipline"
    row.type = n.type
    row.area = n.area.strip() if is_sub else None
    row.title = n.title.strip() if is_sub else None
    row.color = n.color
    row.position_x = n.position.x
    row.position_y = n.position.y
    row.sort_order = order


def _node(db: Session, user: User, node_id: str) -> FlowNode:
    node = db.scalar(
        select(FlowNode)
        .join(Orchestrator, Orchestrator.id == FlowNode.orchestrator_id)
        .where(Orchestrator.user_id == user.id, FlowNode.id == node_id)
    )
    if node is None:
        raise NODE_NOT_FOUND
    return node


@router.get("", response_model=OrchestratorOut)
def get_orchestrator(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _out(db, _get_or_create(db, user))


@router.get("/ai", response_model=AiConfigOut)
def get_ai_config(user: User = Depends(get_current_user)):
    """Provider and model runs will use (the evaluation script checks it before running)."""
    return AiConfigOut(provider=settings.AI_PROVIDER, model=configured_model())


@router.put("/graph", response_model=OrchestratorOut)
def put_graph(
    body: GraphIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    _validate(body)
    orch = _get_or_create(db, user)
    existing = {
        n.id: n for n in db.scalars(select(FlowNode).where(FlowNode.orchestrator_id == orch.id))
    }
    for i, n in enumerate(body.nodes):
        row = existing.get(n.id)
        if row is None:
            row = FlowNode(orchestrator_id=orch.id, id=n.id)
            db.add(row)
        _fill(row, n, i)
    db.flush()
    keep = [n.id for n in body.nodes]
    db.execute(
        delete(FlowNode).where(FlowNode.orchestrator_id == orch.id, FlowNode.id.not_in(keep))
    )
    db.execute(delete(FlowEdge).where(FlowEdge.orchestrator_id == orch.id))
    db.add_all(
        FlowEdge(
            orchestrator_id=orch.id,
            id=e.id,
            source=e.source,
            target=e.target,
            source_handle=e.source_handle,
            target_handle=e.target_handle,
        )
        for e in body.edges
    )
    orch.updated_at = func.now()
    db.commit()
    db.refresh(orch)
    return _out(db, orch)


@router.get("/nodes/{node_id}/skills", response_model=list[SkillOut])
def list_skills(
    node_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    node = _node(db, user, node_id)
    return db.scalars(
        select(Skill)
        .where(Skill.orchestrator_id == node.orchestrator_id, Skill.node_id == node.id)
        .order_by(Skill.created_at, Skill.id)
    ).all()


@router.post("/nodes/{node_id}/skills", status_code=201, response_model=SkillOut)
def create_skill(
    node_id: str,
    body: SkillIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    node = _node(db, user, node_id)
    if len(body.content.encode("utf-8")) > MAX_SKILL_BYTES:
        raise HTTPException(422, "La skill supera el máximo de 200 KB")
    skill = Skill(
        orchestrator_id=node.orchestrator_id, node_id=node.id, name=body.name, content=body.content
    )
    db.add(skill)
    db.commit()
    db.refresh(skill)
    return skill


@router.delete("/nodes/{node_id}/skills/{skill_id}", status_code=204)
def delete_skill(
    node_id: str,
    skill_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    skill = db.scalar(
        select(Skill)
        .join(Orchestrator, Orchestrator.id == Skill.orchestrator_id)
        .where(
            Orchestrator.user_id == user.id, Skill.node_id == node_id, Skill.id == skill_id
        )
    )
    if skill is None:
        raise HTTPException(404, "Skill no encontrada")
    db.delete(skill)
    db.commit()
    return Response(status_code=204)


# --- organization context (shared memory) ---


def _context_rows(db: Session, orch: Orchestrator) -> list[OrgContext]:
    rows = {
        r.key: r
        for r in db.scalars(select(OrgContext).where(OrgContext.orchestrator_id == orch.id))
    }
    return [rows[k] for k in ctx.SECTIONS if k in rows]


def _context_out(row: OrgContext) -> ContextOut:
    return ContextOut(
        key=row.key,
        title=ctx.title_of(row.key),
        content=row.content,
        source=row.source,
        chat_id=row.chat_id,
        updated_at=row.updated_at,
    )


def _save_context(
    db: Session,
    orch: Orchestrator,
    key: str,
    content: str,
    source: str,
    chat_id: uuid.UUID | None = None,
) -> OrgContext:
    row = db.get(OrgContext, (orch.id, key))
    if row is None:
        row = OrgContext(orchestrator_id=orch.id, key=key)
        db.add(row)
    row.content = content
    row.source = source
    row.chat_id = chat_id
    row.updated_at = func.now()
    return row


def _context_key(key: str) -> str:
    if key not in ctx.SECTIONS:
        raise HTTPException(404, "Sección no encontrada")
    return key


@router.get("/context", response_model=list[ContextOut])
def get_context(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [_context_out(r) for r in _context_rows(db, _get_or_create(db, user))]


@router.put("/context/{key}", response_model=ContextOut)
def put_context(
    key: str,
    body: ContextIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    key = _context_key(key)
    orch = _get_or_create(db, user)
    row = _save_context(db, orch, key, body.content, "manual")
    db.commit()
    db.refresh(row)
    return _context_out(row)


@router.delete("/context/{key}", status_code=204)
def delete_context(
    key: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    key = _context_key(key)
    orch = _get_or_create(db, user)
    db.execute(
        delete(OrgContext).where(OrgContext.orchestrator_id == orch.id, OrgContext.key == key)
    )
    db.commit()
    return Response(status_code=204)


async def _curate(
    provider: ChatProvider, key: str, current: str, message: str, results: list[tuple[str, str]]
) -> tuple[str, str | None]:
    """New content for one context section (None = unchanged). Never raises:
    a failed curation must not spoil a run whose nodes already answered."""
    try:
        if settings.AI_PROVIDER == "mock":
            new = None if key == ctx.ORG_KEY else ctx.mock_merge(current, message, results)
        else:
            system, request = (
                (ctx.ORG_CURATOR_SYSTEM, ctx.org_request(current, message))
                if key == ctx.ORG_KEY
                else (ctx.AREA_CURATOR_SYSTEM, ctx.area_request(current, message, results))
            )
            new = ctx.parse(
                await complete(
                    provider, system=system, messages=[{"role": "user", "content": request}]
                )
            )
    except Exception:
        log.exception("No se pudo actualizar el contexto %r", key)
        return key, None
    return key, None if new is None or new == current.strip() else new


def _reachable(db: Session, orch: Orchestrator) -> tuple[list[FlowNode], dict[str, str]]:
    """Subdisciplines reachable from the orchestrator (BFS order) and, for each one,
    the node it was reached from ("orchestrator" for area leads)."""
    nodes = {
        n.id: n
        for n in db.scalars(
            select(FlowNode)
            .where(FlowNode.orchestrator_id == orch.id)
            .order_by(FlowNode.sort_order)
        )
    }
    edges = db.scalars(
        select(FlowEdge).where(FlowEdge.orchestrator_id == orch.id).order_by(FlowEdge.id)
    ).all()
    seen = {"orchestrator"}
    queue = ["orchestrator"]
    found: list[FlowNode] = []
    parents: dict[str, str] = {}
    while queue:
        cur = queue.pop(0)
        for e in edges:
            other = e.target if e.source == cur else e.source if e.target == cur else None
            if other is None or other in seen or other not in nodes:
                continue
            seen.add(other)
            queue.append(other)
            if nodes[other].type == "subdiscipline":
                found.append(nodes[other])
                parents[other] = cur
    return found, parents


def _history(messages: Sequence[ChatMessage], new_message: str, limit: int) -> list[ChatTurn]:
    msgs = list(messages)
    while msgs and msgs[-1].role == "user" and msgs[-1].content == new_message:
        msgs.pop()
    msgs = msgs[-limit:] if limit > 0 else []
    turns: list[ChatTurn] = []
    for m in msgs:
        if m.role == "user":
            turns.append({"role": "user", "content": m.content})
        else:
            text = f"{m.label}: {m.content}" if m.role == "discipline" and m.label else m.content
            turns.append({"role": "assistant", "content": text})
    while turns and turns[0]["role"] == "assistant":
        turns.pop(0)
    turns.append({"role": "user", "content": new_message})
    merged: list[ChatTurn] = []
    for t in turns:
        if merged and merged[-1]["role"] == t["role"]:
            merged[-1] = {"role": t["role"], "content": f"{merged[-1]['content']}\n\n{t['content']}"}
        else:
            merged.append(t)
    return merged


def _pick(reachable: list[FlowNode], node_ids: list[str]) -> list[FlowNode]:
    """Explicit node choice (API callers that skip the orchestrator's planning)."""
    available = {n.id for n in reachable}
    if not node_ids or len(set(node_ids)) != len(node_ids) or any(
        i not in available for i in node_ids
    ):
        raise HTTPException(422, "Nodo no disponible")
    chosen = set(node_ids)
    return [n for n in reachable if n.id in chosen]


async def _plan(
    provider: ChatProvider,
    candidates: list[planner.Candidate],
    turns: list[ChatTurn],
    message: str,
    context: str,
) -> tuple[planner.Plan, str, str | None]:
    """The orchestrator decides who does what: (plan, source, raw model output).
    Falls back to keyword routing when the model's answer is unusable (provider
    errors still propagate). `source` is what Run.plan_source records."""
    if settings.AI_PROVIDER == "mock":
        await asyncio.sleep(getattr(provider, "plan_delay", 0))
        return planner.keyword_plan(message, candidates), "mock", None
    text = await complete(
        provider, system=planner.planner_system(candidates, context), messages=turns
    )
    plan = planner.parse_plan(text, candidates)
    if plan is None:
        log.warning("Plan del orquestador inválido, uso ruteo por palabras clave: %r", text[:500])
        return planner.keyword_plan(message, candidates), "fallback", text
    return plan, "model" if plan.assignments else "reply", text


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fingerprint(data: object) -> str:
    return hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _event(ev: dict) -> str:
    return json.dumps(ev, ensure_ascii=False) + "\n"


@router.post("/run")
def run(body: RunIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orch = _get_or_create(db, user)
    reachable, parents = _reachable(db, orch)
    if not reachable:
        raise HTTPException(422, "No hay subdisciplinas conectadas al orquestador")
    explicit = _pick(reachable, body.node_ids) if body.node_ids is not None else None
    messages: list[ChatMessage] = []
    if body.chat_id is not None:
        chat = db.scalar(select(Chat).where(Chat.id == body.chat_id, Chat.user_id == user.id))
        if chat is None:
            raise HTTPException(404, "Chat no encontrado")
        messages = list(
            db.scalars(
                select(ChatMessage)
                .where(ChatMessage.chat_id == chat.id)
                .order_by(ChatMessage.position)
            )
        )
        # A new request in a chat that already ran means the user followed up on
        # those runs (reformulation, correction...): they were not autonomous.
        db.execute(
            update(Run)
            .where(Run.chat_id == chat.id, Run.intervention.is_(False))
            .values(intervention=True)
        )
    turns = _history(messages, body.message, settings.AI_HISTORY_LIMIT)
    skills: dict[str, list[tuple[str, str]]] = {}
    for s in db.scalars(
        select(Skill)
        .where(Skill.orchestrator_id == orch.id, Skill.node_id.in_([n.id for n in reachable]))
        .order_by(Skill.created_at, Skill.id)
    ):
        skills.setdefault(s.node_id, []).append((s.name, s.content))
    sections = {r.key: r.content for r in _context_rows(db, orch)}
    by_id = {n.id: n for n in reachable}
    candidates = [
        planner.Candidate(
            id=n.id,
            area=n.area or "",
            title=n.title or "",
            lead=(by_id[parents[n.id]].title or None) if parents[n.id] in by_id else None,
            skills=skills.get(n.id, []),
        )
        for n in reachable
    ]
    message = body.message
    chat_id = body.chat_id
    persist = body.persist_context

    # Evaluation record, written before streaming so even a failed run is counted.
    record = Run(
        orchestrator_id=orch.id,
        chat_id=chat_id,
        message=message,
        bank_task_id=body.bank_task_id,
        repetition=body.repetition,
        persist_context=persist,
        provider=settings.AI_PROVIDER,
        model=configured_model(),
        graph_hash=_fingerprint(
            [[c.id, c.area, c.title, parents[c.id], c.skills] for c in candidates]
        ),
        context_hash=_fingerprint(sections),
        status="running",
        intervention=False,
        started_at=_now(),
    )
    db.add(record)
    db.commit()
    run_id = record.id

    async def gen():
        provider: ChatProvider | None = None

        def close(status: str, error: str | None = None) -> None:
            record.status = status
            record.error = error
            record.finished_at = _now()
            if provider is not None:
                record.model_reported = getattr(provider, "model_reported", None)
            db.commit()

        try:
            provider = get_provider()
            if explicit is not None:
                await asyncio.sleep(getattr(provider, "plan_delay", 0))
                plan = planner.Plan([planner.Assignment(n.id, None) for n in explicit])
                source, raw = "explicit", None
            else:
                plan, source, raw = await _plan(
                    provider, candidates, turns, message, ctx.prompt_block(sections)
                )
            jobs = []
            for a in plan.assignments:
                n = by_id[a.node_id]
                area, title = n.area or "", n.title or ""
                system = prompts.discipline_system(
                    area, title, skills.get(n.id, []), context=ctx.prompt_block(sections, area)
                )
                jobs.append((n.id, area, title, system, a.task))
            record.plan_source = source
            record.plan_reason = plan.reason or None
            record.plan_raw = raw
            record.reply = plan.reply
            record.planned_at = _now()
            rows = [
                RunNode(
                    run_id=run_id,
                    position=i,
                    node_id=node_id,
                    area=area,
                    title=title,
                    parent_id=parents[node_id],
                    task=task,
                )
                for i, (node_id, area, title, _, task) in enumerate(jobs)
            ]
            db.add_all(rows)
            db.commit()
            yield _event(
                {
                    "type": "plan",
                    "run_id": str(run_id),
                    "nodes": [
                        {"id": i, "area": a, "title": t, "task": task}
                        for i, a, t, _, task in jobs
                    ],
                    "reason": plan.reason or None,
                    # Context sections the nodes received (titles, for the UI).
                    "context": [ctx.title_of(k) for k in ctx.SECTIONS if sections.get(k)],
                }
            )
            results: list[tuple[str, str]] = []
            by_area: dict[str, list[tuple[str, str]]] = {}
            for row, (node_id, area, title, system, task) in zip(rows, jobs):
                row.started_at = _now()
                db.commit()
                yield _event({"type": "node_start", "node_id": node_id})
                parts: list[str] = []
                node_turns = planner.node_turns(turns, message, task, results)
                async for delta in provider.stream(system=system, messages=node_turns):
                    parts.append(delta)
                    yield _event({"type": "node_delta", "node_id": node_id, "text": delta})
                text = "".join(parts)
                row.output = text
                row.finished_at = _now()
                db.commit()
                results.append((title, text))
                if area in ctx.SECTIONS and text.strip():
                    by_area.setdefault(area, []).append((title, text))
                yield _event({"type": "node_done", "node_id": node_id, "text": text})

            async def summarize() -> str:
                if not results:
                    # No specialist was needed: the orchestrator answered itself.
                    return plan.reply or ""
                if settings.AI_PROVIDER == "mock":
                    return f"{prompts.join_es([t for t, _ in results])} completaron su parte."
                return (
                    await complete(
                        provider,
                        system=prompts.ORCHESTRATOR_SYSTEM,
                        messages=[
                            {"role": "user", "content": prompts.summary_request(message, results)}
                        ],
                    )
                ).strip()

            # The closing summary and the memory updates run in parallel. In
            # evaluation mode (persist_context=False) the memory is left as it was.
            curations = (
                [
                    _curate(provider, key, sections.get(key, ""), message, res)
                    for key, res in [(ctx.ORG_KEY, []), *by_area.items()]
                ]
                if persist
                else []
            )
            summary, *updates = await asyncio.gather(summarize(), *curations)
            changed = [(k, c) for k, c in updates if c is not None]
            if changed:
                try:
                    for key, content in changed:
                        _save_context(db, orch, key, content, "ai", chat_id)
                    db.commit()
                except Exception:
                    db.rollback()
                    log.exception("No se pudo guardar el contexto")
                else:
                    yield _event(
                        {
                            "type": "context",
                            "updated": [{"key": k, "title": ctx.title_of(k)} for k, _ in changed],
                        }
                    )
            record.summary = summary
            close("completed")
            yield _event({"type": "summary", "text": summary})
        except ProviderError as e:
            close("error", str(e))
            yield _event({"type": "error", "message": str(e)})
        except Exception:
            log.exception("Error en /orchestrator/run")
            db.rollback()
            close("error", "Error inesperado (ver logs del servidor)")
            yield _event({"type": "error", "message": "Ocurrió un error, intentá de nuevo"})
        finally:
            # Client gone mid-stream (generator closed/cancelled): still record it.
            if record.status == "running":
                try:
                    db.rollback()
                    close("error", "Ejecución interrumpida")
                except Exception:
                    log.exception("No se pudo registrar el fin de la ejecución %s", run_id)

    return StreamingResponse(
        gen(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Run-Id": str(run_id)},
    )
