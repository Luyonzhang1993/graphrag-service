import { Loader2 } from 'lucide-react'
import { Modal } from './Modal'

interface ConfirmDialogProps {
  open: boolean
  title: string
  description: string
  confirmLabel?: string
  danger?: boolean
  loading?: boolean
  onConfirm: () => void
  onClose: () => void
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = '确认',
  danger = false,
  loading = false,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  return (
    <Modal
      open={open}
      title={title}
      onClose={loading ? () => undefined : onClose}
      size="sm"
      footer={
        <>
          <button type="button" className="button ghost" onClick={onClose} disabled={loading}>
            取消
          </button>
          <button
            type="button"
            className={danger ? 'button danger' : 'button primary'}
            onClick={onConfirm}
            disabled={loading}
          >
            {loading ? <Loader2 size={15} className="spin" /> : null}
            {confirmLabel}
          </button>
        </>
      }
    >
      <p className="confirm-description">{description}</p>
    </Modal>
  )
}

