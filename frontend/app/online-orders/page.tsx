'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { useUserRole } from '@/hooks/useUserRole'
import { showToast } from '@/hooks/useWebSocket'
import { api, clock, errorText, when, type DeskOrder, type VerifyResult } from '@/lib/restaurant-api'
import { Button, Header, Tabs, inputClass, useAction } from '@/components/restaurant/ui'
import { Modal } from '@/components/ui/Modal'
import { EmptyState, ErrorState } from '@/components/ui/States'

type View = 'active' | 'completed' | 'cancelled' | 'all'
const COLUMNS = [['confirmed', 'Paid & scheduled'], ['preparing', 'Preparing'], ['ready', 'Ready']] as const

function VerifyPickup({ order, onClose }: { order: DeskOrder; onClose: () => void }) {
  const [code, setCode] = useState('')
  const [result, setResult] = useState<VerifyResult | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      const outcome = await api.verifyPickup(order.id, code)
      setResult(outcome)
      setCode('')
      if (outcome.verified) { showToast(`Order ${order.number} handed over`, 'success'); onClose() }
    } catch (error) { showToast(errorText(error), 'error') }
    finally { setBusy(false) }
  }

  return (
    <Modal open title={`Verify pickup · ${order.number}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <p className="text-sm text-muted">Ask {order.customer_name} for the 6-digit code shown in their app.</p>
        <input autoFocus value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
          inputMode="numeric" autoComplete="off" aria-label="Pickup code"
          className={`${inputClass} text-center font-data text-2xl tracking-[0.4em]`} />
        {result && !result.verified && <p role="alert" className="text-sm font-semibold text-alert">{result.detail}</p>}
        <Button tone="lime" type="submit" disabled={busy || code.length !== 6 || result?.locked} className="w-full">Verify and hand over</Button>
      </form>
    </Modal>
  )
}

function OrderCard({ order, role, refresh }: { order: DeskOrder; role: string | null; refresh: () => unknown }) {
  const { busy, run } = useAction(refresh)
  const [verifying, setVerifying] = useState(false)
  const kitchen = role !== 'staff'
  const front = role !== 'chef'
  const manager = role === 'owner' || role === 'manager'
  const act = (action: string, ok: string, reason = '') => run(() => api.orderAction(order.id, action, reason), ok)

  function cancel(action: 'cancel' | 'not_collected') {
    const reason = window.prompt(action === 'cancel' ? 'Reason for cancelling (the customer is refunded in full):' : 'Note for this uncollected order:')
    if (reason) act(action, 'Order closed', reason)
  }
  function delay() {
    const minutes = Number(window.prompt('Delay by how many minutes?', '10'))
    if (minutes >= 1) run(() => api.delayOrder(order.id, Math.round(minutes)), 'Customer notified of the delay')
  }
  function recover() {
    const reason = window.prompt('Why are you unlocking pickup verification? This is recorded in the audit log.')
    if (reason) run(() => api.recoverPickup(order.id, reason), 'A new code was sent to the customer')
  }

  return (
    <li className="space-y-3 rounded-2xl border border-line bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-data text-xl font-extrabold">{order.number}</p>
          <p className="text-sm font-semibold">{order.customer_name}</p>
        </div>
        <span className={`rounded-full px-2.5 py-1 text-xs font-bold ${order.order_type === 'takeaway' ? 'bg-lime text-charcoal' : 'bg-charcoal text-white'}`}>
          {order.order_type === 'takeaway' ? 'Takeaway' : 'Dine-in'}
        </span>
      </div>
      <ul className="space-y-1 text-sm">
        {order.items.map((i, k) => (
          <li key={k}>
            <span className="font-data font-extrabold">{i.quantity}× </span>{i.name}
            {(i.options.length > 0 || i.instructions) && <span className="block text-xs text-muted">{[...i.options, i.instructions].filter(Boolean).join(' · ')}</span>}
          </li>
        ))}
      </ul>
      {order.notes && <p className="rounded-xl bg-surface-2 p-2 text-xs">{order.notes}</p>}
      <dl className="grid grid-cols-2 gap-1 text-xs text-muted">
        <dt>{order.order_type === 'takeaway' ? 'Pickup' : 'Arrival'}</dt><dd className="text-right font-bold text-foreground">{when(order.scheduled_for)}</dd>
        <dt>Start cooking</dt><dd className="text-right">{clock(order.prep_start_at)} (~{order.prep_minutes} min)</dd>
        {order.delayed && <><dt className="font-bold text-alert">Delayed</dt><dd className="text-right font-bold text-alert">now {clock(order.estimated_ready_at)}</dd></>}
        {order.cancel_reason && <><dt>Cancelled</dt><dd className="text-right">{order.cancel_reason}</dd></>}
        {order.payment && <><dt>Payment</dt><dd className="text-right">{order.payment.status.replace('_', ' ')}{order.total ? ` · ₹${order.total}` : ''}</dd></>}
      </dl>
      {order.pickup_locked && <p className="text-xs font-bold text-alert">Pickup verification locked after repeated wrong codes.</p>}
      <div className="flex flex-wrap gap-2">
        {order.state === 'confirmed' && kitchen && <Button disabled={busy} onClick={() => act('start', 'Preparation started')}>Start preparing</Button>}
        {order.state === 'preparing' && kitchen && <Button tone="lime" disabled={busy} onClick={() => act('ready', 'Marked ready')}>Mark ready</Button>}
        {(order.state === 'confirmed' || order.state === 'preparing') && kitchen && <Button tone="plain" disabled={busy} onClick={delay}>Delay</Button>}
        {order.state === 'ready' && front && order.order_type === 'takeaway' && <Button tone="lime" onClick={() => setVerifying(true)}>Verify pickup</Button>}
        {order.state === 'ready' && front && order.order_type === 'dine_in' && <Button tone="lime" disabled={busy} onClick={() => act('serve', 'Marked as served')}>Mark served</Button>}
        {order.pickup_locked && role === 'owner' && <Button tone="plain" onClick={recover}>Unlock</Button>}
        {['confirmed', 'preparing', 'ready'].includes(order.state) && manager && <Button tone="danger" disabled={busy} onClick={() => cancel('cancel')}>Cancel</Button>}
        {order.state === 'ready' && order.order_type === 'takeaway' && manager && <Button tone="plain" disabled={busy} onClick={() => cancel('not_collected')}>Not collected</Button>}
      </div>
      {verifying && <VerifyPickup order={order} onClose={() => { setVerifying(false); refresh() }} />}
    </li>
  )
}

export default function OnlineOrdersPage() {
  const { role } = useUserRole()
  const [view, setView] = useState<View>('active')
  const [q, setQ] = useState('')
  const [delayed, setDelayed] = useState(false)
  const { data, error, isLoading, mutate } = useSWR(['desk-orders', view, q, delayed], () => api.orders(view, q, delayed), { refreshInterval: 5000 })

  return (
    <div className="space-y-5">
      <Header title="Online orders">Paid orders from the customer app. Updates every few seconds.</Header>
      <div className="flex flex-wrap items-center gap-3">
        <Tabs value={view} onChange={setView} options={[['active', 'Active'], ['completed', 'Completed'], ['cancelled', 'Cancelled'], ['all', 'All']]} />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search order or customer" aria-label="Search orders" className={`${inputClass} max-w-xs`} />
        <label className="flex items-center gap-2 text-sm font-semibold"><input type="checkbox" checked={delayed} onChange={(e) => setDelayed(e.target.checked)} />Delayed only</label>
      </div>
      {error ? <ErrorState message="Unable to load orders." onRetry={() => mutate()} />
        : isLoading ? <div className="skeleton h-64" />
        : !data?.length ? <EmptyState title="No orders here">Paid app orders appear automatically.</EmptyState>
        : view === 'active' ? (
          <div className="grid gap-4 lg:grid-cols-3">
            {COLUMNS.map(([state, title]) => (
              <section key={state} aria-label={title} className="space-y-3">
                <h2 className="text-sm font-bold uppercase tracking-wide text-muted">{title} ({data.filter((o) => o.state === state).length})</h2>
                <ul className="space-y-3">{data.filter((o) => o.state === state).map((o) => <OrderCard key={o.id} order={o} role={role} refresh={() => mutate()} />)}</ul>
              </section>
            ))}
          </div>
        ) : <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">{data.map((o) => <OrderCard key={o.id} order={o} role={role} refresh={() => mutate()} />)}</ul>}
    </div>
  )
}
