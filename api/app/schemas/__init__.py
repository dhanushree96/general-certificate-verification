from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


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


class TenantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    logo_url: Optional[str]
    brand_color: str
    plan: str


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


class VerificationResponse(BaseModel):
    result: str
    certificate: Optional[CertificateResponse] = None
    tenant: Optional[TenantResponse] = None
    steps: List[VerificationStep] = []
    verification_id: Optional[UUID] = None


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


class UsageResponse(BaseModel):
    tenant_slug: str
    verifications_this_month: int
    plan: str
    limit: Optional[int] = None
