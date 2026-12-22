'use client'

import { useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from 'react'
import { showToast } from '@/hooks/useWebSocket'
import { errorText } from '@/lib/restaurant-api'

export const inputClass = 'w-full rounded-xl border border-line bg-background px-3 py-2 text-sm'

export function Button({ tone = 'dark', className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'dark' | 'lime' | 'plain' | 'danger' }) {
  const tones = { dark: 'bg-charcoal text-white', lime: 'bg-lime text-charcoal', plain: 'border border-line bg-surface text-foreground', danger: 'bg-alert/10 text-alert' }
  return <button type="button" {...props} className={`min-h-10 rounded-full px-4 text-sm font-bold disabled:opacity-50 ${tones[tone]} ${className}`} />
}

export function Field({ label, hint, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <label className="block text-sm font-semibold">
      {label}
      <input {...props} className={`${inputClass} mt-1`} />
      {hint && <span className="mt-1 block text-xs font-normal text-muted">{hint}</span>}
    </label>
  )
}

export function Check({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className="flex min-h-10 items-center gap-2 text-sm font-semibold">
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="size-4 accent-charcoal" />
      {label}
    </label>
  )
}

export function Tabs<T extends string>({ value, options, onChange }: { value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <div role="tablist" className="scroll-x flex gap-2">
      {options.map(([key, label]) => (
        <button key={key} role="tab" type="button" aria-selected={value === key} onClick={() => onChange(key)}
          className={`min-h-10 shrink-0 rounded-full px-4 text-sm font-bold ${value === key ? 'bg-charcoal text-lime' : 'bg-surface text-muted'}`}>
          {label}
        </button>
      ))}
    </div>
  )
}

export function Header({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-3xl font-extrabold">{title}</h1><p className="text-muted">{children}</p></div>
      {action}
    </div>
  )
}

/** Run a mutation with a busy flag and toast feedback. */
export function useAction(refresh?: () => unknown) {
  const [busy, setBusy] = useState(false)
  async function run(action: () => Promise<unknown>, ok?: string) {
    setBusy(true)
    try {
      await action()
      if (ok) showToast(ok, 'success')
      return true
    } catch (error) {
      showToast(errorText(error), 'error')
      return false
    } finally {
      setBusy(false)
      await refresh?.()
    }
  }
  return { busy, run }
}
