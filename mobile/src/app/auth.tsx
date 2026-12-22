import { router } from 'expo-router'
import { useState } from 'react'
import { Body, Button, Card, Heading, Input, Screen } from '../components/ui'
import { request } from '../lib/api'
import { useSession } from '../lib/session'

type Mode = 'login' | 'register' | 'verify' | 'forgot' | 'reset'
const TITLES: Record<Mode, string> = { login: 'Sign in', register: 'Create account', verify: 'Verify your email', forgot: 'Reset password', reset: 'Choose a new password' }

export default function Auth() {
  const { signIn } = useSession()
  const [mode, setMode] = useState<Mode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const needsCode = mode === 'verify' || mode === 'reset'
  const needsPassword = mode !== 'forgot'
  const ready = email.includes('@') && (!needsPassword || password.length >= 8) && (!needsCode || code.length === 6) && (mode !== 'register' || !!name.trim())

  const go = (next: Mode) => { setMode(next); setMessage(''); setCode('') }
  const done = () => (router.canGoBack() ? router.back() : router.replace('/'))

  async function submit() {
    setBusy(true)
    setMessage('')
    const address = email.trim()
    try {
      if (mode === 'login' || mode === 'verify') {
        await signIn(mode, mode === 'login' ? { email: address, password } : { email: address, password, code })
        done()
      } else if (mode === 'register') {
        await request('/app/auth/register', 'POST', { email: address, password, name: name.trim() })
        go('verify')
        setMessage('We emailed you a 6-digit code.')
      } else if (mode === 'forgot') {
        await request('/app/auth/forgot', 'POST', { email: address })
        go('reset')
        setPassword('')
        setMessage('If the address has an account, a code is on its way.')
      } else {
        await request('/app/auth/reset', 'POST', { email: address, code, new_password: password })
        go('login')
        setMessage('Password updated. Sign in.')
      }
    } catch (error) {
      const failure = error as Error
      if (failure.message === 'Verify your email first') {
        await request('/app/auth/resend', 'POST', { email: address }).catch(() => {})
        go('verify')
      }
      setMessage(failure.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Screen>
      <Card>
        <Heading>{TITLES[mode]}</Heading>
        <Input label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" autoComplete="email" />
        {mode === 'register' && <Input label="Your name" value={name} onChangeText={setName} autoComplete="name" />}
        {needsCode && <Input label="6-digit code" value={code} onChangeText={(v) => setCode(v.replace(/\D/g, '').slice(0, 6))} keyboardType="number-pad" autoComplete="one-time-code" />}
        {needsPassword && <Input label={mode === 'reset' ? 'New password (8+ characters)' : 'Password (8+ characters)'} value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" />}
        {!!message && <Body bold>{message}</Body>}
        <Button title={TITLES[mode]} tone="lime" busy={busy} disabled={!ready} onPress={submit} />
      </Card>
      {mode === 'login' && <><Button title="Create an account" tone="plain" onPress={() => go('register')} /><Button title="Forgot password" tone="plain" onPress={() => go('forgot')} /></>}
      {mode !== 'login' && <Button title="Back to sign in" tone="plain" onPress={() => go('login')} />}
    </Screen>
  )
}
