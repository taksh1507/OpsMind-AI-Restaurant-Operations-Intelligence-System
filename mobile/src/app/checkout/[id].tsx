import { useQuery, useQueryClient } from '@tanstack/react-query'
import { router, useLocalSearchParams } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { useMemo, useState } from 'react'
import { Body, Button, Card, Chip, ChipRow, Empty, Failed, Heading, Input, Loading, Row, Screen, Wrap } from '../../components/ui'
import { request } from '../../lib/api'
import { useCart } from '../../lib/cart'
import { money, time, uniqueKey, upcomingDays, when } from '../../lib/format'
import { useSession } from '../../lib/session'
import type { Method, Order, Payment, Quote, Reservation, Restaurant, Slot } from '../../lib/types'

const LABELS: Record<Method, string> = { takeaway: 'Takeaway', dine_in: 'Order ahead (dine in)', reservation: 'Table only' }

export default function Checkout() {
  const params = useLocalSearchParams<{ id: string; kind?: Method }>()
  const id = Number(params.id)
  const { customer } = useSession()
  const cart = useCart()
  const queries = useQueryClient()
  const details = useQuery({ queryKey: ['restaurant', id], queryFn: () => request<Restaurant>(`/app/restaurants/${id}`) })
  const [choice, setChoice] = useState<Method | null>(params.kind ?? null)
  const [day, setDay] = useState('')
  const [at, setAt] = useState<string | null>(null) // null = as soon as possible (takeaway)
  const [guests, setGuests] = useState(2)
  const [section, setSection] = useState<string | null>(null)
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')

  const r = details.data
  const lines = cart.restaurantId === id ? cart.lines : []
  const methods = r ? (['takeaway', 'dine_in', 'reservation'] as Method[]).filter((m) => r.methods[m] && (m === 'reservation' ? true : lines.length > 0)) : []
  const kind: Method | undefined = choice && methods.includes(choice) ? choice : methods[0]
  const days = r ? upcomingDays(Math.min(r.max_advance_days ?? 14, 14), r.timezone) : []
  const date = day || days[0]?.value

  const slots = useQuery({
    queryKey: ['slots', id, date, guests], enabled: !!date && !!kind && kind !== 'takeaway', refetchInterval: 20000,
    queryFn: () => request<{ slots: Slot[] }>(`/app/restaurants/${id}/availability?day=${date}&guests=${guests}`),
  })
  const prep = Math.max(15, ...lines.map((l) => l.item.prep_minutes))
  const pickups = useQuery({
    queryKey: ['pickups', id, date, prep], enabled: !!date && kind === 'takeaway',
    queryFn: () => request<{ times: string[] }>(`/app/restaurants/${id}/pickup-times?day=${date}&prep_minutes=${prep}`),
  })

  const selection = {
    kind,
    items: kind === 'reservation' ? [] : lines.map((l) => ({ menu_item_id: l.item.id, quantity: l.quantity, option_ids: l.optionIds, instructions: l.instructions })),
    starts_at: at,
    guests: kind === 'takeaway' ? null : guests,
    section: kind === 'takeaway' ? null : section,
    notes,
  }
  const fingerprint = JSON.stringify(selection)
  // One key per distinct selection, so a double tap or retry cannot book twice.
  const key = useMemo(() => uniqueKey(), [fingerprint])
  const complete = !!kind && (kind === 'takeaway' || !!at)
  const quote = useQuery({
    queryKey: ['quote', id, fingerprint], enabled: !!customer && complete,
    queryFn: () => request<Quote>(`/app/restaurants/${id}/quote`, 'POST', { ...selection, idempotency_key: key }),
  })

  async function confirm() {
    setBusy(true)
    setFailure('')
    try {
      const result = await request<{ order: Order | null; reservation: Reservation | null; payment: Payment }>(
        `/app/restaurants/${id}/bookings`, 'POST', { ...selection, idempotency_key: key })
      if (result.order) cart.clear()
      if (result.payment.checkout_url) await WebBrowser.openBrowserAsync(result.payment.checkout_url)
      // The server decides whether it was paid; the next screen shows its answer.
      await request(`/app/payments/${result.payment.id}`).catch(() => {})
      await queries.invalidateQueries()
      router.replace(result.order ? `/order/${result.order.id}` : `/reservation/${result.reservation!.id}`)
    } catch (error) {
      setFailure((error as Error).message)
      void slots.refetch()
    } finally {
      setBusy(false)
    }
  }

  if (details.error) return <Screen><Failed error={details.error} retry={details.refetch} /></Screen>
  if (!r) return <Screen><Loading /></Screen>
  if (!customer) return <Screen><Empty title="Sign in to continue" hint="Your cart is kept." /><Button title="Sign in" tone="lime" onPress={() => router.push('/auth')} /></Screen>
  if (!kind) return <Screen><Empty title="Nothing to check out" hint="Add dishes from the menu first." /></Screen>

  const choose = (value: string | null) => { setAt(value); setSection(null); setFailure('') }
  const picked = slots.data?.slots.find((s) => s.starts_at === at)

  return (
    <Screen>
      <Heading>{r.name}</Heading>
      <ChipRow>{methods.map((m) => <Chip key={m} title={LABELS[m]} selected={kind === m} onPress={() => { setChoice(m); choose(null) }} />)}</ChipRow>

      {lines.length > 0 && kind !== 'reservation' && (
        <Card>
          <Heading>Your order</Heading>
          {lines.map((l) => (
            <Wrap key={l.key}>
              <Chip title="−" onPress={() => cart.setQuantity(l.key, l.quantity - 1)} />
              <Chip title={`${l.quantity} × ${l.item.name}`} onPress={() => {}} />
              <Chip title="+" onPress={() => cart.setQuantity(l.key, l.quantity + 1)} />
            </Wrap>
          ))}
        </Card>
      )}

      <Card>
        <Heading>{kind === 'takeaway' ? 'Pickup time' : 'Date, time and guests'}</Heading>
        {kind !== 'takeaway' && (
          <ChipRow>{[1, 2, 3, 4, 5, 6, 7, 8, 10, 12].map((n) => <Chip key={n} title={`${n}`} selected={guests === n} onPress={() => { setGuests(n); choose(null) }} />)}</ChipRow>
        )}
        <ChipRow>{days.map((d) => <Chip key={d.value} title={d.label} selected={date === d.value} onPress={() => { setDay(d.value); choose(null) }} />)}</ChipRow>
        {kind === 'takeaway' ? (
          <Wrap>
            <Chip title="As soon as possible" selected={at === null} onPress={() => choose(null)} />
            {pickups.data?.times.map((t) => <Chip key={t} title={time(t, r.timezone)} selected={at === t} onPress={() => choose(t)} />)}
            {pickups.isFetching && <Loading />}
            {pickups.data && !pickups.data.times.length && <Body muted>No scheduled pickup times left on this day.</Body>}
          </Wrap>
        ) : slots.error ? <Failed error={slots.error} retry={slots.refetch} /> : !slots.data ? <Loading /> : !slots.data.slots.length ? <Body muted>No times on this day.</Body> : (
          <Wrap>{slots.data.slots.map((s) => <Chip key={s.starts_at} title={time(s.starts_at, r.timezone)} disabled={!s.available} selected={at === s.starts_at} onPress={() => choose(s.starts_at)} />)}</Wrap>
        )}
        {kind !== 'takeaway' && picked && picked.sections.length > 1 && (
          <Wrap>
            <Chip title="Any section" selected={!section} onPress={() => setSection(null)} />
            {picked.sections.map((s) => <Chip key={s} title={s} selected={section === s} onPress={() => setSection(s)} />)}
          </Wrap>
        )}
        <Input label="Notes for the restaurant" value={notes} onChangeText={setNotes} maxLength={300} />
      </Card>

      {quote.error ? <Failed error={quote.error} retry={quote.refetch} /> : quote.data && (
        <Card>
          <Heading>Payment summary</Heading>
          {quote.data.items.map((i, k) => <Row key={k} left={`${i.quantity} × ${i.name}${i.options.length ? ` (${i.options.map((o) => o.name).join(', ')})` : ''}`} right={money(Number(i.unit_price) * i.quantity)} />)}
          {kind !== 'reservation' && <><Row left="Food subtotal" right={money(quote.data.subtotal)} /><Row left="Taxes" right={money(quote.data.tax)} /></>}
          {Number(quote.data.packaging_fee) > 0 && <Row left="Packaging fee" right={money(quote.data.packaging_fee)} />}
          {kind !== 'takeaway' && <Row left="Reservation charge" right={money(quote.data.reservation_fee)} />}
          <Row left="Discounts" right={money(quote.data.discount)} />
          <Row left="Total payable" right={money(quote.data.total)} bold />
          {at && <Body muted>{kind === 'takeaway' ? 'Pickup' : 'Arrival'}: {when(at, r.timezone)}</Body>}
          {quote.data.prep_minutes && <Body muted>Estimated preparation about {quote.data.prep_minutes} minutes. Times are estimates.</Body>}
          <Body bold>Cancellation and refunds</Body>
          <Body muted>{quote.data.cancellation_policy}</Body>
        </Card>
      )}
      {!!failure && <Body alert>{failure}</Body>}
      <Button title={quote.data && Number(quote.data.total) > 0 ? `Pay ${money(quote.data.total)} online` : 'Confirm booking'}
        tone="lime" busy={busy} disabled={!complete || !quote.data} onPress={confirm} />
      <Body muted>Online payment only. There is no cash on delivery or pay at pickup.</Body>
    </Screen>
  )
}
