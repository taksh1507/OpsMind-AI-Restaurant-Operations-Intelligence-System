import { router } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { useState } from 'react'
import { Body, Button, Card, Chip, Empty, Heading, Input, Screen, Wrap } from '../../components/ui'
import { request } from '../../lib/api'
import { useSession } from '../../lib/session'
import type { Customer } from '../../lib/types'

const WEB_URL = process.env.EXPO_PUBLIC_WEB_URL || 'http://localhost:3000'
const DIETS = ['Vegetarian', 'Vegan', 'Gluten free', 'Nut free', 'Halal', 'Jain']

function DeleteAccount() {
  const { deleteAccount } = useSession()
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  if (!open) return <Button title="Delete account" tone="danger" onPress={() => setOpen(true)} />

  async function confirm() {
    setBusy(true)
    try {
      await deleteAccount(password)
    } catch (error) {
      setMessage((error as Error).message)
      setBusy(false)
    }
  }

  return (
    <Card>
      <Heading>Delete your account</Heading>
      <Body muted>This permanently removes your name, email, phone, preferences, reviews and notifications. Order and payment records are kept without your name. It cannot be undone.</Body>
      <Input label="Enter your password to confirm" value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" />
      {!!message && <Body alert>{message}</Body>}
      <Button title="Permanently delete my account" tone="danger" busy={busy} disabled={password.length < 8} onPress={confirm} />
      <Button title="Keep my account" tone="plain" onPress={() => { setOpen(false); setPassword(''); setMessage('') }} />
    </Card>
  )
}

function Details({ customer }: { customer: Customer }) {
  const { update, signOut } = useSession()
  const [name, setName] = useState(customer.name)
  const [phone, setPhone] = useState(customer.phone)
  const [dietary, setDietary] = useState(customer.dietary)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  async function save() {
    setBusy(true)
    try {
      update(await request<Customer>('/app/auth/me', 'PATCH', { name, phone, dietary }))
      setMessage('Saved')
    } catch (error) {
      setMessage((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Card>
        <Heading>{customer.email}</Heading>
        <Input label="Name" value={name} onChangeText={setName} />
        <Input label="Phone" value={phone} onChangeText={setPhone} keyboardType="phone-pad" />
        <Body bold>Dietary preferences</Body>
        <Wrap>
          {DIETS.map((d) => <Chip key={d} title={d} selected={dietary.includes(d)} onPress={() => setDietary(dietary.includes(d) ? dietary.filter((x) => x !== d) : [...dietary, d])} />)}
        </Wrap>
        {!!message && <Body muted>{message}</Body>}
        <Button title="Save" tone="lime" busy={busy} disabled={!name.trim()} onPress={save} />
      </Card>
      <Button title="Sign out" tone="plain" onPress={signOut} />
      <DeleteAccount />
    </>
  )
}

export default function Profile() {
  const { customer } = useSession()
  return (
    <Screen>
      {customer ? <Details key={customer.id} customer={customer} /> : (
        <>
          <Empty title="Welcome to OpsMind" hint="Sign in to order, book tables and collect your food." />
          <Button title="Sign in or create account" tone="lime" onPress={() => router.push('/auth')} />
        </>
      )}
      <Button title="Privacy policy" tone="plain" onPress={() => void WebBrowser.openBrowserAsync(`${WEB_URL}/privacy`)} />
    </Screen>
  )
}
