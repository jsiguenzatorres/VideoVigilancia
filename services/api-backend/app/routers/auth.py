# Sin `from __future__ import annotations`: @limiter.limit envuelve la función y FastAPI resolvería
# las anotaciones en texto contra el módulo de slowapi ("name 'LoginRequest' is not defined").
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Role, User
from ..rate_limit import limiter
from ..schemas import LoginRequest, TokenResponse
from ..security.jwt import create_access_token
from ..security.password import verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute")
def login(request: Request, body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.username == body.username, User.is_active.is_(True)))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales inválidas")

    role = db.get(Role, user.role_id)
    token = create_access_token(user_id=str(user.id), username=user.username, role=role.name)
    return TokenResponse(access_token=token)
