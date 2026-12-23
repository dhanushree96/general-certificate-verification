import { useState, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import {
  api,
  clearAuthToken,
  type Tenant,
  type TenantBrandingUpdate,
  type VerificationLogEntry,
} from '../lib/api'

type DashboardTab = 'overview' | 'branding'

export default function DashboardPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [selectedLog, setSelectedLog] = useState<VerificationLogEntry | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [tenantSlug, setTenantSlug] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<DashboardTab>('overview')

  const { data: user, isLoading: userLoading, isError } = useQuery({
    queryKey: ['me'],
    queryFn: api.me,
  })

  const role = user?.role || ''
  const isPlatformAdmin = role === 'platform_admin'
  const canIssue = ['platform_admin', 'tenant_admin', 'issuer'].includes(role)
  const canViewVerifications = [
    'platform_admin',
    'tenant_admin',
    'auditor',
    'viewer',
    'verifier',
  ].includes(role)
  const canViewUsage = ['platform_admin', 'tenant_admin', 'auditor'].includes(role)
  const canManageBranding = ['platform_admin', 'tenant_admin'].includes(role)

  const { data: allTenants } = useQuery({
    queryKey: ['tenants'],
    queryFn: api.listTenants,
    enabled: Boolean(user) && isPlatformAdmin,
  })

  useEffect(() => {
    if (!user) return
    if (isPlatformAdmin) {
      if (!tenantSlug && allTenants && allTenants.length > 0) {
        setTenantSlug(allTenants[0].slug)
      }
    } else if (user.tenant_slug && tenantSlug !== user.tenant_slug) {
      setTenantSlug(user.tenant_slug)
    }
  }, [user, isPlatformAdmin, allTenants, tenantSlug])

  useEffect(() => {
    if (!canManageBranding && activeTab === 'branding') {
      setActiveTab('overview')
    }
  }, [canManageBranding, activeTab])

  const { data: activeTenant } = useQuery({
    queryKey: ['tenant', tenantSlug],
    queryFn: () => api.getTenant(tenantSlug!),
    enabled: Boolean(tenantSlug),
  })

  const { data: certificates } = useQuery({
    queryKey: ['certificates', isPlatformAdmin ? tenantSlug : 'own'],
    queryFn: () => api.listCertificates(isPlatformAdmin && tenantSlug ? tenantSlug : undefined),
    enabled: Boolean(user) && (!isPlatformAdmin || Boolean(tenantSlug)),
  })

  const { data: verifications } = useQuery({
    queryKey: ['verifications', tenantSlug],
    queryFn: () => api.tenantVerifications(tenantSlug!),
    enabled: Boolean(tenantSlug) && canViewVerifications,
    refetchInterval: 15_000,
  })

  const { data: usage } = useQuery({
    queryKey: ['usage', tenantSlug],
    queryFn: () => api.tenantUsage(tenantSlug!),
    enabled: Boolean(tenantSlug) && canViewUsage,
  })

  if (isError) {
    navigate('/login')
    return null
  }

  if (userLoading) {
    return (
      <div className="max-w-5xl mx-auto px-6 py-20 text-center text-ledger-muted">
        Loading…
      </div>
    )
  }

  const handleLogout = () => {
    clearAuthToken()
    navigate('/login')
  }

  const primaryColor = activeTenant?.primary_color || activeTenant?.brand_color || '#D4A017'

  return (
    <div className="max-w-5xl mx-auto px-6 py-10">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-8">
        <div>
          <div className="flex flex-wrap items-center gap-2.5 mb-1">
            <h1 className="text-2xl font-semibold">
              {activeTenant?.display_name || activeTenant?.name || 'Workspace'} Ledger
            </h1>
            <span className="px-2.5 py-0.5 rounded border border-ledger-border bg-ledger-surface font-mono text-[11px] uppercase text-ledger-gold">
              {role}
            </span>
          </div>
          <p className="text-ledger-muted text-sm">
            {canViewUsage ? (
              <>
                Live verification events · {usage?.verifications_this_month ?? 0} this month
                {usage?.limit && ` / ${usage.limit}`}
              </>
            ) : (
              <>Signed in as {user?.email}</>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {isPlatformAdmin && allTenants && allTenants.length > 0 && (
            <select
              value={tenantSlug || ''}
              onChange={(e) => {
                setSelectedLog(null)
                setTenantSlug(e.target.value)
              }}
              aria-label="Select tenant"
              className="bg-ledger-surface border border-ledger-border rounded-lg px-3 py-2 text-sm font-mono text-zinc-200 focus:outline-none"
            >
              {allTenants.map((t) => (
                <option key={t.id} value={t.slug}>
                  {t.display_name || t.name} ({t.slug})
                </option>
              ))}
            </select>
          )}

          {tenantSlug && (
            <Link
              to={`/verify?tenant=${encodeURIComponent(tenantSlug)}`}
              className="px-3.5 py-2 border border-ledger-border text-sm rounded-lg hover:border-ledger-muted transition-colors font-mono text-xs"
            >
              Public Portal ↗
            </Link>
          )}

          {canIssue && (
            <button
              onClick={() => setShowCreate(true)}
              className="px-4 py-2 text-ledger-bg text-sm font-semibold rounded-lg hover:opacity-90 transition-all"
              style={{ backgroundColor: primaryColor }}
            >
              Issue Certificate
            </button>
          )}

          <button
            onClick={handleLogout}
            className="px-4 py-2 border border-ledger-border text-sm rounded-lg hover:border-ledger-muted transition-colors"
          >
            Logout
          </button>
        </div>
      </div>

      {/* Tab Navigation (Branding tab visible only to tenant_admin / platform_admin) */}
      {canManageBranding && (
        <div className="flex gap-2 mb-6 border-b border-ledger-border pb-3">
          <button
            type="button"
            onClick={() => setActiveTab('overview')}
            className={`px-4 py-2 rounded-lg text-xs font-mono uppercase tracking-wider transition-colors ${
              activeTab === 'overview'
                ? 'bg-ledger-surface text-ledger-gold border border-ledger-border'
                : 'text-ledger-muted hover:text-zinc-200'
            }`}
          >
            Activity &amp; Certificates
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('branding')}
            className={`px-4 py-2 rounded-lg text-xs font-mono uppercase tracking-wider transition-colors ${
              activeTab === 'branding'
                ? 'bg-ledger-surface text-ledger-gold border border-ledger-border'
                : 'text-ledger-muted hover:text-zinc-200'
            }`}
          >
            Tenant Branding
          </button>
        </div>
      )}

      {activeTab === 'branding' && canManageBranding && activeTenant ? (
        <BrandingSettingsPanel
          tenant={activeTenant}
          onSaved={() => {
            queryClient.invalidateQueries({ queryKey: ['tenant', activeTenant.slug] })
            queryClient.invalidateQueries({ queryKey: ['tenants'] })
          }}
        />
      ) : (
        <div className="grid lg:grid-cols-5 gap-6">
          {canViewVerifications ? (
            <div className="lg:col-span-3">
              <div className="bg-ledger-surface border border-ledger-border rounded-xl overflow-hidden">
                <div className="px-5 py-3 border-b border-ledger-border text-xs font-mono uppercase tracking-widest text-ledger-muted">
                  Verification Feed
                </div>
                <div className="divide-y divide-ledger-border max-h-[480px] overflow-y-auto">
                  {verifications?.length === 0 && (
                    <div className="p-8 text-center text-ledger-muted text-sm">
                      No verifications yet. Share a certificate ID to get started.
                    </div>
                  )}
                  {verifications?.map((log) => (
                    <button
                      key={log.id}
                      onClick={() => setSelectedLog(log)}
                      className={`w-full text-left px-5 py-4 hover:bg-ledger-bg/50 transition-colors ${
                        selectedLog?.id === log.id ? 'bg-ledger-bg/50' : ''
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span
                          className={`text-xs font-mono uppercase ${
                            log.result === 'valid'
                              ? 'text-ledger-verified'
                              : log.result === 'invalid'
                                ? 'text-ledger-flagged'
                                : 'text-ledger-suspicious'
                          }`}
                        >
                          {log.result}
                        </span>
                        <span className="text-xs text-ledger-muted">
                          {new Date(log.created_at).toLocaleString()}
                        </span>
                      </div>
                      <div className="font-mono text-sm">
                        {log.cert_number || 'Unknown ID'}
                      </div>
                      {log.holder_name && (
                        <div className="text-ledger-muted text-xs mt-0.5">
                          {log.holder_name}
                        </div>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="lg:col-span-3 bg-ledger-surface border border-ledger-border rounded-xl p-8 space-y-2">
              <div className="text-xs font-mono uppercase tracking-widest text-ledger-gold">
                Issuer Workspace
              </div>
              <h2 className="text-lg font-semibold">Credential Issuance Enabled</h2>
              <p className="text-sm text-ledger-muted">
                Your <span className="font-mono text-zinc-200">{role}</span> role can issue new
                certificates and view issued tenant credentials. Audit logs, usage metering, and
                branding controls are restricted to auditors and tenant administrators.
              </p>
            </div>
          )}

          <div className="lg:col-span-2 space-y-6">
            {canViewVerifications && (
              <AnimatePresence mode="wait">
                {selectedLog ? (
                  <motion.div
                    key={selectedLog.id}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                    className="bg-ledger-surface border border-ledger-border rounded-xl p-5"
                  >
                    <h3 className="text-xs font-mono uppercase tracking-widest text-ledger-muted mb-4">
                      Event Detail
                    </h3>
                    <dl className="space-y-3 text-sm">
                      <div>
                        <dt className="text-ledger-muted text-xs">Method</dt>
                        <dd className="font-mono">{selectedLog.method}</dd>
                      </div>
                      <div>
                        <dt className="text-ledger-muted text-xs">Record Hash</dt>
                        <dd className="font-mono text-xs break-all">{selectedLog.record_hash}</dd>
                      </div>
                      <div>
                        <dt className="text-ledger-muted text-xs">Verification ID</dt>
                        <dd className="font-mono text-xs">{selectedLog.id}</dd>
                      </div>
                      {selectedLog.doc_type && (
                        <div>
                          <dt className="text-ledger-muted text-xs">Uploaded Document</dt>
                          <dd className="font-mono text-xs uppercase">
                            {selectedLog.doc_type}
                            {selectedLog.ocr_confidence != null &&
                              ` · ${Math.round(selectedLog.ocr_confidence * 100)}% OCR confidence`}
                          </dd>
                        </div>
                      )}
                      {selectedLog.ml_risk_score != null && (
                        <div>
                          <dt className="text-ledger-muted text-xs">ML Forgery Risk Score</dt>
                          <dd
                            className={`font-mono text-xs ${
                              selectedLog.ml_risk_score >= 0.7
                                ? 'text-ledger-flagged'
                                : selectedLog.ml_risk_score >= 0.35
                                  ? 'text-ledger-suspicious'
                                  : 'text-ledger-verified'
                            }`}
                          >
                            {selectedLog.ml_risk_score.toFixed(2)} (
                            {selectedLog.ml_risk_score >= 0.7
                              ? 'FORGED'
                              : selectedLog.ml_risk_score >= 0.35
                                ? 'SUSPICIOUS'
                                : 'GENUINE'}
                            )
                          </dd>
                        </div>
                      )}
                      {selectedLog.rule_checks && selectedLog.rule_checks.length > 0 && (
                        <div>
                          <dt className="text-ledger-muted text-xs mb-1">Rule Checks</dt>
                          <dd className="text-xs font-mono text-zinc-300">
                            {selectedLog.rule_checks.filter((r) => r.status === 'passed').length}/
                            {selectedLog.rule_checks.length} passed
                          </dd>
                        </div>
                      )}
                    </dl>
                  </motion.div>
                ) : (
                  <motion.div
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    className="bg-ledger-surface border border-ledger-border rounded-xl p-8 text-center text-ledger-muted text-sm"
                  >
                    Select an event to view details
                  </motion.div>
                )}
              </AnimatePresence>
            )}

            <div className="bg-ledger-surface border border-ledger-border rounded-xl overflow-hidden">
              <div className="px-5 py-3 border-b border-ledger-border text-xs font-mono uppercase tracking-widest text-ledger-muted">
                Issued Certificates ({certificates?.length ?? 0})
              </div>
              <div className="divide-y divide-ledger-border max-h-64 overflow-y-auto">
                {certificates?.map((cert) => (
                  <div key={cert.id} className="px-5 py-3">
                    <div className="font-mono text-sm">{cert.cert_number}</div>
                    <div className="text-xs text-ledger-muted">{cert.holder_name}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      <AnimatePresence>
        {showCreate && canIssue && (
          <CreateCertificateModal
            tenantSlug={isPlatformAdmin && tenantSlug ? tenantSlug : undefined}
            onClose={() => setShowCreate(false)}
            onCreated={() => {
              queryClient.invalidateQueries({ queryKey: ['certificates'] })
              setShowCreate(false)
            }}
          />
        )}
      </AnimatePresence>
    </div>
  )
}

function BrandingSettingsPanel({
  tenant,
  onSaved,
}: {
  tenant: Tenant
  onSaved: () => void
}) {
  const [displayName, setDisplayName] = useState(tenant.display_name || tenant.name)
  const [logoUrl, setLogoUrl] = useState(tenant.logo_url || '')
  const [primaryColor, setPrimaryColor] = useState(
    tenant.primary_color || tenant.brand_color || '#D4A017'
  )
  const [accentColor, setAccentColor] = useState(
    tenant.accent_color || tenant.primary_color || tenant.brand_color || '#D4A017'
  )
  const [supportEmail, setSupportEmail] = useState(tenant.support_email || '')
  const [footerText, setFooterText] = useState(tenant.footer_text || '')
  const [savedNotice, setSavedNotice] = useState<string | null>(null)

  useEffect(() => {
    setDisplayName(tenant.display_name || tenant.name)
    setLogoUrl(tenant.logo_url || '')
    setPrimaryColor(tenant.primary_color || tenant.brand_color || '#D4A017')
    setAccentColor(tenant.accent_color || tenant.primary_color || tenant.brand_color || '#D4A017')
    setSupportEmail(tenant.support_email || '')
    setFooterText(tenant.footer_text || '')
    setSavedNotice(null)
  }, [tenant])

  const saveMutation = useMutation({
    mutationFn: (payload: TenantBrandingUpdate) => api.updateTenantBranding(tenant.slug, payload),
    onSuccess: () => {
      setSavedNotice('Branding settings saved and applied to public verification portals.')
      onSaved()
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setSavedNotice(null)
    saveMutation.mutate({
      display_name: displayName.trim() || null,
      logo_url: logoUrl.trim() || null,
      primary_color: primaryColor,
      accent_color: accentColor,
      support_email: supportEmail.trim() || null,
      footer_text: footerText.trim() || null,
    })
  }

  return (
    <div className="grid lg:grid-cols-5 gap-6">
      <form
        onSubmit={handleSubmit}
        className="lg:col-span-3 bg-ledger-surface border border-ledger-border rounded-xl p-6 space-y-5"
      >
        <div>
          <h2 className="text-lg font-semibold">Tenant Branding Settings</h2>
          <p className="text-xs text-ledger-muted mt-1">
            Customize how <span className="font-mono text-zinc-300">{tenant.slug}</span> appears on
            public certificate lookup and QR landing views.
          </p>
        </div>

        <div className="grid sm:grid-cols-2 gap-4">
          <div className="sm:col-span-2">
            <label className="block text-xs font-mono uppercase tracking-wider text-ledger-muted mb-1.5">
              Display Name
            </label>
            <input
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder={tenant.name}
              className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-3.5 py-2.5 text-sm focus:outline-none focus:border-ledger-gold/50"
            />
          </div>

          <div className="sm:col-span-2">
            <label className="block text-xs font-mono uppercase tracking-wider text-ledger-muted mb-1.5">
              Logo URL (https://, /, or data:image/)
            </label>
            <input
              type="text"
              value={logoUrl}
              onChange={(e) => setLogoUrl(e.target.value)}
              placeholder="https://example.edu/logo.png"
              className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-3.5 py-2.5 text-sm font-mono focus:outline-none focus:border-ledger-gold/50"
            />
          </div>

          <div>
            <label className="block text-xs font-mono uppercase tracking-wider text-ledger-muted mb-1.5">
              Primary Color
            </label>
            <div className="flex items-center gap-2">
              <input
                type="color"
                value={/^#[0-9A-Fa-f]{6}$/.test(primaryColor) ? primaryColor : '#D4A017'}
                onChange={(e) => setPrimaryColor(e.target.value.toUpperCase())}
                className="h-10 w-12 rounded border border-ledger-border bg-ledger-bg cursor-pointer"
              />
              <input
                type="text"
                value={primaryColor}
                onChange={(e) => setPrimaryColor(e.target.value)}
                pattern="^#[0-9A-Fa-f]{6}$"
                className="flex-1 bg-ledger-bg border border-ledger-border rounded-lg px-3 py-2 text-sm font-mono uppercase"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-mono uppercase tracking-wider text-ledger-muted mb-1.5">
              Accent Color
            </label>
            <div className="flex items-center gap-2">
              <input
                type="color"
                value={/^#[0-9A-Fa-f]{6}$/.test(accentColor) ? accentColor : '#D4A017'}
                onChange={(e) => setAccentColor(e.target.value.toUpperCase())}
                className="h-10 w-12 rounded border border-ledger-border bg-ledger-bg cursor-pointer"
              />
              <input
                type="text"
                value={accentColor}
                onChange={(e) => setAccentColor(e.target.value)}
                pattern="^#[0-9A-Fa-f]{6}$"
                className="flex-1 bg-ledger-bg border border-ledger-border rounded-lg px-3 py-2 text-sm font-mono uppercase"
              />
            </div>
          </div>

          <div className="sm:col-span-2">
            <label className="block text-xs font-mono uppercase tracking-wider text-ledger-muted mb-1.5">
              Support Email
            </label>
            <input
              type="email"
              value={supportEmail}
              onChange={(e) => setSupportEmail(e.target.value)}
              placeholder={`verify@${tenant.slug}.edu`}
              className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-3.5 py-2.5 text-sm focus:outline-none focus:border-ledger-gold/50"
            />
          </div>

          <div className="sm:col-span-2">
            <label className="block text-xs font-mono uppercase tracking-wider text-ledger-muted mb-1.5">
              Public Footer Text
            </label>
            <input
              type="text"
              value={footerText}
              onChange={(e) => setFooterText(e.target.value)}
              placeholder={`Official credential verification portal for ${tenant.name}`}
              className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-3.5 py-2.5 text-sm focus:outline-none focus:border-ledger-gold/50"
            />
          </div>
        </div>

        {saveMutation.isError && (
          <div className="text-xs font-mono text-ledger-flagged">
            {saveMutation.error instanceof Error
              ? saveMutation.error.message
              : 'Failed to save branding'}
          </div>
        )}
        {savedNotice && (
          <div className="text-xs font-mono text-ledger-verified">{savedNotice}</div>
        )}

        <div className="flex items-center justify-between pt-2">
          <Link
            to={`/verify?tenant=${encodeURIComponent(tenant.slug)}`}
            className="text-xs font-mono text-ledger-muted hover:text-ledger-gold transition-colors"
          >
            Preview QR Landing View ↗
          </Link>
          <button
            type="submit"
            disabled={saveMutation.isPending}
            className="px-5 py-2.5 bg-ledger-gold text-ledger-bg text-sm font-semibold rounded-lg hover:bg-ledger-gold-dim disabled:opacity-50"
          >
            {saveMutation.isPending ? 'Saving…' : 'Save Branding'}
          </button>
        </div>
      </form>

      {/* Live Preview */}
      <div className="lg:col-span-2 bg-ledger-surface border border-ledger-border rounded-xl p-6 space-y-4">
        <div className="text-xs font-mono uppercase tracking-widest text-ledger-muted">
          Live Portal Preview
        </div>
        <div
          className="rounded-xl border bg-ledger-bg p-5 space-y-4"
          style={{ borderColor: `${primaryColor}60` }}
        >
          <div className="flex items-center gap-3">
            {logoUrl ? (
              <img
                src={logoUrl}
                alt="Preview logo"
                className="h-9 w-9 object-contain rounded bg-white p-0.5"
              />
            ) : (
              <div
                className="w-8 h-8 rounded-full border-2 flex items-center justify-center"
                style={{ borderColor: primaryColor }}
              >
                <div className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: accentColor }} />
              </div>
            )}
            <div className="min-w-0">
              <div className="font-semibold text-sm truncate">{displayName || tenant.name}</div>
              <div className="text-[11px] font-mono uppercase" style={{ color: accentColor }}>
                Secured Verification Hub
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled
            className="w-full py-2.5 rounded-lg text-xs font-mono font-semibold text-ledger-bg"
            style={{ backgroundColor: primaryColor }}
          >
            VERIFY CERTIFICATE ID
          </button>

          <div className="border-t border-ledger-border pt-3 text-[11px] font-mono text-ledger-muted space-y-1">
            <div className="truncate">{footerText || 'Immutable verification ledger'}</div>
            {supportEmail && (
              <div className="truncate" style={{ color: accentColor }}>
                {supportEmail}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function CreateCertificateModal({
  tenantSlug,
  onClose,
  onCreated,
}: {
  tenantSlug?: string
  onClose: () => void
  onCreated: () => void
}) {
  const [holderName, setHolderName] = useState('')
  const [certType, setCertType] = useState('')
  const [issueDate, setIssueDate] = useState(new Date().toISOString().split('T')[0])

  const createMutation = useMutation({
    mutationFn: () =>
      api.createCertificate(
        {
          holder_name: holderName,
          cert_type: certType,
          issue_date: new Date(issueDate).toISOString(),
        },
        tenantSlug
      ),
    onSuccess: onCreated,
  })

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-6"
      onClick={onClose}
    >
      <motion.div
        initial={{ scale: 0.95 }}
        animate={{ scale: 1 }}
        exit={{ scale: 0.95 }}
        onClick={(e) => e.stopPropagation()}
        className="bg-ledger-surface border border-ledger-border rounded-xl p-8 w-full max-w-md"
      >
        <h2 className="text-lg font-semibold mb-6">Issue Certificate</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            createMutation.mutate()
          }}
          className="space-y-4"
        >
          <div>
            <label className="block text-xs uppercase tracking-wider text-ledger-muted mb-2">
              Holder Name
            </label>
            <input
              value={holderName}
              onChange={(e) => setHolderName(e.target.value)}
              className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-4 py-2.5 focus:outline-none focus:border-ledger-gold/50"
              required
            />
          </div>
          <div>
            <label className="block text-xs uppercase tracking-wider text-ledger-muted mb-2">
              Certificate Type
            </label>
            <input
              value={certType}
              onChange={(e) => setCertType(e.target.value)}
              className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-4 py-2.5 focus:outline-none focus:border-ledger-gold/50"
              required
            />
          </div>
          <div>
            <label className="block text-xs uppercase tracking-wider text-ledger-muted mb-2">
              Issue Date
            </label>
            <input
              type="date"
              value={issueDate}
              onChange={(e) => setIssueDate(e.target.value)}
              className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-4 py-2.5 focus:outline-none focus:border-ledger-gold/50"
              required
            />
          </div>
          <div className="flex gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 py-2.5 border border-ledger-border rounded-lg text-sm hover:border-ledger-muted transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="flex-1 py-2.5 bg-ledger-gold text-ledger-bg font-semibold rounded-lg text-sm hover:bg-ledger-gold-dim disabled:opacity-50"
            >
              {createMutation.isPending ? 'Creating…' : 'Create'}
            </button>
          </div>
        </form>
      </motion.div>
    </motion.div>
  )
}
