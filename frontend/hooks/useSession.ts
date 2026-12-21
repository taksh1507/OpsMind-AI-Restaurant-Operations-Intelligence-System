'use client'
import useSWR from 'swr'
import { analyticsFetcher } from '@/lib/analytics-api'
import type { UserRole } from '@/hooks/useUserRole'

interface MeResponse {
  user: { id: number; email: string; role: UserRole; must_change_password: boolean }
  tenant: { id: number; name?: string | null }
}

/** Current user and restaurant, from GET /auth/me (works for every role). */
export function useSession() {
  const { data, error, isLoading } = useSWR<MeResponse>('/auth/me', analyticsFetcher, {
    revalidateOnFocus: false,
  })
  return {
    email: data?.user.email ?? null,
    role: data?.user.role ?? null,
    restaurantName: data?.tenant.name ?? null,
    isLoading,
    isError: !!error,
  }
}
