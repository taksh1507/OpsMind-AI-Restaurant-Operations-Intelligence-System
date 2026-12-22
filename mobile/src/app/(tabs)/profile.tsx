import { router } from 'expo-router'
import { useState } from 'react'
import { Body, Button, Card, Chip, Empty, Heading, Input, Screen, Wrap } from '../../components/ui'
import { request } from '../../lib/api'
import { useSession } from '../../lib/session'
import type { Customer } from '../../lib/types'

const DIETS = ['Vegetarian', 'Vegan', 'Gluten free', 'Nut free', 'Halal', 'Jain']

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
    </Screen>
  )
}
