'use client'

import { Suspense, useState } from 'react'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { AlertCircle, CheckCircle2, Loader, Lock } from 'lucide-react'
import apiClient from '@/lib/api-client'
import { extractApiError } from '@/lib/menu-api'
import { AuthShell } from '@/components/ui/AuthShell'
import { AuthField } from '@/components/ui/AuthField'

function ResetForm() {
  const token = useSearchParams().get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (password.length < 8) return setError('Password must be at least 8 characters')
    if (password !== confirm) return setError('Passwords do not match')
    setBusy(true)
    try {
      await apiClient.post('/auth/reset-password', { token, new_password: password })
      localStorage.removeItem('access_token')
      setDone(true)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setBusy(false)
    }
  }

  if (!token) return <p role="alert" className="mt-6 rounded-2xl border border-alert/40 bg-alert/10 p-4 text-sm font-semibold">This reset link is missing its token. Request a new link.</p>
  if (done) return (
    <div role="status" className="mt-6 flex items-start gap-2 rounded-2xl border border-success/40 bg-success/10 p-4 text-sm font-semibold">
      <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-success" />Password updated. You can now sign in with your new password.
    </div>
  )
  return (
    <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
      <AuthField label="New password" type="password" autoComplete="new-password" icon={<Lock size={18} />} value={password} onChange={(e) => { setPassword(e.target.value); setError(null) }} disabled={busy} required />
      <AuthField label="Confirm new password" type="password" autoComplete="new-password" icon={<Lock size={18} />} value={confirm} onChange={(e) => { setConfirm(e.target.value); setError(null) }} disabled={busy} required />
      {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-alert/40 bg-alert/10 p-3 text-sm"><AlertCircle size={18} className="mt-0.5 shrink-0 text-alert" />{error}</div>}
      <button type="submit" disabled={busy} className="flex w-full items-center justify-center gap-2 rounded-full bg-accent py-3 text-sm font-bold text-charcoal disabled:opacity-60">
        {busy ? <><Loader className="animate-spin" size={18} /> Saving…</> : 'Set new password'}
      </button>
    </form>
  )
}

export default function ResetPasswordPage() {
  return (
    <AuthShell>
      <div className="card p-6 sm:p-8">
        <h1 className="text-3xl font-extrabold">Choose a new password</h1>
        <p className="mt-1 text-sm text-muted">You will be signed out everywhere after changing it.</p>
        <Suspense fallback={<div className="skeleton mt-6 h-32" />}><ResetForm /></Suspense>
        <p className="mt-6 text-center text-sm text-muted"><Link href="/login" className="font-bold text-accent-ink hover:underline">Back to sign in</Link></p>
      </div>
    </AuthShell>
  )
}
