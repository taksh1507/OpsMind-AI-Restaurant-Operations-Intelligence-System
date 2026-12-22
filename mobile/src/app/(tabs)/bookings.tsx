import { useQuery } from '@tanstack/react-query'
import { router } from 'expo-router'
import { Pressable } from 'react-native'
import { Body, Button, Card, Empty, Failed, Heading, Loading, Screen } from '../../components/ui'
import { request } from '../../lib/api'
import { label, when } from '../../lib/format'
import { useSession } from '../../lib/session'
import type { Reservation } from '../../lib/types'

export default function Bookings() {
  const { customer } = useSession()
  const bookings = useQuery({ queryKey: ['reservations'], enabled: !!customer, refetchInterval: 15000, queryFn: () => request<Reservation[]>('/app/reservations') })

  if (!customer) {
    return <Screen><Empty title="Sign in to see your bookings" hint="Reserve a table and manage it here." /><Button title="Sign in" tone="lime" onPress={() => router.push('/auth')} /></Screen>
  }
  return (
    <Screen refreshing={bookings.isRefetching} onRefresh={bookings.refetch}>
      {bookings.isPending ? <Loading /> : bookings.error && !bookings.data ? <Failed error={bookings.error} retry={bookings.refetch} />
        : !bookings.data?.length ? <Empty title="No bookings yet" hint="Your table reservations will appear here." />
        : bookings.data.map((r) => (
          <Pressable key={r.id} accessibilityRole="button" onPress={() => router.push(`/reservation/${r.id}`)}>
            <Card>
              <Heading>{r.restaurant_name}</Heading>
              <Body>{when(r.starts_at)} · {r.guests} guests</Body>
              <Body muted>Ref {r.reference} · Table {r.table.code}</Body>
              <Body bold>{label(r.status)}</Body>
            </Card>
          </Pressable>
        ))}
    </Screen>
  )
}
