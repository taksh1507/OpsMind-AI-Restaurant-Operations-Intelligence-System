'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { ChefHat, Clock, ShoppingBag, UtensilsCrossed } from 'lucide-react'
import { useUserRole } from '@/hooks/useUserRole'
import { showToast } from '@/hooks/useWebSocket'
import { extractApiError } from '@/lib/menu-api'
import { fetchBoard, handOver, moveOrder, type BoardOrder, type OrderStatus } from '@/lib/orders-api'
import { EmptyState, ErrorState } from '@/components/ui/States'

const COLUMNS: { status: OrderStatus; title: string }[] = [
  { status: 'new', title: 'New' }, { status: 'preparing', title: 'Preparing' }, { status: 'ready', title: 'Ready' },
]

function minutesAgo(iso: string) {
  return Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
}

function OrderCard({ order, canCook, onChange }: { order: BoardOrder; canCook: boolean; onChange: () => void }) {
  const [busy, setBusy] = useState(false)
  const [otp, setOtp] = useState('')
  const mins = minutesAgo(order.placed_at)

  async function run(action: () => Promise<unknown>, ok?: string) {
    setBusy(true)
    try { await action(); if (ok) showToast(ok, 'success'); setOtp(''); onChange() }
    catch (e) { showToast(extractApiError(e) ?? 'Could not update the order', 'error') }
    finally { setBusy(false) }
  }

  return (
    <li className="space-y-3 rounded-2xl border border-line bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-data text-2xl font-extrabold leading-none">{order.token}</p>
          {order.customer_name && <p className="mt-1 text-sm font-semibold">{order.customer_name}</p>}
        </div>
        <span className={`rounded-full px-2.5 py-1 text-xs font-bold ${order.order_type === 'takeaway' ? 'bg-lime text-charcoal' : 'bg-charcoal text-white'}`}>
          {order.order_type === 'takeaway' ? 'Takeaway' : `Table ${order.table_number}`}
        </span>
      </div>
      <ul className="space-y-1 text-sm">{order.items.map((i, k) => (
        <li key={k} className="flex gap-2"><span className="w-8 font-data font-extrabold">{i.quantity}×</span><span>{i.name}</span></li>))}</ul>
      <p className={`flex items-center gap-1 text-xs ${mins >= 20 ? 'font-bold text-alert' : 'text-muted'}`}><Clock size={12} aria-hidden />{mins} min ago</p>

      {order.status === 'new' && canCook && <button disabled={busy} onClick={() => run(() => moveOrder(order.id, 'preparing'))} className="w-full rounded-full bg-charcoal py-2 text-sm font-bold text-white disabled:opacity-50">Start preparing</button>}
      {order.status === 'preparing' && canCook && <button disabled={busy} onClick={() => run(() => moveOrder(order.id, 'ready'))} className="w-full rounded-full bg-accent py-2 text-sm font-bold text-charcoal disabled:opacity-50">Mark ready</button>}
      {order.status === 'ready' && order.order_type === 'dine_in' && (
        <button disabled={busy} onClick={() => run(() => handOver(order.id), 'Marked as served')} className="w-full rounded-full bg-accent py-2 text-sm font-bold text-charcoal disabled:opacity-50">Mark served</button>
      )}
      {order.status === 'ready' && order.order_type === 'takeaway' && (
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run(() => handOver(order.id, otp), 'Order handed over') }}>
          <input value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 4))} inputMode="numeric" autoComplete="one-time-code" placeholder="Customer OTP" aria-label={`OTP for ${order.token}`}
            className="min-w-0 flex-1 rounded-xl border border-line bg-background px-3 py-2 font-data text-lg tracking-widest" />
          <button disabled={busy || otp.length !== 4} className="rounded-full bg-accent px-4 text-sm font-bold text-charcoal disabled:opacity-50">Hand over</button>
        </form>
      )}
      {order.status !== 'ready' && !canCook && <p className="text-xs text-muted">Waiting for the kitchen.</p>}
    </li>
  )
}

export default function KitchenPage() {
  const { role } = useUserRole()
  const canCook = role === 'chef' || role === 'manager' || role === 'owner'
  const { data, error, isLoading, mutate } = useSWR('kitchen-board', fetchBoard, { refreshInterval: 5000, revalidateOnFocus: true })

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <span className="flex size-11 items-center justify-center rounded-full bg-charcoal text-lime"><ChefHat size={22} aria-hidden /></span>
        <div><h1 className="text-3xl font-extrabold">Kitchen</h1><p className="text-muted">Live orders. Updates every few seconds.</p></div>
      </div>
      {error ? <ErrorState message="Unable to load orders." onRetry={() => mutate()} />
        : isLoading ? <div className="skeleton h-64" />
        : !data?.length ? <EmptyState title="No open orders">New orders appear here as soon as they are taken.</EmptyState>
        : (
          <div className="grid gap-4 lg:grid-cols-3">
            {COLUMNS.map((col) => {
              const orders = data.filter((o) => o.status === col.status)
              return (
                <section key={col.status} aria-label={col.title} className="space-y-3">
                  <h2 className="flex items-center justify-between text-sm font-bold uppercase tracking-wide text-muted">
                    <span className="flex items-center gap-2">{col.status === 'ready' ? <ShoppingBag size={14} aria-hidden /> : <UtensilsCrossed size={14} aria-hidden />}{col.title}</span>
                    <span className="rounded-full bg-surface-2 px-2 py-0.5 text-foreground">{orders.length}</span>
                  </h2>
                  <ul className="space-y-3">{orders.map((o) => <OrderCard key={o.id} order={o} canCook={canCook} onChange={() => mutate()} />)}</ul>
                </section>
              )
            })}
          </div>
        )}
    </div>
  )
}
