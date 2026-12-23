import { motion } from 'framer-motion'
import { useState } from 'react'
import type { Certificate, Tenant } from '../lib/api'

interface Props {
  certificate: Certificate
  tenant: Tenant | null
  isValid: boolean
}

export default function CertificateCard({ certificate, tenant, isValid }: Props) {
  const [copied, setCopied] = useState<string | null>(null)
  const primary = tenant?.primary_color || tenant?.brand_color || '#D4A017'
  const accent = tenant?.accent_color || primary
  const tenantDisplayName = tenant?.display_name || tenant?.name

  const copy = (text: string, key: string) => {
    navigator.clipboard.writeText(text)
    setCopied(key)
    setTimeout(() => setCopied(null), 1500)
  }

  return (
    <div className="relative">
      <div
        className="absolute -inset-px rounded-2xl opacity-30 blur-sm"
        style={{ background: `linear-gradient(135deg, ${primary}, ${accent}, transparent)` }}
      />
      <div className="relative bg-ledger-surface border border-ledger-border rounded-2xl overflow-hidden">
        <div className="p-8 pb-6">
          <div className="flex items-start justify-between mb-6">
            <div>
              {tenant && (
                <div className="flex items-center gap-2 text-ledger-muted text-sm mb-1.5">
                  {tenant.logo_url && (
                    <img
                      src={tenant.logo_url}
                      alt={tenantDisplayName || tenant.name}
                      className="h-5 w-5 object-contain rounded bg-white p-0.5"
                    />
                  )}
                  <span>{tenantDisplayName}</span>
                </div>
              )}
              <h2 className="text-2xl font-semibold">{certificate.holder_name}</h2>
              <p className="text-ledger-muted mt-1">{certificate.cert_type}</p>
            </div>

            <motion.div
              animate={isValid ? { scale: [1, 1.05, 1] } : { rotate: [0, -5, 5, -5, 5, 0] }}
              transition={{ duration: 0.6 }}
              className="relative w-20 h-20 shrink-0"
            >
              {/* Wax Seal SVG */}
              <svg viewBox="0 0 100 100" className="w-full h-full drop-shadow-lg">
                {/* Outer Ribbon/Stamp Border */}
                <path
                  d="M 50 10 C 65 5, 75 15, 70 30 C 85 25, 95 35, 90 50 C 95 65, 85 75, 70 70 C 75 85, 65 95, 50 90 C 35 95, 25 85, 30 70 C 15 75, 5 65, 10 50 C 5 35, 15 25, 30 30 C 25 15, 35 5, 50 10 Z"
                  fill={isValid ? `${accent}20` : '#27272a'}
                  stroke={isValid ? accent : '#ef4444'}
                  strokeWidth="3"
                  className="transition-colors duration-500"
                />
                {/* Inner Ring */}
                <circle
                  cx="50"
                  cy="50"
                  r="30"
                  fill={isValid ? `${accent}40` : '#3f3f46'}
                  stroke={isValid ? accent : '#71717a'}
                  strokeWidth="1.5"
                  className="transition-colors duration-500"
                />
                
                {isValid ? (
                  /* Verified Ribbon Details */
                  <g stroke={accent} strokeWidth="2.5" fill="none">
                    {/* Checkmark */}
                    <path d="M 40 50 L 47 57 L 62 42" strokeLinecap="round" strokeLinejoin="round" />
                    {/* Star patterns */}
                    <circle cx="50" cy="27" r="1.5" fill={accent} />
                    <circle cx="50" cy="73" r="1.5" fill={accent} />
                  </g>
                ) : (
                  /* Tampered/Invalid Crack Lines Overlay */
                  <g stroke="#ef4444" strokeWidth="2.5" fill="none" strokeLinecap="round">
                    {/* Cross X sign */}
                    <path d="M 42 42 L 58 58" />
                    <path d="M 58 42 L 42 58" />
                    {/* Crack paths splitting the seal */}
                    <path d="M 50 10 Q 48 30 52 45 T 45 90" stroke="#71717a" strokeWidth="2.5" strokeDasharray="3 3" />
                    <path d="M 10 50 L 32 48 L 45 52" stroke="#71717a" strokeWidth="1.5" />
                  </g>
                )}
              </svg>
              
              {/* Optional outer pulse for valid badge */}
              {isValid && (
                <motion.div
                  className="absolute inset-0 rounded-full animate-pulse-gold pointer-events-none"
                  style={{ borderColor: accent }}
                />
              )}
            </motion.div>
          </div>

          <div className="grid grid-cols-2 gap-4 text-sm">
            <div>
              <div className="text-ledger-muted text-xs uppercase tracking-wider mb-1">
                Certificate ID
              </div>
              <button
                onClick={() => copy(certificate.cert_number, 'cert')}
                className="font-mono hover:text-ledger-gold transition-colors flex items-center gap-2"
              >
                {certificate.cert_number}
                <span className="text-xs text-ledger-muted">
                  {copied === 'cert' ? 'copied' : '⎘'}
                </span>
              </button>
            </div>
            <div>
              <div className="text-ledger-muted text-xs uppercase tracking-wider mb-1">
                Issue Date
              </div>
              <div>{new Date(certificate.issue_date).toLocaleDateString()}</div>
            </div>
            <div className="col-span-2">
              <div className="text-ledger-muted text-xs uppercase tracking-wider mb-1">
                Integrity Hash
              </div>
              <button
                onClick={() => copy(certificate.file_hash, 'hash')}
                className="font-mono text-xs text-ledger-muted hover:text-ledger-gold transition-colors break-all text-left"
              >
                {certificate.file_hash}
                <span className="ml-2">{copied === 'hash' ? 'copied' : '⎘'}</span>
              </button>
            </div>
          </div>
        </div>

        {(certificate.qr_url && isValid) || tenant?.support_email ? (
          <div className="border-t border-ledger-border px-8 py-4 flex flex-wrap items-center justify-between gap-4">
            {certificate.qr_url && isValid ? (
              <div className="flex items-center gap-4">
                <img
                  src={certificate.qr_url}
                  alt="QR Code"
                  className="w-16 h-16 rounded-lg bg-white p-1"
                />
                <div className="text-xs text-ledger-muted">
                  Scan to verify this certificate on any device
                </div>
              </div>
            ) : (
              <div />
            )}
            {tenant?.support_email && (
              <div className="text-xs text-ledger-muted font-mono">
                Questions?{' '}
                <a
                  href={`mailto:${tenant.support_email}`}
                  className="hover:underline"
                  style={{ color: primary }}
                >
                  {tenant.support_email}
                </a>
              </div>
            )}
          </div>
        ) : null}

        <div
          className={`px-8 py-3 text-center text-sm font-medium ${
            isValid
              ? 'bg-ledger-verified/10 text-ledger-verified'
              : 'bg-ledger-flagged/10 text-ledger-flagged'
          }`}
        >
          {isValid ? '✓ Verified Authentic' : '✗ Verification Failed'}
        </div>
      </div>
    </div>
  )
}
