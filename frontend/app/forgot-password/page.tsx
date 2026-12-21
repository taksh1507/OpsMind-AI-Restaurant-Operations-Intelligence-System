'use client'

import { useState } from 'react'
import Link from 'next/link'
import { AlertCircle, Loader, Mail, Send } from 'lucide-react'
import apiClient from '@/lib/api-client'
import { extractApiError } from '@/lib/menu-api'
import { AuthShell } from '@/components/ui/AuthShell'
import { AuthField } from '@/components/ui/AuthField'

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!email.includes('@')) return setError('Please enter a valid email address')
    setBusy(true)
    try {
      const { data } = await apiClient.post<{ message: string }>('/auth/forgot-password', { email: email.trim() })
      setMessage(data.message)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell>
      <div className="card p-6 sm:p-8">
        <h1 className="text-3xl font-extrabold">Reset your password</h1>
        <p className="mt-1 text-sm text-muted">Enter your account email and we will send you a link.</p>
        {message ? (
          <div role="status" className="mt-6 rounded-2xl border border-success/40 bg-success/10 p-4 text-sm font-semibold">{message}</div>
        ) : (
          <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
            <AuthField label="Email address" type="email" autoComplete="email" placeholder="you@restaurant.com" icon={<Mail size={18} />}
              value={email} onChange={(e) => { setEmail(e.target.value); setError(null) }} disabled={busy} required />
            {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-alert/40 bg-alert/10 p-3 text-sm"><AlertCircle size={18} className="mt-0.5 shrink-0 text-alert" />{error}</div>}
            <button type="submit" disabled={busy} className="flex w-full items-center justify-center gap-2 rounded-full bg-accent py-3 text-sm font-bold text-charcoal disabled:opacity-60">
              {busy ? <><Loader className="animate-spin" size={18} /> Sending…</> : <><Send size={18} /> Send reset link</>}
            </button>
          </form>
        )}
        <p className="mt-6 text-center text-sm text-muted"><Link href="/login" className="font-bold text-accent-ink hover:underline">Back to sign in</Link></p>
      </div>
    </AuthShell>
  )
}
