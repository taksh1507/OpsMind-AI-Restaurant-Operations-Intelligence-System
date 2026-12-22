'use client'
import useSWR from 'swr'
import { ShoppingBag, UtensilsCrossed } from 'lucide-react'
import apiClient from '@/lib/api-client'
import { formatRupee } from '@/lib/format-utils'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { RestaurantCard } from '@/components/dashboard/RestaurantCard'

interface MenuItem { id: number; name: string; price: string | number; is_available: boolean }
interface Order { id: number; timestamp: string; total_amount: string; tax_amount: string; payment_method: string; sale_items: unknown[] }

const get = (url: string) => apiClient.get(url).then((r) => r.data)
const opts = { revalidateOnFocus: false, shouldRetryOnError: false } as const

/** What staff can see: the menu they sell and the latest orders. No revenue, profit or analytics. */
export function StaffHome() {
  const menu = useSWR<MenuItem[]>('/menu-items', get, opts)
  const orders = useSWR<Order[]>('/sales?limit=8', get, { ...opts, refreshInterval: 60_000 })
  const items = (menu.data ?? []).filter((i) => i.is_available)
  const recent = [...(orders.data ?? [])].sort((a, b) => +new Date(b.timestamp) - +new Date(a.timestamp)).slice(0, 8)

  return (
    <div className="space-y-5">
      <div className="max-w-md"><RestaurantCard /></div>
      <div className="grid gap-5 lg:grid-cols-2">
        <section className="card space-y-3 p-5">
          <h2 className="flex items-center gap-2 text-xl font-extrabold"><UtensilsCrossed size={20} aria-hidden />Menu today</h2>
          {menu.error ? <ErrorState message="Unable to load the menu." onRetry={() => menu.mutate()} />
            : menu.isLoading ? <div className="skeleton h-40" />
            : !items.length ? <EmptyState title="No menu items yet">Ask your manager to add dishes to the menu.</EmptyState>
            : <ul className="divide-y divide-line">{items.map((i) => (
                <li key={i.id} className="flex items-center justify-between py-2"><span className="font-semibold">{i.name}</span><span className="font-data">{formatRupee(Number(i.price))}</span></li>))}</ul>}
        </section>
        <section className="card space-y-3 p-5">
          <h2 className="flex items-center gap-2 text-xl font-extrabold"><ShoppingBag size={20} aria-hidden />Recent orders</h2>
          {orders.error ? <ErrorState message="Unable to load orders." onRetry={() => orders.mutate()} />
            : orders.isLoading ? <div className="skeleton h-40" />
            : !recent.length ? <EmptyState title="No orders yet">Orders will appear here as they are recorded.</EmptyState>
            : <ul className="divide-y divide-line">{recent.map((o) => (
                <li key={o.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span><span className="font-semibold">{new Date(o.timestamp).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}</span>
                    <span className="text-muted"> · {o.sale_items.length} item{o.sale_items.length === 1 ? '' : 's'} · {o.payment_method.replace('_', ' ')}</span></span>
                  <span className="font-data font-bold">{formatRupee(Number(o.total_amount) + Number(o.tax_amount))}</span>
                </li>))}</ul>}
        </section>
      </div>
    </div>
  )
}
