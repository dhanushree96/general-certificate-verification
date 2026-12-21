import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import { api, clearAuthToken, type VerificationLogEntry } from '../lib/api'

export default function DashboardPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [selectedLog, setSelectedLog] = useState<VerificationLogEntry | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [tenantSlug, setTenantSlug] = useState<string | null>(null)

  const { data: user, isLoading: userLoading, isError } = useQuery({
    queryKey: ['me'],
    queryFn: api.me,
  })

  const { data: certificates } = useQuery({
    queryKey: ['certificates'],
    queryFn: api.listCertificates,
    enabled: !!user,
  })

  const { data: verifications } = useQuery({
    queryKey: ['verifications', tenantSlug],
    queryFn: () => api.tenantVerifications(tenantSlug!),
    enabled: !!tenantSlug,
    refetchInterval: 15_000,
  })

  const { data: usage } = useQuery({
    queryKey: ['usage', tenantSlug],
    queryFn: () => api.tenantUsage(tenantSlug!),
    enabled: !!tenantSlug,
  })

  useEffect(() => {
    if (user && !tenantSlug) {
      const slug = user.email.includes('stanford') ? 'stanford' : 'techskills'
      setTenantSlug(slug)
    }
  }, [user, tenantSlug])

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

  return (
    <div className="max-w-5xl mx-auto px-6 py-10">
      <div className="flex items-center justify-between mb-10">
        <div>
          <h1 className="text-2xl font-semibold">Activity Ledger</h1>
          <p className="text-ledger-muted text-sm mt-1">
            Live verification events · {usage?.verifications_this_month ?? 0} this month
            {usage?.limit && ` / ${usage.limit}`}
          </p>
        </div>
        <div className="flex gap-3">
          <button
            onClick={() => setShowCreate(true)}
            className="px-4 py-2 bg-ledger-gold text-ledger-bg text-sm font-semibold rounded-lg hover:bg-ledger-gold-dim transition-all"
          >
            Issue Certificate
          </button>
          <button
            onClick={handleLogout}
            className="px-4 py-2 border border-ledger-border text-sm rounded-lg hover:border-ledger-muted transition-colors"
          >
            Logout
          </button>
        </div>
      </div>

      <div className="grid lg:grid-cols-5 gap-6">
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

        <div className="lg:col-span-2 space-y-6">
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

      <AnimatePresence>
        {showCreate && (
          <CreateCertificateModal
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

function CreateCertificateModal({
  onClose,
  onCreated,
}: {
  onClose: () => void
  onCreated: () => void
}) {
  const [holderName, setHolderName] = useState('')
  const [certType, setCertType] = useState('')
  const [issueDate, setIssueDate] = useState(new Date().toISOString().split('T')[0])

  const createMutation = useMutation({
    mutationFn: () =>
      api.createCertificate({
        holder_name: holderName,
        cert_type: certType,
        issue_date: new Date(issueDate).toISOString(),
      }),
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
