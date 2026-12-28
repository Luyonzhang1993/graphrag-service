import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react'
import type { ToastItem } from '../hooks/useToasts'
import { cx } from '../lib/format'

interface ToastStackProps {
  toasts: ToastItem[]
  onDismiss: (id: number) => void
}

export function ToastStack({ toasts, onDismiss }: ToastStackProps) {
  return (
    <div className="toast-stack" aria-live="polite">
      {toasts.map((toast) => (
        <div key={toast.id} className={cx('toast', `toast-${toast.kind}`)} role="status">
          <span className="toast-icon">
            {toast.kind === 'success' ? (
              <CheckCircle2 size={17} />
            ) : toast.kind === 'error' ? (
              <AlertTriangle size={17} />
            ) : (
              <Info size={17} />
            )}
          </span>
          <span className="toast-message">{toast.message}</span>
          <button type="button" className="toast-close" onClick={() => onDismiss(toast.id)} aria-label="关闭提示">
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  )
}

