import type { DocumentRecord, OcrExtractionResult, RuleCheckResult } from '../lib/api'

interface Props {
  resultStatus: string
  ocr: OcrExtractionResult | null | undefined
  ruleChecks: RuleCheckResult[]
  anomalyFlags: string[]
  document?: DocumentRecord | null
  mlRiskScore?: number | null
  mlLabel?: string | null
  mlModelVersion?: string | null
  mlLatencyMs?: number | null
}

const ruleStatusBadge: Record<string, string> = {
  passed: 'bg-ledger-verified/15 text-ledger-verified border-ledger-verified/30',
  warning: 'bg-ledger-suspicious/15 text-ledger-suspicious border-ledger-suspicious/30',
  failed: 'bg-ledger-flagged/15 text-ledger-flagged border-ledger-flagged/30',
  info: 'bg-zinc-800 text-zinc-300 border-zinc-700',
}

export default function OcrResultPanel({
  resultStatus,
  ocr,
  ruleChecks,
  anomalyFlags,
  document,
  mlRiskScore,
  mlLabel,
  mlModelVersion,
  mlLatencyMs,
}: Props) {
  if (!ocr && ruleChecks.length === 0 && mlRiskScore == null) return null

  const avgConfPct = ocr ? Math.round(ocr.average_confidence * 100) : 0
  const hasMlScore = mlRiskScore != null
  const mlRiskPct = hasMlScore ? Math.round(mlRiskScore * 100) : 0
  const resolvedMlLabel =
    mlLabel ||
    (hasMlScore
      ? mlRiskScore >= 0.7
        ? 'forged'
        : mlRiskScore >= 0.35
          ? 'suspicious'
          : 'genuine'
      : null)

  return (
    <div className="bg-ledger-surface border border-ledger-border rounded-xl p-6 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-ledger-border pb-4">
        <div>
          <span className="text-xs font-mono uppercase tracking-widest text-ledger-muted">
            Phase 2 &amp; 3 · EasyOCR, Rule-Based &amp; ML Forgery Analysis
          </span>
          <h3 className="text-lg font-semibold mt-1">
            {resultStatus === 'valid'
              ? '✓ Document Checks Passed'
              : resultStatus === 'suspicious'
                ? '⚠ Document Flagged for Review'
                : '✗ Document Verification Failed'}
          </h3>
        </div>
        {ocr && (
          <div className="flex items-center gap-3">
            <div className="text-right">
              <div className="text-[11px] font-mono uppercase text-ledger-muted">OCR Confidence</div>
              <div
                className={`text-sm font-mono font-semibold ${
                  avgConfPct >= 60
                    ? 'text-ledger-verified'
                    : avgConfPct >= 30
                      ? 'text-ledger-suspicious'
                      : 'text-ledger-flagged'
                }`}
              >
                {avgConfPct}% ({ocr.line_count} lines)
              </div>
            </div>
            <span className="px-2.5 py-1 rounded border border-ledger-border bg-ledger-bg font-mono text-xs uppercase text-zinc-300">
              {ocr.engine}
            </span>
          </div>
        )}
      </div>

      {/* Extracted Fields Grid */}
      {ocr && (
        <div>
          <h4 className="text-xs font-mono uppercase tracking-widest text-ledger-muted mb-3">
            Extracted Document Fields
          </h4>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4 text-sm">
            <FieldBox label="Document Type" value={ocr.doc_type.toUpperCase()} mono />
            <FieldBox label="Detected ID / Number" value={ocr.id_number || 'Not detected'} mono />
            <FieldBox label="Holder / Name" value={ocr.name || 'Not detected'} />
            <FieldBox label="Issuer / Institution" value={ocr.issuer || 'Not detected'} />
            <FieldBox label="Credential / Type" value={ocr.cert_type || 'Not detected'} />
            <FieldBox
              label={ocr.doc_type === 'certificate' ? 'Issue Date' : 'DOB / Issue Date'}
              value={ocr.issue_date || ocr.dob || 'Not detected'}
              mono
            />
          </div>
        </div>
      )}

      {/* Phase 3 ML Forgery Risk Score */}
      <div className="bg-ledger-bg border border-ledger-border rounded-lg p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h4 className="text-xs font-mono uppercase tracking-widest text-ledger-muted">
              ML Visual Forgery Detection (Phase 3 · ResNet18 ONNX)
            </h4>
            {mlModelVersion && (
              <div className="text-[11px] font-mono text-ledger-muted mt-0.5">
                Model: {mlModelVersion}
                {mlLatencyMs != null && ` · ${mlLatencyMs.toFixed(1)} ms`}
              </div>
            )}
          </div>
          {hasMlScore && resolvedMlLabel ? (
            <div className="flex items-center gap-2.5">
              <span className="text-sm font-mono font-semibold text-zinc-100">
                Risk: {mlRiskScore.toFixed(2)} ({mlRiskPct}%)
              </span>
              <span
                className={`px-2.5 py-0.5 rounded border text-[11px] font-mono uppercase ${
                  mlRiskScore >= 0.7
                    ? ruleStatusBadge.failed
                    : mlRiskScore >= 0.35
                      ? ruleStatusBadge.warning
                      : ruleStatusBadge.passed
                }`}
              >
                {resolvedMlLabel}
              </span>
            </div>
          ) : (
            <span className="px-2.5 py-0.5 rounded border text-[11px] font-mono uppercase bg-zinc-800 text-zinc-400 border-zinc-700">
              Unavailable
            </span>
          )}
        </div>
        {hasMlScore ? (
          <div className="space-y-1.5">
            <div className="h-2 w-full bg-zinc-800 rounded-full overflow-hidden">
              <div
                className={`h-full transition-all ${
                  mlRiskScore >= 0.7
                    ? 'bg-ledger-flagged'
                    : mlRiskScore >= 0.35
                      ? 'bg-ledger-suspicious'
                      : 'bg-ledger-verified'
                }`}
                style={{ width: `${Math.max(4, Math.min(100, mlRiskPct))}%` }}
              />
            </div>
            <div className="flex justify-between text-[11px] font-mono text-ledger-muted">
              <span>0.00 Genuine</span>
              <span>0.35 Review Escalation</span>
              <span>0.70 High Forgery Risk</span>
            </div>
          </div>
        ) : (
          <p className="text-xs text-ledger-muted">
            ML microservice was unreachable or unconfigured during this check; verification proceeded safely using EasyOCR and rule-based validation.
          </p>
        )}
      </div>

      {/* Anomaly Flags Banner */}
      {anomalyFlags.length > 0 && (
        <div className="bg-ledger-flagged/10 border border-ledger-flagged/30 rounded-lg p-4 space-y-1.5">
          <div className="text-xs font-mono uppercase tracking-widest text-ledger-flagged font-semibold">
            Anomaly Flags ({anomalyFlags.length})
          </div>
          <ul className="list-disc list-inside text-xs text-zinc-200 space-y-1">
            {anomalyFlags.map((flag, i) => (
              <li key={i}>{flag}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Rule-Based Validation Breakdown */}
      {ruleChecks.length > 0 && (
        <div>
          <h4 className="text-xs font-mono uppercase tracking-widest text-ledger-muted mb-3">
            Rule-Based Validation Checks
          </h4>
          <div className="divide-y divide-ledger-border border border-ledger-border rounded-lg overflow-hidden">
            {ruleChecks.map((check) => (
              <div
                key={check.rule}
                className="px-4 py-3 bg-ledger-bg/50 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="text-sm font-medium text-zinc-200">{check.label}</div>
                  <div className="text-xs text-ledger-muted mt-0.5 break-words">{check.detail}</div>
                </div>
                <span
                  className={`self-start sm:self-center shrink-0 px-2.5 py-0.5 rounded border text-[11px] font-mono uppercase ${
                    ruleStatusBadge[check.status] || ruleStatusBadge.info
                  }`}
                >
                  {check.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Uploaded File Metadata + Raw OCR Text */}
      <div className="border-t border-ledger-border pt-4 flex flex-col gap-3">
        {document && (
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs font-mono text-ledger-muted">
            <span>File: {document.original_filename || 'upload'}</span>
            {document.file_size != null && (
              <span>Size: {(document.file_size / 1024).toFixed(1)} KB</span>
            )}
            {document.file_hash && (
              <span className="truncate max-w-xs">SHA-256: {document.file_hash.slice(0, 16)}…</span>
            )}
          </div>
        )}

        {ocr && (
          <details className="cursor-pointer text-xs text-ledger-muted font-mono">
            <summary className="hover:text-ledger-gold transition-colors outline-none py-1">
              Inspect raw EasyOCR text &amp; line confidences [+]
            </summary>
            <div className="mt-3 bg-ledger-bg p-4 rounded border border-ledger-border space-y-3">
              {ocr.lines.length > 0 ? (
                <div className="space-y-1.5">
                  {ocr.lines.map((line, idx) => (
                    <div key={idx} className="flex justify-between gap-4 text-zinc-300">
                      <span className="break-words">{line.text}</span>
                      <span className="shrink-0 text-ledger-muted">
                        {Math.round(line.confidence * 100)}%
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-zinc-500">No text lines extracted.</div>
              )}
            </div>
          </details>
        )}
      </div>
    </div>
  )
}

function FieldBox({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  const missing = value === 'Not detected'
  return (
    <div className="bg-ledger-bg border border-ledger-border rounded-lg p-3">
      <div className="text-[11px] font-mono uppercase tracking-wider text-ledger-muted mb-1">
        {label}
      </div>
      <div
        className={`text-sm break-words ${mono ? 'font-mono' : 'font-medium'} ${
          missing ? 'text-zinc-500 italic' : 'text-zinc-100'
        }`}
      >
        {value}
      </div>
    </div>
  )
}
