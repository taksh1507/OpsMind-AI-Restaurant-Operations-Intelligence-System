import { useQuery } from '@tanstack/react-query'
import { router } from 'expo-router'
import { Pressable } from 'react-native'
import { Body, Button, Card, Empty, Failed, Heading, Loading, Row, Screen } from '../../components/ui'
import { request } from '../../lib/api'
import { label, money, when } from '../../lib/format'
import { useSession } from '../../lib/session'
import type { Order } from '../../lib/types'

export default function Orders() {
  const { customer } = useSession()
  const orders = useQuery({ queryKey: ['orders'], enabled: !!customer, refetchInterval: 10000, queryFn: () => request<Order[]>('/app/orders') })

  if (!customer) {
    return <Screen><Empty title="Sign in to see your orders" hint="Your orders and pickup codes are private to your account." /><Button title="Sign in" tone="lime" onPress={() => router.push('/auth')} /></Screen>
  }
  return (
    <Screen refreshing={orders.isRefetching} onRefresh={orders.refetch}>
      {orders.isPending ? <Loading /> : orders.error && !orders.data ? <Failed error={orders.error} retry={orders.refetch} />
        : !orders.data?.length ? <Empty title="No orders yet" hint="Pick a restaurant to place your first order." />
        : orders.data.map((o) => (
          <Pressable key={o.id} accessibilityRole="button" onPress={() => router.push(`/order/${o.id}`)}>
            <Card>
              <Heading>{o.restaurant_name}</Heading>
              <Row left={`${o.number} · ${o.order_type === 'takeaway' ? 'Takeaway' : 'Dine-in'}`} right={money(o.total)} />
              <Body muted>{when(o.scheduled_for)}</Body>
              <Body bold>{o.state === 'pending_payment' ? 'Awaiting payment' : label(o.status)}</Body>
            </Card>
          </Pressable>
        ))}
    </Screen>
  )
}
