import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Chat, ChatMessage, User
from app.schemas import (
    ChatCreateIn,
    ChatOut,
    ChatPatchIn,
    ChatSummaryOut,
    MessageIn,
    MessageOut,
)

router = APIRouter(prefix="/chats", tags=["chats"])


def _chat(db: Session, user: User, chat_id: uuid.UUID) -> Chat:
    chat = db.scalar(select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id))
    if chat is None:
        raise HTTPException(404, "Chat no encontrado")
    return chat


def _messages(db: Session, chat: Chat) -> list[ChatMessage]:
    return list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.chat_id == chat.id)
            .order_by(ChatMessage.position)
        )
    )


def _out(db: Session, chat: Chat) -> ChatOut:
    return ChatOut(
        **ChatSummaryOut.model_validate(chat).model_dump(),
        messages=[MessageOut.model_validate(m) for m in _messages(db, chat)],
    )


@router.get("", response_model=list[ChatSummaryOut])
def list_chats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(
        select(Chat).where(Chat.user_id == user.id).order_by(Chat.created_at.desc(), Chat.id)
    ).all()


@router.post("", status_code=201, response_model=ChatOut)
def create_chat(
    body: ChatCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    chat = Chat(user_id=user.id, title=body.title)
    db.add(chat)
    db.flush()
    db.add_all(
        ChatMessage(chat_id=chat.id, position=i, **m.model_dump())
        for i, m in enumerate(body.messages)
    )
    db.commit()
    db.refresh(chat)
    return _out(db, chat)


@router.get("/{chat_id}", response_model=ChatOut)
def get_chat(
    chat_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return _out(db, _chat(db, user, chat_id))


@router.patch("/{chat_id}", response_model=ChatSummaryOut)
def patch_chat(
    chat_id: uuid.UUID,
    body: ChatPatchIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = _chat(db, user, chat_id)
    chat.title = body.title
    chat.updated_at = func.now()
    db.commit()
    db.refresh(chat)
    return chat


@router.delete("/{chat_id}", status_code=204)
def delete_chat(
    chat_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    db.delete(_chat(db, user, chat_id))
    db.commit()
    return Response(status_code=204)


@router.post("/{chat_id}/messages", status_code=201, response_model=MessageOut)
def add_message(
    chat_id: uuid.UUID,
    body: MessageIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = _chat(db, user, chat_id)
    last = db.scalar(select(func.max(ChatMessage.position)).where(ChatMessage.chat_id == chat.id))
    msg = ChatMessage(chat_id=chat.id, position=0 if last is None else last + 1, **body.model_dump())
    db.add(msg)
    chat.updated_at = func.now()
    db.commit()
    db.refresh(msg)
    return msg
