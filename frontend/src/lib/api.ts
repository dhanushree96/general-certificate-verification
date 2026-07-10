const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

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
  logo_url: string | null
  brand_color: string
  plan: string
}

export interface VerificationStep {
  step: string
  status: string
  detail: string | null
}

export interface VerificationResult {
  result: string
  certificate: Certificate | null
  tenant: Tenant | null
  steps: VerificationStep[]
  verification_id: string | null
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
}

export interface User {
  id: string
  email: string
  role: string
  tenant_id: string | null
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

  verify: (certNumber: string) =>
    request<VerificationResult>(`/api/v1/certificates/${encodeURIComponent(certNumber)}/verify`),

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

  listCertificates: () => request<Certificate[]>('/api/v1/certificates'),


  createCertificate: (data: {
    holder_name: string
    cert_type: string
    issue_date: string
    metadata?: Record<string, unknown>
  }) =>
    request<Certificate>('/api/v1/certificates', {
      method: 'POST',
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
