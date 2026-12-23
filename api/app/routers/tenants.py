from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models import Certificate, Tenant, User, Verification
from app.schemas import (
    TenantBrandingUpdate,
    TenantResponse,
    UsageResponse,
    VerificationLogEntry,
)
from app.services.auth import (
    require_auditor,
    require_platform_admin,
    require_tenant_admin,
    require_tenant_member,
    resolve_authorized_tenant,
)

router = APIRouter(prefix="/tenants", tags=["tenants"])

PLAN_LIMITS = {"starter": 1000, "pro": 10000, "enterprise": None}


@router.get("", response_model=list[TenantResponse])
async def list_tenants(
    _user: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Tenant).order_by(Tenant.name.asc()))
    return [TenantResponse.model_validate(t) for t in result.scalars().all()]


@router.get("/{slug}", response_model=TenantResponse)
async def get_tenant_public(slug: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Tenant).where(Tenant.slug == slug))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant


async def _update_branding(
    slug: str,
    body: TenantBrandingUpdate,
    user: User,
    db: AsyncSession,
) -> Tenant:
    tenant = await resolve_authorized_tenant(db, user, slug)
    fields = body.model_fields_set

    if "display_name" in fields:
        tenant.display_name = body.display_name
    if "logo_url" in fields:
        tenant.logo_url = body.logo_url
    if "primary_color" in fields and body.primary_color is not None:
        tenant.primary_color = body.primary_color
        tenant.brand_color = body.primary_color
    if "accent_color" in fields:
        tenant.accent_color = body.accent_color
    if "support_email" in fields:
        tenant.support_email = str(body.support_email) if body.support_email else None
    if "footer_text" in fields:
        tenant.footer_text = body.footer_text

    await db.flush()
    await db.refresh(tenant)
    return tenant


@router.put("/{slug}/branding", response_model=TenantResponse)
async def put_tenant_branding(
    slug: str,
    body: TenantBrandingUpdate,
    user: User = Depends(require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    return await _update_branding(slug, body, user, db)


@router.patch("/{slug}/branding", response_model=TenantResponse)
async def patch_tenant_branding(
    slug: str,
    body: TenantBrandingUpdate,
    user: User = Depends(require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    return await _update_branding(slug, body, user, db)


@router.get("/{slug}/verifications", response_model=list[VerificationLogEntry])
async def tenant_verifications(
    slug: str,
    user: User = Depends(require_tenant_member),
    db: AsyncSession = Depends(get_db),
):
    tenant = await resolve_authorized_tenant(db, user, slug)

    query = (
        select(Verification, Certificate)
        .options(selectinload(Verification.documents))
        .outerjoin(Certificate, Verification.certificate_id == Certificate.id)
        .where(Certificate.tenant_id == tenant.id)
        .order_by(Verification.created_at.desc())
        .limit(100)
    )
    rows = await db.execute(query)

    entries = []
    for verification, cert in rows.all():
        doc = verification.documents[0] if verification.documents else None
        entries.append(
            VerificationLogEntry(
                id=verification.id,
                certificate_id=verification.certificate_id,
                method=verification.method.value,
                result=verification.result.value,
                ml_risk_score=verification.ml_risk_score,
                record_hash=verification.record_hash,
                created_at=verification.created_at,
                holder_name=cert.holder_name if cert else None,
                cert_number=cert.cert_number if cert else None,
                ocr_extracted=verification.ocr_extracted,
                document_id=doc.id if doc else None,
                doc_type=doc.doc_type.value if doc else None,
                ocr_confidence=doc.ocr_confidence if doc else None,
                rule_checks=doc.rule_checks if doc else None,
            )
        )
    return entries


@router.get("/{slug}/usage", response_model=UsageResponse)
async def tenant_usage(
    slug: str,
    user: User = Depends(require_auditor),
    db: AsyncSession = Depends(get_db),
):
    tenant = await resolve_authorized_tenant(db, user, slug)

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    count_query = (
        select(func.count())
        .select_from(Verification)
        .join(Certificate, Verification.certificate_id == Certificate.id)
        .where(Certificate.tenant_id == tenant.id)
        .where(Verification.created_at >= month_start)
    )
    count_result = await db.execute(count_query)
    count = count_result.scalar() or 0

    return UsageResponse(
        tenant_slug=tenant.slug,
        verifications_this_month=count,
        plan=tenant.plan,
        limit=PLAN_LIMITS.get(tenant.plan),
    )
