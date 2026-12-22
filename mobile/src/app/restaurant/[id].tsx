import { useQuery } from '@tanstack/react-query'
import { router, Stack, useLocalSearchParams } from 'expo-router'
import { useState } from 'react'
import { Image, View } from 'react-native'
import { Body, Button, Card, Chip, Failed, Heading, Input, Loading, Row, Screen, Title, Wrap } from '../../components/ui'
import { mediaUrl, request } from '../../lib/api'
import { useCart } from '../../lib/cart'
import { money } from '../../lib/format'
import { radius } from '../../lib/theme'
import type { Menu, MenuItem, Restaurant } from '../../lib/types'

const clock = (m: number) => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`

function Item({ item, restaurantId }: { item: MenuItem; restaurantId: number }) {
  const cart = useCart()
  const [open, setOpen] = useState(false)
  const [quantity, setQuantity] = useState(1)
  const [chosen, setChosen] = useState<number[]>([])
  const [instructions, setInstructions] = useState('')

  function toggle(id: number) {
    const option = item.options.find((o) => o.id === id)!
    setChosen((current) => {
      if (current.includes(id)) return current.filter((x) => x !== id)
      const rivals = option.single_choice ? item.options.filter((o) => o.group === option.group).map((o) => o.id) : []
      return [...current.filter((x) => !rivals.includes(x)), id]
    })
  }
  function add() {
    cart.add(restaurantId, { item, quantity, optionIds: chosen, instructions: instructions.trim() })
    setOpen(false); setQuantity(1); setChosen([]); setInstructions('')
  }

  return (
    <Card>
      {item.image_url && <Image accessibilityLabel={item.name} source={{ uri: mediaUrl(item.image_url)! }} style={{ height: 150, borderRadius: radius.md }} />}
      <Row left={item.name} right={money(item.price)} bold />
      {!!item.description && <Body muted>{item.description}</Body>}
      <Body muted>{[...item.dietary, `about ${item.prep_minutes} min`].join(' · ')}</Body>
      {!item.available ? <Body alert>Unavailable right now</Body> : !open ? <Button title="Add" tone="plain" onPress={() => setOpen(true)} /> : (
        <>
          {[...new Set(item.options.map((o) => o.group))].map((group) => (
            <View key={group} style={{ gap: 6 }}>
              <Body bold>{group}</Body>
              <Wrap>
                {item.options.filter((o) => o.group === group).map((o) => (
                  <Chip key={o.id} title={Number(o.price) ? `${o.name} +${money(o.price)}` : o.name} selected={chosen.includes(o.id)} onPress={() => toggle(o.id)} />
                ))}
              </Wrap>
            </View>
          ))}
          <Input label="Special instructions" value={instructions} onChangeText={setInstructions} maxLength={200} />
          <Wrap>
            <Chip title="−" onPress={() => setQuantity(Math.max(1, quantity - 1))} />
            <Chip title={`Quantity ${quantity}`} onPress={() => {}} />
            <Chip title="+" onPress={() => setQuantity(Math.min(50, quantity + 1))} />
          </Wrap>
          <Button title="Add to order" tone="lime" onPress={add} />
        </>
      )}
    </Card>
  )
}

export default function RestaurantScreen() {
  const id = Number(useLocalSearchParams<{ id: string }>().id)
  const cart = useCart()
  const details = useQuery({ queryKey: ['restaurant', id], queryFn: () => request<Restaurant>(`/app/restaurants/${id}`) })
  const menu = useQuery({ queryKey: ['menu', id], queryFn: () => request<Menu>(`/app/restaurants/${id}/menu`), refetchInterval: 30000 })

  if (details.error) return <Screen><Failed error={details.error} retry={details.refetch} /></Screen>
  if (!details.data) return <Screen><Loading /></Screen>
  const r = details.data
  const mine = cart.restaurantId === id && cart.count > 0

  return (
    <Screen footer={mine ? <Button title={`Review order · ${cart.count} items · about ${money(cart.estimate)}`} tone="lime" onPress={() => router.push(`/checkout/${id}`)} /> : undefined}>
      <Stack.Screen options={{ title: r.name }} />
      {r.image_url && <Image accessibilityLabel={r.name} source={{ uri: mediaUrl(r.image_url)! }} style={{ height: 190, borderRadius: radius.lg }} />}
      <Title>{r.name}</Title>
      <Body muted>{[r.cuisine, r.address, r.city].filter(Boolean).join(' · ')}</Body>
      {!!r.description && <Body>{r.description}</Body>}
      <Body bold>{r.open_now ? 'Open now' : 'Closed now'}{r.today_hours.length ? ` · Today ${r.today_hours.map((h) => `${clock(h.open_minute)}–${clock(h.close_minute)}`).join(', ')}` : ''}</Body>
      {r.rating && <Body muted>★ {r.rating.average} from {r.rating.count} ratings</Body>}
      {r.methods.reservation && <Button title={Number(r.reservation_fee) ? `Book a table · ${money(r.reservation_fee)} charge` : 'Book a table'} onPress={() => router.push(`/checkout/${id}?kind=reservation`)} />}
      {menu.error ? <Failed error={menu.error} retry={menu.refetch} /> : !menu.data ? <Loading /> : menu.data.categories.map((c) => (
        <View key={c.id} style={{ gap: 12 }}>
          <Heading>{c.name}</Heading>
          {c.items.map((item) => <Item key={item.id} item={item} restaurantId={id} />)}
        </View>
      ))}
    </Screen>
  )
}
