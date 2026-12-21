import type { ReactNode } from 'react'
import { AlertTriangle, Inbox, RotateCw } from 'lucide-react'

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-line px-6 py-10 text-center">
      <span className="flex size-11 items-center justify-center rounded-full bg-surface-2 text-muted"><Inbox size={20} aria-hidden /></span>
      <p className="font-bold text-foreground">{title}</p>
      {children && <p className="max-w-md text-sm text-muted">{children}</p>}
      {action}
    </div>
  )
}

export function ErrorState({ message = 'Something went wrong.', onRetry }: { message?: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-2 rounded-2xl border border-alert/30 bg-alert/5 px-6 py-8 text-center">
      <span className="flex size-11 items-center justify-center rounded-full bg-alert/15 text-alert"><AlertTriangle size={20} aria-hidden /></span>
      <p className="max-w-md text-sm font-semibold text-foreground">{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-1 inline-flex items-center gap-2 rounded-full bg-charcoal px-4 py-2 text-sm font-bold text-white hover:bg-charcoal-2">
          <RotateCw size={14} aria-hidden /> Try again
        </button>
      )}
    </div>
  )
}
