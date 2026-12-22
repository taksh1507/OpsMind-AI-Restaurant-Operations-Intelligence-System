'use client'

import { useMemo, useState } from 'react'
import useSWR, { mutate } from 'swr'
import Link from 'next/link'
import { Minus, Plus, Trash2, CheckCircle2, Copy, Printer } from 'lucide-react'
import apiClient from '@/lib/api-client'
import { fetchMenuItems, extractApiError } from '@/lib/menu-api'
import { formatRupee } from '@/lib/format-utils'
import { showToast } from '@/hooks/useWebSocket'
import { EmptyState, ErrorState } from '@/components/ui/States'

const PAYMENTS = [
  ['cash', 'Cash'], ['upi', 'UPI'], ['card', 'Card'], ['digital_wallet', 'Wallet'], ['bank_transfer', 'Bank transfer'],
] as const

export default function NewOrderPage() {
  const { data, error, isLoading, mutate: reload } = useSWR('menu-for-order', () => fetchMenuItems(false), { revalidateOnFocus: false })
  const [cart, setCart] = useState<Record<number, number>>({})
  const [payment, setPayment] = useState<string>('cash')
  const [taxPercent, setTaxPercent] = useState('5')
  const [busy, setBusy] = useState(false)
  const [orderType, setOrderType] = useState<'dine_in' | 'takeaway'>('dine_in')
  const [table, setTable] = useState('')
  const [customer, setCustomer] = useState('')
  const [done, setDone] = useState<{ id: number; total: number; token: string; type: string; table: string | null; name: string | null; otp: string | null; path: string | null } | null>(null)

  const items = useMemo(() => (data ?? []).filter((i) => i.is_available), [data])
  const lines = items.filter((i) => cart[i.id]).map((i) => ({ item: i, qty: cart[i.id] }))
  const subtotal = lines.reduce((s, l) => s + Number(l.item.price) * l.qty, 0)
  const rate = Math.min(Math.max(Number(taxPercent) || 0, 0), 40) / 100
  const tax = Math.round(subtotal * rate * 100) / 100

  const change = (id: number, delta: number) => {
    setDone(null)
    setCart((c) => {
      const next = Math.min(Math.max((c[id] ?? 0) + delta, 0), 1000)
      const copy = { ...c }
      if (next === 0) delete copy[id]; else copy[id] = next
      return copy
    })
  }

  async function submit() {
    if (!lines.length || busy) return
    if (orderType === 'dine_in' && !table.trim()) { showToast('Enter the table number', 'error'); return }
    setBusy(true)
    try {
      const { data: sale } = await apiClient.post('/sales', {
        items: lines.map((l) => ({ menu_item_id: l.item.id, quantity: l.qty })),
        payment_method: payment,
        tax_rate: rate,
        order_type: orderType,
        table_number: orderType === 'dine_in' ? table.trim() : undefined,
        customer_name: customer.trim() || undefined,
      })
      setDone({ id: sale.id, total: Number(sale.total_amount) + Number(sale.tax_amount), token: sale.token, type: sale.order_type, table: sale.table_number, name: sale.customer_name, otp: sale.pickup_otp, path: sale.tracking_path })
      setCart({})
      setCustomer('')
      showToast('Order recorded', 'success')
      mutate((key) => typeof key === 'string' && (key.startsWith('/sales') || key.startsWith('/analytics')), undefined, { revalidate: true })
    } catch (e) {
      showToast(extractApiError(e) ?? 'Could not record the order', 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-3xl font-extrabold">New order</h1>
        <p className="text-muted">Tap dishes to add them, then record the order. Prices come from the menu.</p>
      </div>

      {done && (
        <section role="status" className="slip card space-y-3 border-2 border-lime p-5">
          <div className="flex items-center gap-2 font-bold"><CheckCircle2 className="text-success" aria-hidden /> Order recorded · {formatRupee(done.total)} incl. tax</div>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-2xl bg-charcoal p-4 text-center text-white"><p className="text-xs text-white/60">Token{done.name ? ` · ${done.name}` : ''}</p><p className="font-data text-3xl font-extrabold text-lime">{done.token}</p><p className="text-xs text-white/70">{done.type === 'takeaway' ? 'Takeaway' : `Table ${done.table}`}</p></div>
            {done.otp && <div className="rounded-2xl bg-surface-2 p-4 text-center"><p className="text-xs text-muted">Pickup OTP (customer keeps this)</p><p className="font-data text-3xl font-extrabold tracking-[0.3em]">{done.otp}</p></div>}
            {done.path && <div className="rounded-2xl bg-surface-2 p-4 text-sm"><p className="text-xs text-muted">Customer tracking link</p><p className="break-all font-data text-xs">{typeof window !== 'undefined' ? window.location.origin : ''}{done.path}</p>
              <button type="button" onClick={() => { navigator.clipboard?.writeText(window.location.origin + done.path); showToast('Link copied', 'success') }} className="no-print mt-2 inline-flex items-center gap-1 rounded-full bg-accent px-3 py-1 text-xs font-bold text-charcoal"><Copy size={12} aria-hidden />Copy link</button></div>}
          </div>
          <div className="no-print flex flex-wrap gap-2">
            <Link href={`/invoice/${done.id}`} className="rounded-full bg-charcoal px-4 py-2 text-sm font-bold text-white">View invoice</Link>
            <button type="button" onClick={() => window.print()} className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-4 py-2 text-sm font-bold"><Printer size={14} aria-hidden />Print token slip</button>
          </div>
          <style>{'@media print{header,nav,aside,.no-print,.order-form{display:none!important}main{padding:0!important}}'}</style>
        </section>
      )}

      <div className="order-form grid gap-5 lg:grid-cols-[1fr_380px]">
        <section className="card p-5">
          {error ? <ErrorState message="Unable to load the menu." onRetry={() => reload()} />
            : isLoading ? <div className="skeleton h-48" />
            : !items.length ? <EmptyState title="No dishes available">Ask a manager to add items to the menu.</EmptyState>
            : <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">{items.map((i) => (
                <li key={i.id}>
                  <button type="button" onClick={() => change(i.id, 1)}
                    className="flex h-full w-full flex-col items-start gap-1 rounded-2xl border border-line bg-surface-2 p-4 text-left transition hover:border-charcoal focus-visible:outline-2">
                    <span className="font-bold leading-tight">{i.name}</span>
                    <span className="font-data text-sm text-muted">{formatRupee(Number(i.price))}</span>
                    {!!cart[i.id] && <span className="mt-1 rounded-full bg-lime px-2 py-0.5 text-xs font-extrabold text-charcoal">× {cart[i.id]}</span>}
                  </button>
                </li>))}</ul>}
        </section>

        <section className="card h-fit space-y-4 p-5 lg:sticky lg:top-24">
          <h2 className="text-xl font-extrabold">Current order</h2>
          {!lines.length ? <p className="text-sm text-muted">No dishes added yet.</p> : (
            <ul className="divide-y divide-line">{lines.map(({ item, qty }) => (
              <li key={item.id} className="flex items-center justify-between gap-2 py-2">
                <span className="min-w-0 truncate font-semibold">{item.name}</span>
                <span className="flex items-center gap-1">
                  <button type="button" aria-label={`Remove one ${item.name}`} onClick={() => change(item.id, -1)} className="flex size-8 items-center justify-center rounded-full bg-surface-2"><Minus size={14} /></button>
                  <span className="w-7 text-center font-data font-bold">{qty}</span>
                  <button type="button" aria-label={`Add one ${item.name}`} onClick={() => change(item.id, 1)} className="flex size-8 items-center justify-center rounded-full bg-surface-2"><Plus size={14} /></button>
                  <button type="button" aria-label={`Remove ${item.name}`} onClick={() => change(item.id, -qty)} className="ml-1 flex size-8 items-center justify-center rounded-full text-alert"><Trash2 size={14} /></button>
                </span>
                <span className="w-20 text-right font-data">{formatRupee(Number(item.price) * qty)}</span>
              </li>))}</ul>
          )}

          <div role="group" aria-label="Order type" className="grid grid-cols-2 gap-1 rounded-full bg-surface-2 p-1 text-sm font-bold">
            {([['dine_in', 'Dine-in'], ['takeaway', 'Takeaway']] as const).map(([v, l]) => (
              <button key={v} type="button" aria-pressed={orderType === v} onClick={() => setOrderType(v)} className={`rounded-full py-2 ${orderType === v ? 'bg-charcoal text-white' : ''}`}>{l}</button>))}
          </div>
          <div className="grid grid-cols-2 gap-3">
            {orderType === 'dine_in' && <label className="text-sm font-bold">Table no.
              <input value={table} onChange={(e) => setTable(e.target.value.slice(0, 20))} className="mt-1 w-full rounded-xl border border-line bg-background px-3 py-2 font-normal" /></label>}
            <label className={`text-sm font-bold ${orderType === 'takeaway' ? 'col-span-2' : ''}`}>Customer name (optional)
              <input value={customer} onChange={(e) => setCustomer(e.target.value.slice(0, 80))} className="mt-1 w-full rounded-xl border border-line bg-background px-3 py-2 font-normal" /></label>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <label className="text-sm font-bold">Payment
              <select value={payment} onChange={(e) => setPayment(e.target.value)} className="mt-1 w-full rounded-xl border border-line bg-background px-3 py-2 font-normal">
                {PAYMENTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </label>
            <label className="text-sm font-bold">Tax %
              <input type="number" inputMode="decimal" min={0} max={40} step="0.5" value={taxPercent} onChange={(e) => setTaxPercent(e.target.value)} className="mt-1 w-full rounded-xl border border-line bg-background px-3 py-2 font-normal" />
            </label>
          </div>

          <dl className="space-y-1 border-t border-line pt-3 text-sm">
            <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd className="font-data">{formatRupee(subtotal)}</dd></div>
            <div className="flex justify-between"><dt className="text-muted">Tax</dt><dd className="font-data">{formatRupee(tax)}</dd></div>
            <div className="flex justify-between text-base font-extrabold"><dt>Total</dt><dd className="font-data">{formatRupee(subtotal + tax)}</dd></div>
          </dl>
          <button type="button" onClick={submit} disabled={!lines.length || busy}
            className="w-full rounded-full bg-accent px-6 py-3 font-bold text-charcoal disabled:opacity-50">{busy ? 'Recording…' : 'Record order'}</button>
        </section>
      </div>
    </div>
  )
}
