from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Role, User
from ..schemas import PasswordResetIn, UserCreate, UserOut, UserUpdate
from ..security.password import hash_password
from ..security.rbac import CurrentUser, require_role

router = APIRouter(prefix="/api/users", tags=["users"])


def _to_out(user: User, role_name: str) -> UserOut:
    return UserOut(id=str(user.id), username=user.username, email=user.email, role=role_name, is_active=user.is_active)


def _role_id_for(name: str, db: Session) -> int:
    role_id = db.scalar(select(Role.id).where(Role.name == name))
    if role_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Rol desconocido: {name!r}")
    return role_id


def _get_user_or_404(user_id: str, db: Session) -> User:
    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="user_id inválido") from None
    user = db.get(User, user_uuid)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    return user


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _user=Depends(require_role("admin"))):
    rows = db.execute(select(User, Role.name).join(Role, User.role_id == Role.id)).all()
    return [_to_out(u, role_name) for u, role_name in rows]


@router.post("", response_model=UserOut)
def create_user(
    body: UserCreate,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin")),
):
    if len(body.password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña debe tener al menos 8 caracteres"
        )

    role_id = _role_id_for(body.role, db)
    user = User(
        username=body.username,
        email=body.email,
        password_hash=hash_password(body.password),
        role_id=role_id,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El usuario o el email ya existen") from exc
    db.refresh(user)
    return _to_out(user, body.role)


@router.put("/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    body: UserUpdate,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_role("admin")),
):
    user = _get_user_or_404(user_id, db)
    if body.role is not None:
        user.role_id = _role_id_for(body.role, db)
    if body.is_active is not None:
        if str(user.id) == current.user_id and not body.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes desactivar tu propia cuenta"
            )
        user.is_active = body.is_active
    db.commit()
    db.refresh(user)
    role_name = db.scalar(select(Role.name).where(Role.id == user.role_id))
    return _to_out(user, role_name)


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def reset_password(
    user_id: str,
    body: PasswordResetIn,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin")),
) -> None:
    if len(body.new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña debe tener al menos 8 caracteres"
        )
    user = _get_user_or_404(user_id, db)
    user.password_hash = hash_password(body.new_password)
    db.commit()


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_role("admin")),
) -> None:
    if user_id == current.user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes eliminar tu propia cuenta")
    user = _get_user_or_404(user_id, db)
    db.delete(user)
    db.commit()
