import React, { useState, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api, type VerificationResult, type Tenant } from '../lib/api'
import VerificationSteps from '../components/VerificationSteps'
import CertificateCard from '../components/CertificateCard'
import ProvenanceTimeline from '../components/ProvenanceTimeline'

const STEP_LABELS: Record<string, string> = {
  upload: 'Document Upload',
  lookup: 'Issuer Record Lookup',
  ocr: 'OCR Metadata Extraction',
  forgery: 'ML Forgery Scan',
  integrity: 'Rules Integrity Check',
  complete: 'Verification Logged',
}

export default function VerifyPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const urlCert = searchParams.get('cert') || ''
  const urlTenant = searchParams.get('tenant') || ''

  const [certNumber, setCertNumber] = useState(urlCert)
  const [docType, setDocType] = useState<string>('certificate')
  const [dragActive, setDragActive] = useState(false)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  
  const [animatedSteps, setAnimatedSteps] = useState<VerificationResult['steps']>([])
  const [result, setResult] = useState<VerificationResult | null>(null)
  const [isAnimating, setIsAnimating] = useState(false)

  // Dynamic branding: start with URL tenant, but can update to verified tenant after scan
  const [activeTenant, setActiveTenant] = useState<Tenant | null>(null)

  // Fetch initial tenant branding if present in URL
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

  // Mutation for verifying either via ID or upload
  const verifyMutation = useMutation({
    mutationFn: async (vars: { file?: File; certNum?: string; type?: string }) => {
      if (vars.file) {
        return api.verifyUpload(vars.file, vars.certNum, vars.type)
      } else if (vars.certNum) {
        return api.verify(vars.certNum.trim())
      }
      throw new Error('No input provided')
    },
    onMutate: () => {
      setResult(null)
      setAnimatedSteps([])
      setIsAnimating(true)
    },
    onSuccess: async (data) => {
      // Staggered animation of steps for the checkpoint experience
      for (let i = 0; i < data.steps.length; i++) {
        await new Promise((r) => setTimeout(r, 600))
        setAnimatedSteps((prev) => [...prev, data.steps[i]])
      }
      await new Promise((r) => setTimeout(r, 300))
      
      setResult(data)
      setIsAnimating(false)
      
      // If the result contains a verified tenant, adapt the UI branding to it!
      if (data.tenant) {
        setActiveTenant(data.tenant)
      }
    },
    onError: () => {
      setIsAnimating(false)
    },
  })

  // Form Submission
  const handleVerify = (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    if (isAnimating) return

    if (selectedFile) {
      verifyMutation.mutate({
        file: selectedFile,
        certNum: certNumber.trim() || undefined,
        type: docType,
      })
    } else if (certNumber.trim()) {
      verifyMutation.mutate({ certNum: certNumber.trim() })
    }
  }

  // Drag and drop handlers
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
      // Auto-detect doc type from extension/name
      if (file.name.toLowerCase().includes('pan')) {
        setDocType('pan')
      } else if (file.name.toLowerCase().includes('aadhaar') || file.name.toLowerCase().includes('aadhar')) {
        setDocType('aadhaar')
      } else {
        setDocType('certificate')
      }
    }
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0]
      setSelectedFile(file)
      if (file.name.toLowerCase().includes('pan')) {
        setDocType('pan')
      } else if (file.name.toLowerCase().includes('aadhaar') || file.name.toLowerCase().includes('aadhar')) {
        setDocType('aadhaar')
      } else {
        setDocType('certificate')
      }
    }
  }

  const clearFile = () => {
    setSelectedFile(null)
  }

  const brandColor = activeTenant?.brand_color || '#D4A017'

  return (
    <div className="max-w-4xl mx-auto px-6 py-12">
      {/* Brand Header */}
      {activeTenant && (
        <motion.div 
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          className="flex items-center justify-center gap-3 mb-6"
        >
          {activeTenant.logo_url ? (
            <img src={activeTenant.logo_url} alt={activeTenant.name} className="h-10 w-auto object-contain rounded" />
          ) : (
            <div 
              className="w-4 h-4 rounded-full" 
              style={{ backgroundColor: brandColor }}
            />
          )}
          <span className="font-mono text-sm tracking-wider uppercase text-ledger-muted">
            Secured Verification Hub : {activeTenant.name}
          </span>
        </motion.div>
      )}

      <div className="text-center mb-10">
        <h1 className="text-4xl font-semibold tracking-tight mb-3">
          CertVerify Ledger
        </h1>
        <p className="text-ledger-muted max-w-lg mx-auto">
          Audit credentials instantly. Submit a unique Certificate ID, upload a document copy, or drag-and-drop a scan for OCR and ML forgery checking.
        </p>
      </div>

      {/* Unified Input + Upload Form */}
      <form onSubmit={handleVerify} className="space-y-6 mb-12">
        <div className="relative group">
          <div 
            className="absolute -inset-0.5 rounded-xl blur opacity-25 group-focus-within:opacity-100 transition-opacity" 
            style={{ 
              background: `linear-gradient(135deg, ${brandColor}, transparent)` 
            }}
          />
          
          <div className="relative bg-ledger-surface border border-ledger-border rounded-xl p-6 space-y-4">
            
            {/* Certificate ID Text Input */}
            <div>
              <label className="block text-xs font-mono uppercase tracking-widest text-ledger-muted mb-2">
                Certificate ID Lookup (Optional if file uploaded)
              </label>
              <input
                type="text"
                value={certNumber}
                onChange={(e) => setCertNumber(e.target.value.toUpperCase())}
                placeholder="STAN-8B9C2A4F"
                className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-4 py-3 font-mono text-lg placeholder:text-ledger-muted/30 focus:outline-none focus:border-ledger-gold/50 tracking-widest"
                disabled={isAnimating}
              />
            </div>

            {/* Drag & Drop File Zone */}
            <div>
              <label className="block text-xs font-mono uppercase tracking-widest text-ledger-muted mb-2">
                Document Upload / Scan (PDF, PNG, JPG)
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
                    style={{ background: `linear-gradient(90deg, transparent, ${brandColor}, transparent)` }}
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
                      Drag & Drop scan image or <span className="text-ledger-gold hover:underline" style={{ color: brandColor }}>Browse file</span>
                    </div>
                    <div className="text-xs text-ledger-muted">PNG, JPG, JPEG, or PDF up to 10MB</div>
                  </label>
                ) : (
                  <div className="flex items-center justify-between bg-ledger-bg border border-ledger-border p-3 rounded-lg max-w-md mx-auto">
                    <div className="flex items-center gap-3 text-left min-w-0">
                      <span className="text-2xl">📄</span>
                      <div className="truncate">
                        <div className="text-sm font-mono truncate">{selectedFile.name}</div>
                        <div className="text-xs text-ledger-muted">{(selectedFile.size / 1024).toFixed(1)} KB</div>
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

            {/* Document Type Selector (only displayed when a file is selected) */}
            {selectedFile && (
              <motion.div 
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                className="grid grid-cols-2 gap-4 pt-2"
              >
                <div>
                  <label className="block text-xs font-mono uppercase tracking-widest text-ledger-muted mb-1">
                    Document Type
                  </label>
                  <select
                    value={docType}
                    onChange={(e) => setDocType(e.target.value)}
                    className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-3 py-2 text-sm text-zinc-300 focus:outline-none"
                    disabled={isAnimating}
                  >
                    <option value="certificate">Academic Certificate</option>
                    <option value="aadhaar">Government Aadhaar Card</option>
                    <option value="pan">Government PAN Card</option>
                    <option value="other">Other Identity Document</option>
                  </select>
                </div>
              </motion.div>
            )}

            {/* Submit Button */}
            <div className="pt-2">
              <button
                type="submit"
                disabled={(!certNumber.trim() && !selectedFile) || isAnimating}
                className="w-full py-4 text-ledger-bg font-semibold rounded-lg hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed transition-all font-mono tracking-widest text-center"
                style={{ backgroundColor: brandColor }}
              >
                {isAnimating ? 'COMMENCING LEDGER SCAN...' : 'VERIFY DOCUMENT INTEGRITY'}
              </button>
            </div>

          </div>
        </div>
      </form>

      {/* Checklist Animation checkpoint */}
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
                CRITICAL ERROR: Connection to verify gateway failed. Please check network routing.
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
            transition={{ duration: 0.5 }}
            className="space-y-8"
          >
            {result.certificate ? (
              <>
                <CertificateCard
                  certificate={result.certificate}
                  tenant={result.tenant}
                  isValid={result.result === 'valid'}
                />
                
                {/* Rule failure disclosures if suspicious or invalid */}
                {result.result !== 'valid' && result.steps.some(s => s.step === 'integrity' && s.status !== 'passed') && (
                  <div className="bg-zinc-900/40 border border-ledger-border p-6 rounded-xl space-y-3">
                    <h3 className="text-xs font-mono uppercase tracking-widest text-ledger-flagged font-semibold">
                      Security Exception Alert
                    </h3>
                    <p className="text-sm text-zinc-300">
                      {result.steps.find(s => s.step === 'integrity')?.detail || "Rule checks identified mismatching parameters."}
                    </p>
                  </div>
                )}

                <ProvenanceTimeline
                  certificate={result.certificate}
                  verificationId={result.verification_id}
                />
              </>
            ) : (
              /* Non-Certificate Document Verification card (e.g. Aadhaar/PAN) */
              <div className="bg-ledger-surface border border-ledger-border rounded-xl p-8 space-y-6">
                <div className="flex justify-between items-start">
                  <div>
                    <span className="text-xs font-mono uppercase tracking-widest text-ledger-muted">
                      Extracted Identity Document Record
                    </span>
                    <h2 className="text-2xl font-semibold mt-1">
                      {result.result === 'valid' ? '✓ Verified ID Document' : result.result === 'suspicious' ? '⚠ Suspicious ID Document' : '✗ Invalid ID Document'}
                    </h2>
                  </div>
                  
                  {/* Tamper Seal Badge */}
                  <div className={`w-14 h-14 rounded-full border-2 flex items-center justify-center ${
                    result.result === 'valid' 
                      ? 'border-ledger-verified bg-ledger-verified/10 text-ledger-verified' 
                      : result.result === 'suspicious'
                        ? 'border-ledger-suspicious bg-ledger-suspicious/10 text-ledger-suspicious'
                        : 'border-ledger-flagged bg-ledger-flagged/10 text-ledger-flagged'
                  }`}>
                    {result.result === 'valid' ? '✓' : result.result === 'suspicious' ? '!' : '✗'}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-6 text-sm border-t border-ledger-border pt-6">
                  <div>
                    <span className="text-xs font-mono text-ledger-muted uppercase tracking-wider block mb-1">Extracted Name</span>
                    <span className="font-medium text-zinc-200">{result.steps.find(s => s.step === 'ocr')?.detail?.includes('mismatch') ? 'NAME MISMATCH' : (result.certificate?.holder_name || 'N/A')}</span>
                  </div>
                  <div>
                    <span className="text-xs font-mono text-ledger-muted uppercase tracking-wider block mb-1">Doc Type</span>
                    <span className="font-mono text-zinc-200 uppercase">{docType}</span>
                  </div>
                  <div>
                    <span className="text-xs font-mono text-ledger-muted uppercase tracking-wider block mb-1">Verification Ledger ID</span>
                    <span className="font-mono text-xs text-ledger-muted block truncate max-w-xs">{result.verification_id}</span>
                  </div>
                  <div>
                    <span className="text-xs font-mono text-ledger-muted uppercase tracking-wider block mb-1">Rules Status</span>
                    <span className={`font-mono text-xs uppercase ${result.result === 'valid' ? 'text-ledger-verified' : 'text-ledger-flagged'}`}>
                      {result.steps.find(s => s.step === 'integrity')?.detail || 'COMPLETE'}
                    </span>
                  </div>
                </div>

                {/* Inspect OCR Extracted JSON raw info */}
                <div className="border-t border-ledger-border pt-4">
                  <details className="cursor-pointer group text-xs text-ledger-muted font-mono">
                    <summary className="hover:text-ledger-gold transition-colors outline-none py-1">
                      Inspect cryptographic OCR payload details [+]
                    </summary>
                    <div className="mt-3 bg-ledger-bg p-4 rounded border border-ledger-border overflow-x-auto text-zinc-400 text-left leading-relaxed">
                      <pre>{JSON.stringify(result.steps.find(s => s.step === 'ocr'), null, 2)}</pre>
                    </div>
                  </details>
                </div>
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
