import { motion } from 'framer-motion'

interface Step {
  step: string
  status: string
  detail: string | null
}

interface Props {
  steps: Step[]
  labels: Record<string, string>
}

const statusIcon: Record<string, string> = {
  running: '◌',
  passed: '✓',
  failed: '✗',
  warning: '!',
  info: 'i',
}

const statusColor: Record<string, string> = {
  running: 'text-ledger-gold border-ledger-gold/50',
  passed: 'text-ledger-verified border-ledger-verified/50',
  failed: 'text-ledger-flagged border-ledger-flagged/50',
  warning: 'text-ledger-suspicious border-ledger-suspicious/50',
  info: 'text-zinc-400 border-zinc-600/60',
}

export default function VerificationSteps({ steps, labels }: Props) {
  return (
    <div className="bg-ledger-surface border border-ledger-border rounded-xl p-6">
      <h3 className="text-xs font-mono uppercase tracking-widest text-ledger-muted mb-5">
        Security Checkpoint
      </h3>
      <div className="space-y-4">
        {steps.map((step, i) => (
          <motion.div
            key={`${step.step}-${i}`}
            initial={{ opacity: 0, x: -12 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.08 }}
            className="flex items-start gap-4"
          >
            <div
              className={`w-8 h-8 rounded-full border flex items-center justify-center text-sm shrink-0 ${
                statusColor[step.status] || statusColor.running
              }`}
            >
              {statusIcon[step.status] || '·'}
            </div>
            <div className="flex-1 min-w-0">
              <div className="font-medium text-sm">
                {labels[step.step] || step.step}
              </div>
              {step.detail && (
                <div className="text-ledger-muted text-xs mt-0.5 font-mono break-words">
                  {step.detail}
                </div>
              )}
            </div>
          </motion.div>
        ))}
      </div>
    </div>
  )
}
