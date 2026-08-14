from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..security.rbac import require_role

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("")
def list_users(db: Session = Depends(get_db), _user=Depends(require_role("admin"))):
    users = db.scalars(select(User)).all()
    return [{"id": str(u.id), "username": u.username, "email": u.email, "is_active": u.is_active} for u in users]


# TODO (Fase 5): POST para crear usuarios (hasheando con security/password.py),
# PUT para cambiar rol/estado, DELETE. Por ahora el único usuario se crea con
# scripts/seed_admin_user.py.
