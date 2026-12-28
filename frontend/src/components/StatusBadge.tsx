import { Loader2 } from 'lucide-react'
import { DOCUMENT_STATUS_LABELS, JOB_STATUS_LABELS } from '../lib/constants'
import { cx } from '../lib/format'

const TONES: Record<string, string> = {
  ready: 'success',
  succeeded: 'success',
  failed: 'danger',
  processing: 'warning',
  running: 'warning',
  pending: 'neutral',
  queued: 'neutral',
}

interface StatusBadgeProps {
  status: string
  kind?: 'document' | 'job'
}

export function StatusBadge({ status, kind = 'document' }: StatusBadgeProps) {
  const labels = kind === 'document' ? DOCUMENT_STATUS_LABELS : JOB_STATUS_LABELS
  const tone = TONES[status] ?? 'neutral'
  const spinning = status === 'processing' || status === 'running'

  return (
    <span className={cx('status-badge', `status-${tone}`)}>
      {spinning ? <Loader2 size={12} className="spin" /> : <span className="badge-dot" />}
      {labels[status] ?? status}
    </span>
  )
}

