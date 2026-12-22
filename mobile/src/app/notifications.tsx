import { useQuery, useQueryClient } from '@tanstack/react-query'
import { router } from 'expo-router'
import { useEffect } from 'react'
import { Pressable } from 'react-native'
import { Body, Card, Empty, Failed, Heading, Loading, Screen } from '../components/ui'
import { request } from '../lib/api'
import { when } from '../lib/format'
import type { Notice } from '../lib/types'

export default function Notifications() {
  const queries = useQueryClient()
  const list = useQuery({ queryKey: ['notifications'], refetchInterval: 10000, queryFn: () => request<{ unread: number; items: Notice[] }>('/app/notifications') })
  const unread = list.data?.unread

  useEffect(() => {
    if (unread) request('/app/notifications/read', 'POST').then(() => queries.invalidateQueries({ queryKey: ['notifications'] })).catch(() => {})
  }, [unread, queries])

  return (
    <Screen refreshing={list.isRefetching} onRefresh={list.refetch}>
      {list.error && !list.data ? <Failed error={list.error} retry={list.refetch} /> : !list.data ? <Loading />
        : !list.data.items.length ? <Empty title="Nothing yet" hint="Updates about your bookings and orders appear here." />
        : list.data.items.map((n) => (
          <Pressable key={n.id} accessibilityRole="button" onPress={() => {
            if (n.data.order_id) router.push(`/order/${n.data.order_id}`)
            else if (n.data.reservation_id) router.push(`/reservation/${n.data.reservation_id}`)
          }}>
            <Card>
              <Heading>{n.title}</Heading>
              <Body>{n.body}</Body>
              <Body muted>{when(n.created_at.endsWith('Z') || n.created_at.includes('+') ? n.created_at : `${n.created_at}Z`)}</Body>
            </Card>
          </Pressable>
        ))}
    </Screen>
  )
}
