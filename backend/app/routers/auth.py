from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas import LoginIn, RegisterIn, RegisterOut, TokenOut, UserOut
from app.security import (
    DUMMY_HASH,
    create_access_token,
    expires_in_seconds,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

EXISTS = HTTPException(status.HTTP_409_CONFLICT, "Ya existe una cuenta con ese email")


def _norm(email: str) -> str:
    return email.strip().lower()


@router.post("/register", status_code=201, response_model=RegisterOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = _norm(body.email)
    if db.scalar(select(User).where(User.email == email)):
        raise EXISTS
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise EXISTS
    db.refresh(user)
    return RegisterOut(
        user=UserOut.model_validate(user),
        access_token=create_access_token(user.id),
        expires_in=expires_in_seconds(),
    )


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == _norm(body.email)))
    if user is None:
        verify_password(body.password, DUMMY_HASH)
        ok = False
    else:
        ok = verify_password(body.password, user.password_hash)
    if not ok:
        raise HTTPException(401, "Credenciales inválidas")
    return TokenOut(
        access_token=create_access_token(user.id), expires_in=expires_in_seconds()
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=204)
def logout():
    """No-op: el JWT es stateless, no hay revocación del lado del servidor.
    El cliente debe descartar el token."""
    return Response(status_code=204)
