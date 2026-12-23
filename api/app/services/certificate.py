from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timezone
from io import BytesIO
from typing import Optional

import base64
import qrcode
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    Certificate,
    Tenant,
    Verification,
    VerificationMethod,
    VerificationResult,
)


def generate_cert_number(tenant_slug: str) -> str:
    prefix = tenant_slug.upper()[:4]
    suffix = secrets.token_hex(4).upper()
    return f"{prefix}-{suffix}"


def compute_file_hash(data: dict) -> str:
    payload = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def generate_qr_data_url(verify_url: str) -> str:
    qr = qrcode.QRCode(version=1, box_size=10, border=2)
    qr.add_data(verify_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    b64 = base64.b64encode(buffer.getvalue()).decode()
    return f"data:image/png;base64,{b64}"


async def get_last_verification_hash(db: AsyncSession) -> Optional[str]:
    result = await db.execute(
        select(Verification.record_hash).order_by(Verification.created_at.desc()).limit(1)
    )
    return result.scalar_one_or_none()


def compute_record_hash(
    verification_id: uuid.UUID,
    certificate_id: Optional[uuid.UUID],
    method: str,
    result: str,
    prev_hash: Optional[str],
    created_at: datetime,
) -> str:
    payload = f"{verification_id}|{certificate_id}|{method}|{result}|{prev_hash}|{created_at.isoformat()}"
    return hashlib.sha256(payload.encode()).hexdigest()


async def create_verification_log(
    db: AsyncSession,
    *,
    certificate_id: Optional[uuid.UUID],
    method: VerificationMethod,
    result: VerificationResult,
    verifier_ip: Optional[str] = None,
    verifier_user_id: Optional[uuid.UUID] = None,
    ml_risk_score: Optional[float] = None,
    ocr_extracted: Optional[dict] = None,
) -> Verification:
    prev_hash = await get_last_verification_hash(db)
    verification_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)

    record_hash = compute_record_hash(
        verification_id=verification_id,
        certificate_id=certificate_id,
        method=method.value,
        result=result.value,
        prev_hash=prev_hash,
        created_at=created_at,
    )

    verification = Verification(
        id=verification_id,
        certificate_id=certificate_id,
        verifier_ip=verifier_ip,
        verifier_user_id=verifier_user_id,
        method=method,
        result=result,
        ml_risk_score=ml_risk_score,
        ocr_extracted=ocr_extracted,
        record_hash=record_hash,
        prev_hash=prev_hash,
        created_at=created_at,
    )
    db.add(verification)
    await db.flush()
    return verification


async def create_certificate(
    db: AsyncSession,
    tenant: Tenant,
    holder_name: str,
    cert_type: str,
    issue_date: datetime,
    metadata: Optional[dict] = None,
) -> Certificate:
    cert_number = generate_cert_number(tenant.slug)
    while True:
        existing = await db.execute(
            select(Certificate).where(Certificate.cert_number == cert_number)
        )
        if not existing.scalar_one_or_none():
            break
        cert_number = generate_cert_number(tenant.slug)

    hash_data = {
        "tenant_id": str(tenant.id),
        "holder_name": holder_name,
        "cert_number": cert_number,
        "cert_type": cert_type,
        "issue_date": issue_date.isoformat(),
        "metadata": metadata or {},
    }
    file_hash = compute_file_hash(hash_data)

    verify_url = (
        f"{settings.effective_public_verify_base_url}/verify"
        f"?cert={cert_number}&tenant={tenant.slug}"
    )
    qr_url = generate_qr_data_url(verify_url)

    certificate = Certificate(
        tenant_id=tenant.id,
        holder_name=holder_name,
        cert_number=cert_number,
        cert_type=cert_type,
        issue_date=issue_date,
        metadata_=metadata,
        file_hash=file_hash,
        qr_url=qr_url,
    )
    db.add(certificate)
    await db.flush()
    return certificate
