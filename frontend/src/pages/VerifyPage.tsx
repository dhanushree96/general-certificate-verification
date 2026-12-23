import React, { useState, useEffect, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api, type VerificationResult, type Tenant } from '../lib/api'
import VerificationSteps from '../components/VerificationSteps'
import CertificateCard from '../components/CertificateCard'
import ProvenanceTimeline from '../components/ProvenanceTimeline'
import OcrResultPanel from '../components/OcrResultPanel'

const STEP_LABELS: Record<string, string> = {
  upload: 'Document Upload & Storage',
  lookup: 'Issuer Record Lookup',
  hash: 'Cryptographic Integrity Hash',
  issuer: 'Issuing Authority Check',
  ocr: 'EasyOCR Field Extraction',
  forgery: 'ML Forgery Scan (ResNet18 ONNX)',
  integrity: 'Rule-Based Validation',
  complete: 'Verification Logged',
}

type VerifyMode = 'lookup' | 'upload'

export default function VerifyPage() {
  const [searchParams] = useSearchParams()
  const urlCert = searchParams.get('cert') || ''
  const urlTenant = searchParams.get('tenant') || ''

  const [mode, setMode] = useState<VerifyMode>('lookup')
  const [certNumber, setCertNumber] = useState(urlCert)
  const [docType, setDocType] = useState<string>('certificate')
  const [dragActive, setDragActive] = useState(false)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)

  const [animatedSteps, setAnimatedSteps] = useState<VerificationResult['steps']>([])
  const [result, setResult] = useState<VerificationResult | null>(null)
  const [isAnimating, setIsAnimating] = useState(false)
  const autoVerifiedRef = useRef(false)

  const [activeTenant, setActiveTenant] = useState<Tenant | null>(null)

  const { data: initialTenantData } = useQuery({
    queryKey: ['tenant', urlTenant],
    queryFn: () => api.getTenant(urlTenant),
    enabled: !!urlTenant,
  })

  useEffect(() => {
    if (initialTenantData) {
      setActiveTenant(initialTenantData)
    }
  }, [initialTenantData])

  const verifyMutation = useMutation({
    mutationFn: async (vars: {
      file?: File
      certNum?: string
      type?: string
      lookupMethod?: 'id_lookup' | 'qr'
    }) => {
      if (vars.file) {
        return api.verifyUpload(vars.file, vars.certNum, vars.type)
      } else if (vars.certNum) {
        return api.verify(vars.certNum.trim(), vars.lookupMethod)
      }
      throw new Error('No input provided')
    },
    onMutate: () => {
      setResult(null)
      setAnimatedSteps([])
      setIsAnimating(true)
    },
    onSuccess: async (data) => {
      for (let i = 0; i < data.steps.length; i++) {
        await new Promise((r) => setTimeout(r, 350))
        setAnimatedSteps((prev) => [...prev, data.steps[i]])
      }
      await new Promise((r) => setTimeout(r, 200))

      setResult(data)
      setIsAnimating(false)

      if (data.tenant) {
        setActiveTenant(data.tenant)
      }
    },
    onError: () => {
      setIsAnimating(false)
    },
  })

  // Auto-verify when arriving via QR link (?cert=...)
  useEffect(() => {
    if (urlCert && !autoVerifiedRef.current) {
      autoVerifiedRef.current = true
      verifyMutation.mutate({ certNum: urlCert, lookupMethod: 'qr' })
    }
  }, [urlCert])

  const handleVerify = (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    if (isAnimating) return

    if (mode === 'upload' && selectedFile) {
      verifyMutation.mutate({
        file: selectedFile,
        certNum: certNumber.trim() || undefined,
        type: docType,
      })
    } else if (selectedFile && mode === 'lookup') {
      verifyMutation.mutate({
        file: selectedFile,
        certNum: certNumber.trim() || undefined,
        type: docType,
      })
    } else if (certNumber.trim()) {
      verifyMutation.mutate({ certNum: certNumber.trim(), lookupMethod: 'id_lookup' })
    }
  }

  const detectDocType = (file: File) => {
    const lower = file.name.toLowerCase()
    if (lower.includes('pan')) {
      setDocType('pan')
    } else if (lower.includes('aadhaar') || lower.includes('aadhar')) {
      setDocType('aadhaar')
    } else {
      setDocType('certificate')
    }
  }

  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true)
    } else if (e.type === 'dragleave') {
      setDragActive(false)
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    setDragActive(false)

    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      const file = e.dataTransfer.files[0]
      setSelectedFile(file)
      setMode('upload')
      detectDocType(file)
    }
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0]
      setSelectedFile(file)
      setMode('upload')
      detectDocType(file)
    }
  }

  const clearFile = () => {
    setSelectedFile(null)
  }

  const brandColor = activeTenant?.primary_color || activeTenant?.brand_color || '#D4A017'
  const accentColor = activeTenant?.accent_color || brandColor
  const brandDisplayName = activeTenant?.display_name || activeTenant?.name
  const canSubmit =
    mode === 'upload' ? Boolean(selectedFile) : Boolean(certNumber.trim() || selectedFile)

  return (
    <div className="max-w-4xl mx-auto px-6 py-12">
      {/* Brand Header */}
      {activeTenant && (
        <motion.div
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          className="flex flex-wrap items-center justify-center gap-3 mb-6"
        >
          {activeTenant.logo_url ? (
            <img
              src={activeTenant.logo_url}
              alt={brandDisplayName || activeTenant.name}
              className="h-10 w-auto max-w-[140px] object-contain rounded bg-white/95 p-1"
            />
          ) : (
            <div className="w-4 h-4 rounded-full" style={{ backgroundColor: brandColor }} />
          )}
          <span className="font-mono text-sm tracking-wider uppercase text-ledger-muted">
            Secured Verification Hub :{' '}
            <span style={{ color: accentColor }}>{brandDisplayName}</span>
          </span>
        </motion.div>
      )}

      <div className="text-center mb-10">
        <h1 className="text-4xl font-semibold tracking-tight mb-3">
          {brandDisplayName ? `${brandDisplayName} Ledger` : 'CertVerify Ledger'}
        </h1>
        <p className="text-ledger-muted max-w-lg mx-auto">
          Verify credentials instantly via Certificate ID lookup, QR code scan, or document upload
          with EasyOCR extraction and rule-based integrity checks.
        </p>
      </div>

      {/* Mode Switcher */}
      <div className="flex justify-center mb-6">
        <div className="inline-flex bg-ledger-surface border border-ledger-border rounded-lg p-1 gap-1">
          <button
            type="button"
            onClick={() => setMode('lookup')}
            className={`px-4 py-2 rounded-md text-xs font-mono uppercase tracking-wider transition-colors ${
              mode === 'lookup'
                ? 'bg-ledger-bg text-ledger-gold border border-ledger-border'
                : 'text-ledger-muted hover:text-zinc-200'
            }`}
          >
            ID / QR Lookup
          </button>
          <button
            type="button"
            onClick={() => setMode('upload')}
            className={`px-4 py-2 rounded-md text-xs font-mono uppercase tracking-wider transition-colors ${
              mode === 'upload'
                ? 'bg-ledger-bg text-ledger-gold border border-ledger-border'
                : 'text-ledger-muted hover:text-zinc-200'
            }`}
          >
            Document Upload + OCR
          </button>
        </div>
      </div>

      {/* Verification Form */}
      <form onSubmit={handleVerify} className="space-y-6 mb-12">
        <div className="relative group">
          <div
            className="absolute -inset-0.5 rounded-xl blur opacity-25 group-focus-within:opacity-100 transition-opacity"
            style={{
              background: `linear-gradient(135deg, ${brandColor}, ${accentColor}, transparent)`,
            }}
          />

          <div className="relative bg-ledger-surface border border-ledger-border rounded-xl p-6 space-y-5">
            {/* Certificate ID Text Input */}
            <div>
              <label className="block text-xs font-mono uppercase tracking-widest text-ledger-muted mb-2">
                {mode === 'upload'
                  ? 'Certificate ID Cross-Check (Optional — OCR extracts ID automatically)'
                  : 'Certificate ID Lookup'}
              </label>
              <input
                type="text"
                value={certNumber}
                onChange={(e) => setCertNumber(e.target.value.toUpperCase())}
                placeholder="STAN-BF9F786B"
                className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-4 py-3 font-mono text-lg placeholder:text-ledger-muted/30 focus:outline-none focus:border-ledger-gold/50 tracking-widest"
                disabled={isAnimating}
              />
            </div>

            {/* Drag & Drop File Zone (shown prominently in upload mode, or quick drop in lookup) */}
            {mode === 'upload' && (
              <>
                <div>
                  <label className="block text-xs font-mono uppercase tracking-widest text-ledger-muted mb-2">
                    Document Upload / Scan (PNG, JPG, JPEG, PDF)
                  </label>

                  <div
                    onDragEnter={handleDrag}
                    onDragOver={handleDrag}
                    onDragLeave={handleDrag}
                    onDrop={handleDrop}
                    className={`relative border-2 border-dashed rounded-lg p-8 text-center transition-all ${
                      dragActive
                        ? 'border-ledger-gold bg-ledger-gold/5'
                        : selectedFile
                          ? 'border-ledger-border bg-ledger-surface'
                          : 'border-ledger-border/60 hover:border-ledger-border hover:bg-zinc-900/30'
                    }`}
                    style={dragActive ? { borderColor: brandColor } : {}}
                  >
                    {isAnimating && (
                      <motion.div
                        className="absolute inset-x-0 h-1 bg-gradient-to-r from-transparent via-ledger-gold to-transparent opacity-50 top-0"
                        animate={{ x: ['-100%', '100%'] }}
                        transition={{ repeat: Infinity, duration: 1.5, ease: 'linear' }}
                        style={{
                          background: `linear-gradient(90deg, transparent, ${brandColor}, transparent)`,
                        }}
                      />
                    )}

                    <input
                      type="file"
                      id="file-upload"
                      onChange={handleFileChange}
                      accept=".png,.jpg,.jpeg,.pdf"
                      className="hidden"
                      disabled={isAnimating}
                    />

                    {!selectedFile ? (
                      <label htmlFor="file-upload" className="cursor-pointer block space-y-2">
                        <div className="text-3xl text-ledger-muted/60">⤓</div>
                        <div className="text-sm font-medium">
                          Drag &amp; Drop certificate or ID scan, or{' '}
                          <span className="text-ledger-gold hover:underline" style={{ color: brandColor }}>
                            Browse file
                          </span>
                        </div>
                        <div className="text-xs text-ledger-muted">
                          PNG, JPG, JPEG, or PDF up to 10MB · Processed via EasyOCR
                        </div>
                      </label>
                    ) : (
                      <div className="flex items-center justify-between bg-ledger-bg border border-ledger-border p-3 rounded-lg max-w-md mx-auto">
                        <div className="flex items-center gap-3 text-left min-w-0">
                          <span className="text-2xl">📄</span>
                          <div className="truncate">
                            <div className="text-sm font-mono truncate">{selectedFile.name}</div>
                            <div className="text-xs text-ledger-muted">
                              {(selectedFile.size / 1024).toFixed(1)} KB
                            </div>
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={clearFile}
                          className="text-ledger-flagged text-sm px-2 hover:bg-ledger-flagged/10 rounded transition-colors"
                          disabled={isAnimating}
                        >
                          Remove
                        </button>
                      </div>
                    )}
                  </div>
                </div>

                {/* Document Type Selector */}
                <div className="grid sm:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-mono uppercase tracking-widest text-ledger-muted mb-1">
                      Document Type
                    </label>
                    <select
                      value={docType}
                      onChange={(e) => setDocType(e.target.value)}
                      className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-3 py-2.5 text-sm text-zinc-300 focus:outline-none"
                      disabled={isAnimating}
                    >
                      <option value="certificate">Academic / Training Certificate</option>
                      <option value="aadhaar">Government Aadhaar Card</option>
                      <option value="pan">Government PAN Card</option>
                      <option value="other">Other Identity Document</option>
                    </select>
                  </div>
                </div>
              </>
            )}

            {/* Submit Button */}
            <div className="pt-1">
              <button
                type="submit"
                disabled={!canSubmit || isAnimating}
                className="w-full py-4 text-ledger-bg font-semibold rounded-lg hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed transition-all font-mono tracking-widest text-center"
                style={{ backgroundColor: brandColor }}
              >
                {isAnimating
                  ? 'RUNNING LEDGER & OCR CHECKS...'
                  : mode === 'upload'
                    ? 'UPLOAD & VERIFY DOCUMENT'
                    : 'VERIFY CERTIFICATE ID'}
              </button>
            </div>
          </div>
        </div>
      </form>

      {/* Checklist Animation Checkpoint */}
      <AnimatePresence mode="wait">
        {(animatedSteps.length > 0 || verifyMutation.isError) && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            className="mb-10"
          >
            {verifyMutation.isError ? (
              <div className="bg-ledger-flagged/10 border border-ledger-flagged/30 rounded-xl p-6 text-ledger-flagged font-mono text-sm">
                Verification failed:{' '}
                {verifyMutation.error instanceof Error
                  ? verifyMutation.error.message
                  : 'Connection to verify gateway failed.'}
              </div>
            ) : (
              <VerificationSteps steps={animatedSteps} labels={STEP_LABELS} />
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Verification Output Ledger */}
      <AnimatePresence>
        {result && (
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4 }}
            className="space-y-8"
          >
            {/* Phase 2 & 3 OCR + Rule-Based + ML Analysis Panel */}
            {(result.ocr_extracted ||
              (result.rule_checks && result.rule_checks.length > 0) ||
              result.ml_risk_score != null) && (
              <OcrResultPanel
                resultStatus={result.result}
                ocr={result.ocr_extracted}
                ruleChecks={result.rule_checks || []}
                anomalyFlags={result.anomaly_flags || []}
                document={result.document}
                mlRiskScore={result.ml_risk_score}
                mlLabel={result.ml_label}
                mlModelVersion={result.ml_model_version}
                mlLatencyMs={result.ml_latency_ms}
              />
            )}

            {/* Matched Certificate Card + Provenance */}
            {result.certificate ? (
              <>
                <CertificateCard
                  certificate={result.certificate}
                  tenant={result.tenant}
                  isValid={result.result === 'valid'}
                />
                <ProvenanceTimeline
                  certificate={result.certificate}
                  verificationId={result.verification_id}
                />
              </>
            ) : (
              !result.ocr_extracted && (
                <div className="bg-ledger-surface border border-ledger-border rounded-xl p-8 text-center space-y-2">
                  <div className="text-ledger-flagged text-lg font-semibold">
                    ✗ Certificate Record Not Found
                  </div>
                  <p className="text-sm text-ledger-muted">
                    No issued certificate matched that identifier. This failed lookup has been
                    logged on the verification ledger.
                  </p>
                </div>
              )
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Tenant Branded Footer Info */}
      {activeTenant && (activeTenant.footer_text || activeTenant.support_email) && (
        <div
          className="mt-10 rounded-xl border bg-ledger-surface/60 px-6 py-4 flex flex-wrap items-center justify-between gap-3 text-xs font-mono text-ledger-muted"
          style={{ borderColor: `${accentColor}40` }}
        >
          <span>{activeTenant.footer_text || `Verified by ${brandDisplayName}`}</span>
          {activeTenant.support_email && (
            <a
              href={`mailto:${activeTenant.support_email}`}
              className="hover:underline"
              style={{ color: accentColor }}
            >
              {activeTenant.support_email}
            </a>
          )}
        </div>
      )}
    </div>
  )
}
