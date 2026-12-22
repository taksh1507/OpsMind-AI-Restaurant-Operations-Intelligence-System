import { useQuery } from '@tanstack/react-query'
import { useLocalSearchParams } from 'expo-router'
import { CancelButton, PaymentCard } from '../../components/booking'
import { Body, Card, Failed, Heading, Loading, Row, Screen, Title } from '../../components/ui'
import { request } from '../../lib/api'
import { label, when } from '../../lib/format'
import type { Reservation } from '../../lib/types'

export default function ReservationScreen() {
  const id = Number(useLocalSearchParams<{ id: string }>().id)
  const query = useQuery({ queryKey: ['reservation', id], refetchInterval: 8000, queryFn: () => request<Reservation>(`/app/reservations/${id}`) })
  const r = query.data
  if (!r) return <Screen>{query.error ? <Failed error={query.error} retry={query.refetch} /> : <Loading />}</Screen>

  return (
    <Screen refreshing={query.isRefetching} onRefresh={query.refetch}>
      <Card>
        <Body muted>Booking reference</Body>
        <Title>{r.reference}</Title>
        <Heading>{r.restaurant_name}</Heading>
        <Row left="Status" right={label(r.status)} bold />
        <Row left="When" right={when(r.starts_at)} />
        <Row left="Guests" right={r.guests} />
        <Row left="Table" right={`${r.table.code} · ${r.table.section}`} />
        {!!r.cancel_reason && <Body muted>{r.cancel_reason}</Body>}
        {(r.state === 'confirmed') && <Body muted>Show this reference when you arrive.</Body>}
      </Card>
      {r.payment && r.payment.status !== 'not_required' && <PaymentCard payment={r.payment} />}
      {(r.state === 'confirmed' || r.state === 'pending_payment') && <CancelButton path={`/app/reservations/${r.id}/cancel`} onDone={() => query.refetch()} />}
    </Screen>
  )
}
