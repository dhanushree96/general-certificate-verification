from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import uuid
from typing import List, Optional

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.db.session import get_db
from app.middleware.rate_limit import rate_limit_dependency
from app.models import (
    Certificate,
    Document,
    DocumentType,
    Verification,
    VerificationMethod,
    VerificationResult,
)
from app.schemas import (
    CertificateResponse,
    DocumentResponse,
    OcrExtractionResult,
    RuleCheckResult,
    TenantResponse,
    VerificationResponse,
    VerificationStep,
)
from app.services.certificate import create_verification_log
from app.services.ocr import OCRService
from app.services.rules import evaluate_document_rules
from app.services.storage import storage_service

logger = logging.getLogger("certverify")
router = APIRouter(prefix="/verify", tags=["verify"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".pdf"}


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


async def _call_ml_service(
    filename: str, content: bytes, content_type: Optional[str]
) -> tuple[Optional[float], str, str, Optional[str], Optional[str], Optional[float]]:
    """
    Query the Phase 3 ML forgery microservice with a short timeout.
    Returns (risk_score_or_none, status_for_step, detail, label, model_version, latency_ms)
    and falls back gracefully if the ML service is down or returns an error.
    """
    timeout = float(getattr(settings, "ML_SERVICE_TIMEOUT", 2.0))
    ml_url = f"{settings.ML_SERVICE_URL.rstrip('/')}/predict"
    try:
        files = {"file": (filename, content, content_type or "application/octet-stream")}
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(ml_url, files=files)
            if response.status_code == 200:
                ml_data = response.json()
                raw_score = float(ml_data.get("risk_score", 0.0))
                score = max(0.0, min(1.0, raw_score))
                label = str(
                    ml_data.get(
                        "label",
                        "forged" if score >= 0.70 else ("suspicious" if score >= 0.35 else "genuine"),
                    )
                ).lower()
                model_version = ml_data.get("model_version")
                latency_val = ml_data.get("latency_ms")
                latency_ms = float(latency_val) if latency_val is not None else None
                step_status = "passed" if score < 0.35 else ("warning" if score < 0.70 else "failed")
                detail = f"ML tamper risk score: {score:.2f} ({label.upper()})"
                if model_version:
                    detail = f"{detail} · {model_version}"
                return score, step_status, detail, label, model_version, latency_ms
            logger.warning(
                f"ML service returned HTTP {response.status_code} at {ml_url}; falling back gracefully."
            )
    except Exception as e:
        logger.warning(f"ML service unreachable at {ml_url}: {e}; continuing without ML score.")

    return (
        None,
        "info",
        "ML forgery detection unavailable (continuing with OCR + rule checks)",
        None,
        None,
        None,
    )


_call_ml_stub = _call_ml_service


@router.post("/upload", response_model=VerificationResponse)
async def verify_upload(
    request: Request,
    file: UploadFile = File(...),
    cert_number: Optional[str] = Form(None),
    doc_type: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    _ = Depends(rate_limit_dependency),
):
    """
    Public document upload verification endpoint (Phase 2).
    Accepts PNG, JPG, JPEG, or PDF; runs EasyOCR extraction, rule-based checks,
    stores the document, and records a hash-chained verification ledger entry.
    """
    client_ip = request.client.host if request.client else None
    steps: List[VerificationStep] = []

    filename = file.filename or "uploaded_doc.png"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{ext}'. Allowed formats: PNG, JPG, JPEG, PDF.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File exceeds 10 MB upload limit.",
        )

    file_sha256 = hashlib.sha256(content).hexdigest()

    # 1. Persist uploaded file
    unique_filename = f"{uuid.uuid4()}{ext}"
    try:
        storage_url = storage_service.upload_file(content, unique_filename)
    except Exception as e:
        logger.error(f"Storage upload failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Storage upload failed",
        )

    steps.append(
        VerificationStep(
            step="upload",
            status="passed",
            detail=f"Stored {filename} ({len(content) / 1024:.1f} KB)",
        )
    )

    # 2. Run EasyOCR extraction in worker thread
    ocr_data = await asyncio.to_thread(OCRService.parse_document_fields, content, filename)
    if doc_type and doc_type in {"certificate", "aadhaar", "pan", "other"}:
        ocr_data["doc_type"] = doc_type

    ocr_summary = (
        f"Extracted {ocr_data['line_count']} lines ({ocr_data['average_confidence']:.0%} avg confidence)"
        if ocr_data["line_count"] > 0
        else "No readable text detected by EasyOCR"
    )
    steps.append(
        VerificationStep(
            step="ocr",
            status="passed" if ocr_data["line_count"] > 0 else "failed",
            detail=ocr_summary,
        )
    )

    # 3. Lookup candidate certificate record if applicable
    supplied_cert = cert_number.strip().upper() if cert_number and cert_number.strip() else None
    lookup_num = supplied_cert or (
        ocr_data["id_number"] if ocr_data.get("doc_type") == "certificate" else None
    )

    matched_cert: Optional[Certificate] = None
    if lookup_num:
        result = await db.execute(
            select(Certificate)
            .options(selectinload(Certificate.tenant))
            .where(Certificate.cert_number == lookup_num.upper())
        )
        matched_cert = result.scalar_one_or_none()

    # 4. Non-blocking Phase 3 ML forgery check (graceful fallback if offline)
    (
        ml_risk_score,
        ml_step_status,
        ml_step_detail,
        ml_label,
        ml_model_version,
        ml_latency_ms,
    ) = await _call_ml_service(filename, content, file.content_type)
    steps.append(
        VerificationStep(step="forgery", status=ml_step_status, detail=ml_step_detail)
    )

    # 5. Run Phase 2 rule-based checks
    verification_result, rule_checks, anomaly_flags = evaluate_document_rules(
        ocr_data=ocr_data,
        filename=filename,
        file_sha256=file_sha256,
        supplied_cert_number=supplied_cert,
        matched_cert=matched_cert,
        ml_risk_score=ml_risk_score,
    )

    failed_or_warn = [r["detail"] for r in rule_checks if r["status"] in ("failed", "warning")]
    integrity_detail = (
        "; ".join(failed_or_warn[:3])
        if failed_or_warn
        else f"All {len(rule_checks)} rule checks passed."
    )
    steps.append(
        VerificationStep(
            step="integrity",
            status=(
                "passed"
                if verification_result == VerificationResult.valid
                else ("failed" if verification_result == VerificationResult.invalid else "warning")
            ),
            detail=integrity_detail,
        )
    )

    # 6. Record append-only hash-chained verification entry
    ocr_persisted = {
        **ocr_data,
        "anomaly_flags": anomaly_flags,
    }
    verification = await create_verification_log(
        db,
        certificate_id=matched_cert.id if matched_cert else None,
        method=VerificationMethod.upload,
        result=verification_result,
        verifier_ip=client_ip,
        ml_risk_score=ml_risk_score,
        ocr_extracted=ocr_persisted,
    )

    # 7. Record uploaded Document entity
    doc_type_map = {
        "certificate": DocumentType.certificate,
        "aadhaar": DocumentType.aadhaar,
        "pan": DocumentType.pan,
    }
    doc_type_enum = doc_type_map.get(ocr_data.get("doc_type", "other"), DocumentType.other)

    document = Document(
        id=uuid.uuid4(),
        verification_id=verification.id,
        storage_url=storage_url,
        doc_type=doc_type_enum,
        original_filename=filename[:255],
        file_hash=file_sha256,
        content_type=(file.content_type or "application/octet-stream")[:100],
        file_size=len(content),
        ocr_confidence=ocr_data.get("average_confidence"),
        rule_checks=rule_checks,
    )
    db.add(document)
    await db.flush()

    steps.append(
        VerificationStep(
            step="complete",
            status="passed",
            detail=f"Recorded on hash-chained ledger ({verification.record_hash[:12]}…)",
        )
    )

    return VerificationResponse(
        result=verification_result.value,
        method=VerificationMethod.upload.value,
        certificate=_cert_to_response(matched_cert) if matched_cert else None,
        tenant=TenantResponse.model_validate(matched_cert.tenant) if matched_cert else None,
        steps=steps,
        verification_id=verification.id,
        ocr_extracted=OcrExtractionResult(**ocr_data),
        rule_checks=[RuleCheckResult(**r) for r in rule_checks],
        anomaly_flags=anomaly_flags,
        document=DocumentResponse(
            id=document.id,
            verification_id=document.verification_id,
            storage_url=document.storage_url,
            doc_type=document.doc_type.value,
            original_filename=document.original_filename,
            file_hash=document.file_hash,
            content_type=document.content_type,
            file_size=document.file_size,
            ocr_confidence=document.ocr_confidence,
            created_at=document.created_at,
        ),
        ml_risk_score=ml_risk_score,
        ml_label=ml_label,
        ml_model_version=ml_model_version,
        ml_latency_ms=ml_latency_ms,
    )


@router.get("/{verification_id}", response_model=VerificationResponse)
async def get_verification_detail(
    verification_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve a recorded verification result including OCR extraction and document metadata."""
    result = await db.execute(
        select(Verification)
        .options(
            selectinload(Verification.certificate).selectinload(Certificate.tenant),
            selectinload(Verification.documents),
        )
        .where(Verification.id == verification_id)
    )
    verification = result.scalar_one_or_none()
    if not verification:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification not found")

    doc = verification.documents[0] if verification.documents else None
    ocr_raw = verification.ocr_extracted or None
    ocr_model = None
    anomaly_flags: List[str] = []
    if ocr_raw:
        anomaly_flags = list(ocr_raw.get("anomaly_flags", []))
        try:
            ocr_model = OcrExtractionResult(**{k: v for k, v in ocr_raw.items() if k != "anomaly_flags"})
        except Exception:
            ocr_model = None

    rule_checks = [RuleCheckResult(**r) for r in (doc.rule_checks or [])] if doc and doc.rule_checks else []

    return VerificationResponse(
        result=verification.result.value,
        method=verification.method.value,
        certificate=_cert_to_response(verification.certificate) if verification.certificate else None,
        tenant=(
            TenantResponse.model_validate(verification.certificate.tenant)
            if verification.certificate and verification.certificate.tenant
            else None
        ),
        steps=[],
        verification_id=verification.id,
        ocr_extracted=ocr_model,
        rule_checks=rule_checks,
        anomaly_flags=anomaly_flags,
        document=(
            DocumentResponse(
                id=doc.id,
                verification_id=doc.verification_id,
                storage_url=doc.storage_url,
                doc_type=doc.doc_type.value,
                original_filename=doc.original_filename,
                file_hash=doc.file_hash,
                content_type=doc.content_type,
                file_size=doc.file_size,
                ocr_confidence=doc.ocr_confidence,
                created_at=doc.created_at,
            )
            if doc
            else None
        ),
        ml_risk_score=verification.ml_risk_score,
        ml_label=(
            "forged"
            if verification.ml_risk_score >= 0.70
            else ("suspicious" if verification.ml_risk_score >= 0.35 else "genuine")
        )
        if verification.ml_risk_score is not None
        else None,
    )
