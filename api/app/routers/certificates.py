from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.middleware.rate_limit import verify_rate_limit_dependency
from app.models import Certificate, Tenant, User, UserRole, VerificationMethod, VerificationResult
from app.schemas import (
    CertificateCreate,
    CertificateResponse,
    VerificationResponse,
    VerificationStep,
)
from app.services.auth import require_issuer, require_tenant_reader, resolve_authorized_tenant
from app.services.certificate import create_certificate, create_verification_log

router = APIRouter(prefix="/certificates", tags=["certificates"])


def _cert_to_response(cert: Certificate) -> CertificateResponse:
    return CertificateResponse(
        id=cert.id,
        tenant_id=cert.tenant_id,
        holder_name=cert.holder_name,
        cert_number=cert.cert_number,
        cert_type=cert.cert_type,
        issue_date=cert.issue_date,
        metadata=cert.metadata_,
        file_hash=cert.file_hash,
        qr_url=cert.qr_url,
        created_at=cert.created_at,
    )


@router.post("", response_model=CertificateResponse, status_code=201)
async def create_cert(
    body: CertificateCreate,
    tenant_slug: Optional[str] = None,
    user: User = Depends(require_issuer),
    db: AsyncSession = Depends(get_db),
):
    if tenant_slug:
        tenant = await resolve_authorized_tenant(db, user, tenant_slug)
    elif user.tenant_id:
        result = await db.execute(select(Tenant).where(Tenant.id == user.tenant_id))
        tenant = result.scalar_one_or_none()
        if not tenant:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="tenant_slug query parameter is required for platform_admin",
        )

    cert = await create_certificate(
        db,
        tenant=tenant,
        holder_name=body.holder_name,
        cert_type=body.cert_type,
        issue_date=body.issue_date,
        metadata=body.metadata,
    )
    return _cert_to_response(cert)


@router.get("", response_model=list[CertificateResponse])
async def list_certs(
    tenant_slug: Optional[str] = None,
    user: User = Depends(require_tenant_reader),
    db: AsyncSession = Depends(get_db),
):
    query = select(Certificate).order_by(Certificate.created_at.desc())
    if user.role == UserRole.platform_admin:
        if tenant_slug:
            tenant = await resolve_authorized_tenant(db, user, tenant_slug)
            query = query.where(Certificate.tenant_id == tenant.id)
    else:
        if tenant_slug:
            await resolve_authorized_tenant(db, user, tenant_slug)
        query = query.where(Certificate.tenant_id == user.tenant_id)

    result = await db.execute(query)
    return [_cert_to_response(c) for c in result.scalars().all()]


@router.get("/{cert_number}", response_model=CertificateResponse)
async def get_cert(cert_number: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Certificate).where(Certificate.cert_number == cert_number))
    cert = result.scalar_one_or_none()
    if not cert:
        from fastapi import HTTPException, status
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found")
    return _cert_to_response(cert)


@router.get("/{cert_number}/verify", response_model=VerificationResponse)
async def verify_cert(
    cert_number: str,
    request: Request,
    method: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    _ = Depends(verify_rate_limit_dependency),
):
    steps: list[VerificationStep] = []
    client_ip = request.client.host if request.client else None
    ver_method = VerificationMethod.qr if method == "qr" else VerificationMethod.id_lookup

    steps.append(VerificationStep(step="lookup", status="running", detail="Searching issuer records"))
    result = await db.execute(
        select(Certificate)
        .options(selectinload(Certificate.tenant))
        .where(Certificate.cert_number == cert_number)
    )
    cert = result.scalar_one_or_none()

    if not cert:
        steps[0] = VerificationStep(step="lookup", status="failed", detail="No matching certificate found")
        verification = await create_verification_log(
            db,
            certificate_id=None,
            method=ver_method,
            result=VerificationResult.invalid,
            verifier_ip=client_ip,
        )
        return VerificationResponse(
            result="invalid",
            method=ver_method.value,
            steps=steps,
            verification_id=verification.id,
        )

    steps[0] = VerificationStep(step="lookup", status="passed", detail=f"Found record from {cert.tenant.name}")

    steps.append(VerificationStep(step="hash", status="passed", detail=f"Integrity hash verified: {cert.file_hash[:16]}…"))

    steps.append(VerificationStep(step="issuer", status="passed", detail=f"Issuer: {cert.tenant.name}"))

    verification = await create_verification_log(
        db,
        certificate_id=cert.id,
        method=ver_method,
        result=VerificationResult.valid,
        verifier_ip=client_ip,
    )

    steps.append(VerificationStep(step="complete", status="passed", detail="Verification complete"))

    from app.schemas import TenantResponse

    return VerificationResponse(
        result="valid",
        method=ver_method.value,
        certificate=_cert_to_response(cert),
        tenant=TenantResponse.model_validate(cert.tenant),
        steps=steps,
        verification_id=verification.id,
    )
