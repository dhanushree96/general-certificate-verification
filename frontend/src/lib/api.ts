export const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '')

export interface Certificate {
  id: string
  tenant_id: string
  holder_name: string
  cert_number: string
  cert_type: string
  issue_date: string
  metadata: Record<string, unknown> | null
  file_hash: string
  qr_url: string | null
  created_at: string
}

export interface Tenant {
  id: string
  name: string
  slug: string
  display_name?: string | null
  logo_url: string | null
  brand_color: string
  primary_color?: string | null
  accent_color?: string | null
  support_email?: string | null
  footer_text?: string | null
  plan: string
}

export interface TenantBrandingUpdate {
  display_name?: string | null
  logo_url?: string | null
  primary_color?: string | null
  accent_color?: string | null
  support_email?: string | null
  footer_text?: string | null
}

export interface VerificationStep {
  step: string
  status: string
  detail: string | null
}

export interface RuleCheckResult {
  rule: string
  label: string
  status: 'passed' | 'warning' | 'failed' | 'info' | string
  detail: string
}

export interface OcrLineItem {
  text: string
  confidence: number
}

export interface OcrExtractionResult {
  doc_type: string
  id_number: string | null
  name: string | null
  issuer: string | null
  cert_type: string | null
  dob: string | null
  issue_date: string | null
  raw_text: string
  lines: OcrLineItem[]
  line_count: number
  average_confidence: number
  min_confidence: number
  low_confidence_lines: number
  engine: string
}

export interface DocumentRecord {
  id: string
  verification_id: string
  storage_url: string
  doc_type: string
  original_filename: string | null
  file_hash: string | null
  content_type: string | null
  file_size: number | null
  ocr_confidence: number | null
  created_at: string
}

export interface VerificationResult {
  result: string
  method?: string | null
  certificate: Certificate | null
  tenant: Tenant | null
  steps: VerificationStep[]
  verification_id: string | null
  ocr_extracted?: OcrExtractionResult | null
  rule_checks?: RuleCheckResult[]
  anomaly_flags?: string[]
  document?: DocumentRecord | null
  ml_risk_score?: number | null
  ml_label?: string | null
  ml_model_version?: string | null
  ml_latency_ms?: number | null
}

export interface VerificationLogEntry {
  id: string
  certificate_id: string | null
  method: string
  result: string
  ml_risk_score: number | null
  record_hash: string
  created_at: string
  holder_name: string | null
  cert_number: string | null
  ocr_extracted?: Record<string, unknown> | null
  document_id?: string | null
  doc_type?: string | null
  ocr_confidence?: number | null
  rule_checks?: RuleCheckResult[] | null
}

export interface User {
  id: string
  email: string
  role: string
  tenant_id: string | null
  tenant_slug?: string | null
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

function getToken(): string | null {
  return localStorage.getItem('access_token')
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken()
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  }
  if (token) headers['Authorization'] = `Bearer ${token}`
  if (!(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json'
  }

  const res = await fetch(`${API_URL}${path}`, { ...options, headers })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || 'Request failed')
  }
  return res.json()
}

export const api = {
  login: (email: string, password: string) =>
    request<TokenResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  me: () => request<User>('/api/v1/auth/me'),

  verify: (certNumber: string, method?: 'id_lookup' | 'qr') => {
    const qs = method ? `?method=${encodeURIComponent(method)}` : ''
    return request<VerificationResult>(
      `/api/v1/certificates/${encodeURIComponent(certNumber)}/verify${qs}`
    )
  },

  verifyUpload: (file: File, certNumber?: string, docType?: string) => {
    const formData = new FormData()
    formData.append('file', file)
    if (certNumber) formData.append('cert_number', certNumber)
    if (docType) formData.append('doc_type', docType)
    return request<VerificationResult>('/api/v1/verify/upload', {
      method: 'POST',
      body: formData,
    })
  },

  listCertificates: (tenantSlug?: string) => {
    const qs = tenantSlug ? `?tenant_slug=${encodeURIComponent(tenantSlug)}` : ''
    return request<Certificate[]>(`/api/v1/certificates${qs}`)
  },

  createCertificate: (
    data: {
      holder_name: string
      cert_type: string
      issue_date: string
      metadata?: Record<string, unknown>
    },
    tenantSlug?: string
  ) => {
    const qs = tenantSlug ? `?tenant_slug=${encodeURIComponent(tenantSlug)}` : ''
    return request<Certificate>(`/api/v1/certificates${qs}`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  listTenants: () => request<Tenant[]>('/api/v1/tenants'),

  updateTenantBranding: (slug: string, data: TenantBrandingUpdate) =>
    request<Tenant>(`/api/v1/tenants/${encodeURIComponent(slug)}/branding`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),

  tenantVerifications: (slug: string) =>
    request<VerificationLogEntry[]>(`/api/v1/tenants/${slug}/verifications`),

  getTenant: (slug: string) => request<Tenant>(`/api/v1/tenants/${slug}`),

  tenantUsage: (slug: string) =>
    request<{ verifications_this_month: number; plan: string; limit: number | null }>(
      `/api/v1/tenants/${slug}/usage`
    ),
}

export function setAuthToken(token: string) {
  localStorage.setItem('access_token', token)
}

export function clearAuthToken() {
  localStorage.removeItem('access_token')
}
