import { focusManager, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Stack } from 'expo-router'
import { StatusBar } from 'expo-status-bar'
import { AppState, Platform } from 'react-native'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { CartProvider } from '../lib/cart'
import { SessionProvider } from '../lib/session'
import { colors } from '../lib/theme'

const queries = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 5000 } } })

// Pause polling in the background and refetch on return, e.g. from the payment page.
if (Platform.OS !== 'web') AppState.addEventListener('change', (state) => focusManager.setFocused(state === 'active'))

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <QueryClientProvider client={queries}>
        <SessionProvider>
          <CartProvider>
            <StatusBar style="dark" />
            <Stack screenOptions={{ headerStyle: { backgroundColor: colors.surface }, headerTintColor: colors.text, headerTitleStyle: { fontWeight: '800' } }}>
              <Stack.Screen name="(tabs)" options={{ headerShown: false, title: 'Back' }} />
              <Stack.Screen name="auth" options={{ title: 'Your account' }} />
              <Stack.Screen name="restaurant/[id]" options={{ title: 'Restaurant' }} />
              <Stack.Screen name="checkout/[id]" options={{ title: 'Checkout' }} />
              <Stack.Screen name="order/[id]" options={{ title: 'Track order' }} />
              <Stack.Screen name="reservation/[id]" options={{ title: 'Booking' }} />
              <Stack.Screen name="notifications" options={{ title: 'Notifications' }} />
            </Stack>
          </CartProvider>
        </SessionProvider>
      </QueryClientProvider>
    </SafeAreaProvider>
  )
}
