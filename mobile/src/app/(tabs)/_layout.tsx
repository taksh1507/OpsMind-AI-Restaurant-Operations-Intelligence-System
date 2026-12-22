import { Ionicons } from '@expo/vector-icons'
import { useQuery } from '@tanstack/react-query'
import { router } from 'expo-router'
import { Tabs } from 'expo-router/js-tabs'
import { Pressable, Text, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { request } from '../../lib/api'
import { useSession } from '../../lib/session'
import { colors } from '../../lib/theme'

const icon = (name: keyof typeof Ionicons.glyphMap) => function TabIcon({ focused }: { focused: boolean }) {
  return (
    <View style={{ width: 48, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center', backgroundColor: focused ? colors.lime : 'transparent' }}>
      <Ionicons name={name} size={20} color={focused ? colors.charcoal : '#C9CCC9'} />
    </View>
  )
}

function Bell() {
  const { customer } = useSession()
  const { data } = useQuery({
    queryKey: ['notifications'], enabled: !!customer, refetchInterval: 15000,
    queryFn: () => request<{ unread: number }>('/app/notifications'),
  })
  if (!customer) return null
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`Notifications, ${data?.unread ?? 0} unread`} onPress={() => router.push('/notifications')}
      style={{ width: 48, height: 48, alignItems: 'center', justifyContent: 'center', marginRight: 8 }}>
      <Ionicons name="notifications-outline" size={24} color={colors.text} />
      {!!data?.unread && (
        <View style={{ position: 'absolute', top: 6, right: 4, minWidth: 18, borderRadius: 9, backgroundColor: colors.lime, alignItems: 'center' }}>
          <Text style={{ fontSize: 11, fontWeight: '800' }}>{data.unread}</Text>
        </View>
      )}
    </Pressable>
  )
}

export default function TabLayout() {
  const { bottom } = useSafeAreaInsets()
  return (
    <Tabs screenOptions={{
      headerStyle: { backgroundColor: colors.surface },
      headerTitleStyle: { fontWeight: '800', color: colors.text },
      headerRight: () => <Bell />,
      tabBarStyle: { backgroundColor: colors.charcoal, borderTopWidth: 0, height: 72 + bottom, paddingTop: 6, paddingBottom: bottom + 6 },
      tabBarItemStyle: { paddingVertical: 2 },
      tabBarActiveTintColor: colors.lime,
      tabBarInactiveTintColor: '#C9CCC9',
      tabBarLabelStyle: { fontWeight: '700', fontSize: 11, lineHeight: 16 },
    }}>
      <Tabs.Screen name="index" options={{ title: 'Restaurants', tabBarIcon: icon('restaurant-outline') }} />
      <Tabs.Screen name="orders" options={{ title: 'Orders', tabBarIcon: icon('bag-handle-outline') }} />
      <Tabs.Screen name="bookings" options={{ title: 'Bookings', tabBarIcon: icon('calendar-outline') }} />
      <Tabs.Screen name="profile" options={{ title: 'Profile', tabBarIcon: icon('person-outline') }} />
    </Tabs>
  )
}
