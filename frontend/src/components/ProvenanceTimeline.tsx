import { motion } from 'framer-motion'
import type { Certificate } from '../lib/api'

interface Props {
  certificate: Certificate
  verificationId: string | null
}

export default function ProvenanceTimeline({ certificate, verificationId }: Props) {
  const events = [
    {
      label: 'Issued',
      date: certificate.created_at,
      detail: `Certificate ${certificate.cert_number} created`,
    },
    {
      label: 'Hash Generated',
      date: certificate.created_at,
      detail: `${certificate.file_hash.slice(0, 24)}…`,
    },
    {
      label: 'Verified',
      date: new Date().toISOString(),
      detail: verificationId ? `Log entry ${verificationId.slice(0, 8)}…` : 'This session',
    },
  ]

  return (
    <div className="bg-ledger-surface border border-ledger-border rounded-xl p-6">
      <h3 className="text-xs font-mono uppercase tracking-widest text-ledger-muted mb-6">
        Provenance Timeline
      </h3>
      <div className="relative pl-6">
        <div className="absolute left-[7px] top-2 bottom-2 w-px bg-ledger-border" />
        {events.map((event, i) => (
          <motion.div
            key={event.label}
            initial={{ opacity: 0, x: -8 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: i * 0.15 }}
            className="relative pb-6 last:pb-0"
          >
            <div className="absolute -left-6 top-1.5 w-3.5 h-3.5 rounded-full border-2 border-ledger-gold bg-ledger-bg" />
            <div className="text-sm font-medium">{event.label}</div>
            <div className="text-xs text-ledger-muted font-mono mt-0.5">{event.detail}</div>
            <div className="text-xs text-ledger-muted/60 mt-1">
              {new Date(event.date).toLocaleString()}
            </div>
          </motion.div>
        ))}
      </div>
    </div>
  )
}
