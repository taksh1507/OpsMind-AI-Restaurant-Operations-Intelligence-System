import { useQuery } from '@tanstack/react-query'
import { router } from 'expo-router'
import { useState } from 'react'
import { Image, Pressable, View } from 'react-native'
import { Body, Card, Chip, ChipRow, Empty, Failed, Heading, Input, Loading, Screen, Title } from '../../components/ui'
import { mediaUrl, request } from '../../lib/api'
import { colors, radius } from '../../lib/theme'
import type { Method, Restaurant } from '../../lib/types'

const FILTERS: [Method | '', string][] = [['', 'All'], ['takeaway', 'Takeaway'], ['dine_in', 'Order ahead'], ['reservation', 'Book a table']]

export default function Restaurants() {
  const [search, setSearch] = useState('')
  const [method, setMethod] = useState<Method | ''>('')
  const list = useQuery({
    queryKey: ['restaurants', search, method],
    queryFn: () => request<Restaurant[]>(`/app/restaurants?q=${encodeURIComponent(search)}${method ? `&method=${method}` : ''}`),
  })

  return (
    <Screen refreshing={list.isRefetching} onRefresh={list.refetch}>
      <Title>Find your table</Title>
      <Input label="Search by name, cuisine or city" value={search} onChangeText={setSearch} autoCorrect={false} />
      <ChipRow>{FILTERS.map(([value, title]) => <Chip key={value} title={title} selected={method === value} onPress={() => setMethod(value)} />)}</ChipRow>
      {list.isPending ? <Loading /> : list.error ? <Failed error={list.error} retry={list.refetch} />
        : !list.data.length ? <Empty title="No restaurants found" hint="Try a different search or filter." />
        : list.data.map((r) => (
          <Pressable key={r.id} accessibilityRole="button" accessibilityLabel={`${r.name}, ${r.cuisine}, ${r.open_now ? 'open now' : 'closed'}`} onPress={() => router.push(`/restaurant/${r.id}`)}>
            <Card>
              {r.image_url
                ? <Image source={{ uri: mediaUrl(r.image_url)! }} style={{ height: 160, borderRadius: radius.md }} />
                : <View style={{ height: 96, borderRadius: radius.md, backgroundColor: colors.charcoal }} />}
              <Heading>{r.name}</Heading>
              <Body muted>{[r.cuisine, r.city, r.rating ? `★ ${r.rating.average} (${r.rating.count})` : null].filter(Boolean).join(' · ')}</Body>
              <Body bold>{r.open_now ? 'Open now' : 'Closed now'}</Body>
            </Card>
          </Pressable>
        ))}
    </Screen>
  )
}
