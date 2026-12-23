from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import (
    create_access_token,
    create_refresh_token,
    verify_password,
)
from app.db.session import get_db
from app.middleware.rate_limit import auth_rate_limit_dependency
from app.models import User
from app.schemas import LoginRequest, TokenResponse, UserResponse
from app.services.auth import require_auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    db: AsyncSession = Depends(get_db),
    _ = Depends(auth_rate_limit_dependency),
):
    result = await db.execute(
        select(User).options(selectinload(User.tenant)).where(User.email == body.email)
    )
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token_data = {
        "sub": str(user.id),
        "role": user.role.value,
        "tenant_id": str(user.tenant_id) if user.tenant_id else None,
        "tenant_slug": user.tenant.slug if user.tenant else None,
    }
    return TokenResponse(
        access_token=create_access_token(token_data),
        refresh_token=create_refresh_token(token_data),
    )


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(require_auth)):
    return UserResponse(
        id=user.id,
        email=user.email,
        role=user.role.value,
        tenant_id=user.tenant_id,
        tenant_slug=user.tenant.slug if user.tenant else None,
    )
