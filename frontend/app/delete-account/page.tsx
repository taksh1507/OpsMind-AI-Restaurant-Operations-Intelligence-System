'use client'

import { useState, type FormEvent } from 'react'
import Link from 'next/link'
import axios from 'axios'

// Public page: customers can delete their app account without installing the app.
const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

export default function DeleteAccountPage() {
  const [step, setStep] = useState<'email' | 'code' | 'done'>('email')
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    try {
      if (step === 'email') {
        await axios.post(`${API}/app/auth/delete-request`, { email })
        setStep('code')
      } else {
        await axios.post(`${API}/app/auth/delete-confirm`, { email, code })
        setStep('done')
      }
    } catch (error) {
      const detail = axios.isAxiosError(error) ? error.response?.data?.detail : null
      setMessage(typeof detail === 'string' ? detail : 'That did not work. Check your details and try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto max-w-md space-y-4 p-4 sm:p-6">
      <h1 className="text-3xl font-extrabold">Delete your OpsMind account</h1>
      <p className="text-muted">
        This permanently removes your name, email, phone, preferences, reviews and notifications. Order and payment
        records are kept without your name. Active orders and bookings must be cancelled or completed first.
      </p>
      {step === 'done' ? <p role="status" className="card p-5 font-bold">Your account has been deleted.</p> : (
        <form onSubmit={submit} className="card space-y-3 p-5">
          <label className="block space-y-1">
            <span className="text-sm font-semibold">Account email</span>
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} disabled={step === 'code'}
              className="w-full rounded-xl border border-line bg-white p-3" autoComplete="email" />
          </label>
          {step === 'code' && (
            <label className="block space-y-1">
              <span className="text-sm font-semibold">If an account exists, we emailed it a 6-digit code</span>
              <input required inputMode="numeric" pattern="\d{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)}
                className="w-full rounded-xl border border-line bg-white p-3" autoComplete="one-time-code" />
            </label>
          )}
          {message && <p role="alert" className="font-semibold text-red-700">{message}</p>}
          <button type="submit" disabled={busy} className="w-full rounded-full bg-black p-3 font-bold text-white disabled:opacity-50">
            {step === 'email' ? 'Email me a code' : 'Permanently delete my account'}
          </button>
          {step === 'code' && (
            <button type="button" onClick={() => { setStep('email'); setCode(''); setMessage('') }} className="w-full p-2 font-semibold underline">
              Use a different email or resend
            </button>
          )}
        </form>
      )}
      <Link href="/privacy" className="font-semibold underline">Privacy policy</Link>
    </main>
  )
}
