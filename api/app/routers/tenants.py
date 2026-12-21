from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models import Certificate, Tenant, User, Verification
from app.schemas import UsageResponse, VerificationLogEntry, TenantResponse
from app.services.auth import require_tenant_admin, require_tenant_member


router = APIRouter(prefix="/tenants", tags=["tenants"])

PLAN_LIMITS = {"starter": 1000, "pro": 10000, "enterprise": None}


@router.get("/{slug}", response_model=TenantResponse)
async def get_tenant_public(slug: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Tenant).where(Tenant.slug == slug))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant


@router.get("/{slug}/verifications", response_model=list[VerificationLogEntry])

async def tenant_verifications(
    slug: str,
    user: User = Depends(require_tenant_member),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Tenant).where(Tenant.slug == slug))
    tenant = result.scalar_one_or_none()
    if not tenant or tenant.id != user.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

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
    user: User = Depends(require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Tenant).where(Tenant.slug == slug))
    tenant = result.scalar_one_or_none()
    if not tenant or tenant.id != user.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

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
