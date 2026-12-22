import { useQuery } from '@tanstack/react-query'
import { router, useLocalSearchParams } from 'expo-router'
import { useState } from 'react'
import { Text, View } from 'react-native'
import { CancelButton, PaymentCard } from '../../components/booking'
import { Body, Button, Card, Chip, Failed, Heading, Input, Loading, Row, Screen, Wrap } from '../../components/ui'
import { request } from '../../lib/api'
import { label, money, time, when } from '../../lib/format'
import { colors } from '../../lib/theme'
import type { Order } from '../../lib/types'

const STAGES = ['pending_payment', 'confirmed', 'scheduled', 'preparing', 'ready', 'completed']

function Progress({ order }: { order: Order }) {
  const takeaway = order.order_type === 'takeaway'
  const names = ['Payment successful', 'Order confirmed', 'Preparation scheduled', 'Preparing', takeaway ? 'Ready for pickup' : 'Ready to serve', takeaway ? 'Picked up' : 'Served']
  // "confirmed" without a wait means preparation is due, so the schedule step is done.
  const reached = order.status === 'pending_payment' ? -1 : order.status === 'scheduled' ? 2 : order.status === 'confirmed' ? 2 : STAGES.indexOf(order.status)
  return (
    <Card>
      {names.map((name, i) => (
        <View key={name} accessibilityLabel={`${name}: ${i <= reached ? 'done' : 'not yet'}`} style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
          <View style={{ width: 22, height: 22, borderRadius: 11, alignItems: 'center', justifyContent: 'center', backgroundColor: i <= reached ? colors.lime : colors.surface2 }}>
            <Text style={{ fontSize: 12, fontWeight: '800' }}>{i <= reached ? '✓' : ''}</Text>
          </View>
          <Body bold={i === reached} muted={i > reached}>{name}</Body>
        </View>
      ))}
    </Card>
  )
}

function PickupCode({ orderId }: { orderId: number }) {
  // Never cached to disk, and refetched so a replaced code appears quickly.
  const code = useQuery({
    queryKey: ['pickup-code', orderId], refetchInterval: 4000, gcTime: 0,
    queryFn: () => request<{ code: string; expires_at: string }>(`/app/orders/${orderId}/pickup-code`),
  })
  if (code.error) return <Failed error={code.error} retry={code.refetch} />
  if (!code.data) return <Loading />
  return (
    <Card dark>
      <Text style={{ color: colors.white, fontWeight: '700', textAlign: 'center' }}>Your pickup code</Text>
      <Text accessibilityLabel={`Pickup code ${code.data.code.split('').join(' ')}`} style={{ color: colors.lime, fontSize: 44, fontWeight: '800', letterSpacing: 8, textAlign: 'center' }}>{code.data.code}</Text>
      <Text style={{ color: '#C9CCC9', textAlign: 'center' }}>Tell this to the counter only when collecting. Valid until {time(code.data.expires_at)}.</Text>
    </Card>
  )
}

function Rating({ orderId }: { orderId: number }) {
  const [stars, setStars] = useState(0)
  const [comment, setComment] = useState('')
  const [message, setMessage] = useState('')
  async function send() {
    try {
      await request(`/app/orders/${orderId}/rating`, 'POST', { rating: stars, comment: comment.trim() })
      setMessage('Thank you for your feedback.')
    } catch (error) {
      setMessage((error as Error).message)
    }
  }
  return (
    <Card>
      <Heading>How was it?</Heading>
      <Wrap>{[1, 2, 3, 4, 5].map((n) => <Chip key={n} title={`${n} ★`} selected={stars === n} onPress={() => setStars(n)} />)}</Wrap>
      <Input label="Your review" value={comment} onChangeText={setComment} maxLength={1000} multiline />
      {!!message && <Body bold>{message}</Body>}
      <Button title="Send review" disabled={!stars || !comment.trim()} onPress={send} />
    </Card>
  )
}

export default function OrderScreen() {
  const id = Number(useLocalSearchParams<{ id: string }>().id)
  const query = useQuery({ queryKey: ['order', id], refetchInterval: 4000, queryFn: () => request<Order>(`/app/orders/${id}`) })
  const order = query.data
  if (!order) return <Screen>{query.error ? <Failed error={query.error} retry={query.refetch} /> : <Loading />}</Screen>
  const active = !['completed', 'cancelled', 'expired', 'pending_payment'].includes(order.state)

  return (
    <Screen refreshing={query.isRefetching} onRefresh={query.refetch}>
      {query.error && <Body alert>Offline. Showing the last update; retrying.</Body>}
      <Card>
        <Heading>{order.restaurant_name}</Heading>
        <Body bold>Order {order.number} · {order.order_type === 'takeaway' ? 'Takeaway' : 'Dine-in'}</Body>
        <Body muted>{order.order_type === 'takeaway' ? 'Pickup' : 'Arrival'} {when(order.scheduled_for)}</Body>
        {active && order.state !== 'ready' && (
          <Body>Estimated ready {time(order.estimated_ready_at)}{order.remaining_minutes !== null ? ` · about ${order.remaining_minutes} min left` : ''}</Body>
        )}
        {order.delayed && <Body alert>Running late. The estimate has been updated.</Body>}
        {(order.state === 'cancelled' || order.state === 'expired') && <Body alert>{label(order.state)}{order.cancel_reason ? `: ${order.cancel_reason}` : ''}</Body>}
      </Card>
      {order.state === 'ready' && order.order_type === 'takeaway' && <PickupCode orderId={order.id} />}
      {!['cancelled', 'expired'].includes(order.state) && <Progress order={order} />}
      {order.payment && <PaymentCard payment={order.payment} />}
      <Card>
        <Heading>Items</Heading>
        {order.items.map((i, k) => <Row key={k} left={`${i.quantity} × ${i.name}${i.options.length ? ` (${i.options.join(', ')})` : ''}`} right={money(Number(i.unit_price) * i.quantity)} />)}
        <Row left="Taxes" right={money(order.tax)} />
        <Row left="Fees" right={money(order.fees)} />
        <Row left="Total" right={money(order.total)} bold />
      </Card>
      {order.reservation_id && <Button title="View table booking" tone="plain" onPress={() => router.push(`/reservation/${order.reservation_id}`)} />}
      {['pending_payment', 'confirmed', 'preparing'].includes(order.state) && <CancelButton title="Cancel order" path={`/app/orders/${order.id}/cancel`} onDone={() => query.refetch()} />}
      {order.state === 'completed' && <Rating orderId={order.id} />}
    </Screen>
  )
}
