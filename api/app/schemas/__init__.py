from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    role: str
    tenant_id: Optional[UUID]
    tenant_slug: Optional[str] = None


class TenantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    display_name: Optional[str] = None
    logo_url: Optional[str] = None
    brand_color: str
    primary_color: Optional[str] = None
    accent_color: Optional[str] = None
    support_email: Optional[str] = None
    footer_text: Optional[str] = None
    plan: str


class TenantBrandingUpdate(BaseModel):
    display_name: Optional[str] = Field(None, max_length=255)
    logo_url: Optional[str] = Field(None, max_length=512)
    primary_color: Optional[str] = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")
    accent_color: Optional[str] = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")
    support_email: Optional[EmailStr] = None
    footer_text: Optional[str] = Field(None, max_length=512)

    @field_validator("display_name", "logo_url", "footer_text", "support_email", mode="before")
    @classmethod
    def _empty_str_to_none(cls, v: Any) -> Any:
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v

    @field_validator("logo_url")
    @classmethod
    def _validate_logo_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        lower = v.lower()
        if not (
            lower.startswith("https://")
            or lower.startswith("http://")
            or lower.startswith("/")
            or lower.startswith("data:image/")
        ):
            raise ValueError("logo_url must start with https://, http://, /, or data:image/")
        return v


class CertificateCreate(BaseModel):
    holder_name: str = Field(..., min_length=1, max_length=255)
    cert_type: str = Field(..., min_length=1, max_length=100)
    issue_date: datetime
    metadata: Optional[dict] = None


class CertificateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    holder_name: str
    cert_number: str
    cert_type: str
    issue_date: datetime
    metadata: Optional[dict] = Field(None, validation_alias="metadata_")
    file_hash: str
    qr_url: Optional[str]
    created_at: datetime


class VerificationStep(BaseModel):
    step: str
    status: str
    detail: Optional[str] = None


class RuleCheckResult(BaseModel):
    rule: str
    label: str
    status: str  # passed, warning, failed, info
    detail: str


class OcrLineItem(BaseModel):
    text: str
    confidence: float


class OcrExtractionResult(BaseModel):
    doc_type: str = "other"
    id_number: Optional[str] = None
    name: Optional[str] = None
    issuer: Optional[str] = None
    cert_type: Optional[str] = None
    dob: Optional[str] = None
    issue_date: Optional[str] = None
    raw_text: str = ""
    lines: List[OcrLineItem] = []
    line_count: int = 0
    average_confidence: float = 0.0
    min_confidence: float = 0.0
    low_confidence_lines: int = 0
    engine: str = "easyocr"


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    verification_id: UUID
    storage_url: str
    doc_type: str
    original_filename: Optional[str] = None
    file_hash: Optional[str] = None
    content_type: Optional[str] = None
    file_size: Optional[int] = None
    ocr_confidence: Optional[float] = None
    created_at: datetime


class VerificationResponse(BaseModel):
    result: str
    method: Optional[str] = None
    certificate: Optional[CertificateResponse] = None
    tenant: Optional[TenantResponse] = None
    steps: List[VerificationStep] = []
    verification_id: Optional[UUID] = None
    ocr_extracted: Optional[OcrExtractionResult] = None
    rule_checks: List[RuleCheckResult] = []
    anomaly_flags: List[str] = []
    document: Optional[DocumentResponse] = None
    ml_risk_score: Optional[float] = None
    ml_label: Optional[str] = None
    ml_model_version: Optional[str] = None
    ml_latency_ms: Optional[float] = None


class VerificationLogEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    certificate_id: Optional[UUID]
    method: str
    result: str
    ml_risk_score: Optional[float]
    record_hash: str
    created_at: datetime
    holder_name: Optional[str] = None
    cert_number: Optional[str] = None
    ocr_extracted: Optional[dict[str, Any]] = None
    document_id: Optional[UUID] = None
    doc_type: Optional[str] = None
    ocr_confidence: Optional[float] = None
    rule_checks: Optional[list[dict[str, Any]]] = None


class UsageResponse(BaseModel):
    tenant_slug: str
    verifications_this_month: int
    plan: str
    limit: Optional[int] = None
