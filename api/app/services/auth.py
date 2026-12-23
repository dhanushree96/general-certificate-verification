from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import decode_token
from app.db.session import get_db
from app.models import Tenant, User, UserRole

security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    if not credentials:
        return None
    payload = decode_token(credentials.credentials)
    if not payload or payload.get("type") != "access":
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    try:
        parsed_uid = UUID(str(user_id))
    except ValueError:
        return None

    result = await db.execute(
        select(User).options(selectinload(User.tenant)).where(User.id == parsed_uid)
    )
    user = result.scalar_one_or_none()
    if not user:
        return None

    # Validate JWT claims match authoritative user record
    claim_role = payload.get("role")
    if claim_role and claim_role != user.role.value:
        return None
    claim_tenant = payload.get("tenant_id")
    db_tenant = str(user.tenant_id) if user.tenant_id else None
    if "tenant_id" in payload and claim_tenant != db_tenant:
        return None

    return user


async def require_auth(user: Optional[User] = Depends(get_current_user)) -> User:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(*allowed_roles: UserRole, require_tenant: bool = True):
    """Build a FastAPI dependency enforcing allowed UserRole(s) and tenant binding."""

    async def _dependency(user: User = Depends(require_auth)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role.value}' is not authorized for this action",
            )
        if require_tenant and user.role != UserRole.platform_admin and not user.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tenant assigned to this account",
            )
        return user

    return _dependency


require_platform_admin = require_roles(UserRole.platform_admin, require_tenant=False)
require_tenant_admin = require_roles(UserRole.platform_admin, UserRole.tenant_admin)
require_issuer = require_roles(UserRole.platform_admin, UserRole.tenant_admin, UserRole.issuer)
require_auditor = require_roles(UserRole.platform_admin, UserRole.tenant_admin, UserRole.auditor)
require_tenant_reader = require_roles(
    UserRole.platform_admin,
    UserRole.tenant_admin,
    UserRole.issuer,
    UserRole.auditor,
    UserRole.viewer,
    UserRole.verifier,
)
require_tenant_member = require_roles(
    UserRole.platform_admin,
    UserRole.tenant_admin,
    UserRole.auditor,
    UserRole.viewer,
    UserRole.verifier,
)


async def resolve_authorized_tenant(
    db: AsyncSession,
    user: User,
    slug: str,
) -> Tenant:
    """
    Fetch tenant by slug and enforce strict tenant isolation (403 on cross-tenant access).
    platform_admin may access any tenant.
    """
    result = await db.execute(select(Tenant).where(Tenant.slug == slug))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    if user.role != UserRole.platform_admin and tenant.id != user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-tenant access denied",
        )
    return tenant
