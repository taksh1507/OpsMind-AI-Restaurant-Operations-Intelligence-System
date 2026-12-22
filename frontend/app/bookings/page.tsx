'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { useUserRole } from '@/hooks/useUserRole'
import { api, clock, when, type DeskReservation, type FloorTable } from '@/lib/restaurant-api'
import { Button, Header, Tabs, inputClass, useAction } from '@/components/restaurant/ui'
import { EmptyState, ErrorState } from '@/components/ui/States'

const STATE_STYLE = { available: 'bg-success/15 text-foreground', reserved: 'bg-warning/25 text-foreground', occupied: 'bg-charcoal text-white', unavailable: 'bg-surface-2 text-muted' }

function Booking({ booking, manager, refresh }: { booking: DeskReservation; manager: boolean; refresh: () => unknown }) {
  const { busy, run } = useAction(refresh)
  const act = (action: string, ok: string, reason = '') => run(() => api.reservationAction(booking.id, action, reason), ok)
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface p-4">
      <div>
        <p className="font-bold">{when(booking.starts_at)} · {booking.guest_name} · {booking.guests} guests</p>
        <p className="text-sm text-muted">
          {booking.reference} · Table {booking.table.code} ({booking.table.section}) · {booking.status.replaceAll('_', ' ')}
          {booking.payment && booking.payment.status !== 'not_required' ? ` · payment ${booking.payment.status.replace('_', ' ')}` : ''}
          {booking.checked_in_at ? ` · arrived ${clock(booking.checked_in_at)}` : ''}
        </p>
        {(booking.notes || booking.cancel_reason) && <p className="text-xs text-muted">{booking.cancel_reason || booking.notes}</p>}
      </div>
      <div className="flex flex-wrap gap-2">
        {booking.state === 'confirmed' && <Button tone="lime" disabled={busy} onClick={() => act('check_in', 'Checked in')}>Check in</Button>}
        {(booking.state === 'confirmed' || booking.state === 'checked_in') && <Button disabled={busy} onClick={() => act('seat', 'Seated')}>Seat</Button>}
        {booking.state === 'seated' && <Button tone="lime" disabled={busy} onClick={() => act('complete', 'Table released')}>Complete</Button>}
        {booking.state === 'confirmed' && <Button tone="plain" disabled={busy} onClick={() => act('no_show', 'Marked as no-show')}>No-show</Button>}
        {manager && (booking.state === 'confirmed' || booking.state === 'checked_in') && (
          <Button tone="danger" disabled={busy} onClick={() => { const reason = window.prompt('Reason (the customer is refunded in full):'); if (reason) act('cancel', 'Booking cancelled', reason) }}>Cancel</Button>
        )}
      </div>
    </li>
  )
}

function Floor({ tables, refresh }: { tables: FloorTable[]; refresh: () => unknown }) {
  const { busy, run } = useAction(refresh)
  const sections = [...new Set(tables.map((t) => t.section))]
  const count = (state: FloorTable['state']) => tables.filter((t) => t.state === state).length
  return (
    <div className="space-y-4">
      <p className="text-sm font-semibold">{tables.length} tables · {count('available')} available · {count('reserved')} reserved · {count('occupied')} occupied · {count('unavailable')} unavailable</p>
      {sections.map((section) => (
        <section key={section} className="space-y-2">
          <h2 className="text-sm font-bold uppercase tracking-wide text-muted">{section}</h2>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {tables.filter((t) => t.section === section).map((t) => (
              <li key={t.id} className={`space-y-2 rounded-2xl p-4 ${STATE_STYLE[t.state]}`}>
                <p className="font-data text-xl font-extrabold">{t.code} <span className="text-sm font-semibold">{t.seats} seats{t.is_outdoor ? ' · outdoor' : ''}</span></p>
                <p className="text-sm font-bold capitalize">{t.state}</p>
                {t.schedule.map((s) => <p key={s.id} className="text-xs">{clock(s.starts_at)} · {s.guests} guests · {s.status.replace('_', ' ')}</p>)}
                {t.state === 'available' && (
                  <Button tone="plain" disabled={busy} onClick={() => { const guests = Number(window.prompt(`Guests to seat at ${t.code}?`, String(t.seats))); if (guests >= 1) run(() => api.walkIn(t.id, guests), 'Walk-in seated') }}>Seat walk-in</Button>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

export default function BookingsPage() {
  const { canManage } = useUserRole()
  const [tab, setTab] = useState<'list' | 'floor'>('list')
  const [day, setDay] = useState('')
  const [days, setDays] = useState(1)
  const list = useSWR(tab === 'list' ? ['bookings', day, days] : null, () => api.reservations(day, days), { refreshInterval: 10000 })
  const floor = useSWR(tab === 'floor' ? 'floor' : null, api.floor, { refreshInterval: 10000 })
  const active = tab === 'list' ? list : floor

  return (
    <div className="space-y-5">
      <Header title="Bookings">Reservations, arrivals and the live floor.</Header>
      <div className="flex flex-wrap items-center gap-3">
        <Tabs value={tab} onChange={setTab} options={[['list', 'Reservations'], ['floor', 'Tables']]} />
        {tab === 'list' && (
          <>
            <input type="date" value={day} onChange={(e) => setDay(e.target.value)} aria-label="Date (today if empty)" className={`${inputClass} max-w-44`} />
            <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Range" className={`${inputClass} max-w-40`}>
              <option value={1}>One day</option><option value={7}>Next 7 days</option><option value={31}>Next 31 days</option>
            </select>
          </>
        )}
      </div>
      {active.error ? <ErrorState message="Unable to load. Set up the restaurant first under Restaurant setup." onRetry={() => active.mutate()} />
        : active.isLoading ? <div className="skeleton h-64" />
        : tab === 'floor' ? (floor.data?.length ? <Floor tables={floor.data} refresh={() => floor.mutate()} /> : <EmptyState title="No tables yet">Add tables under Restaurant setup.</EmptyState>)
        : list.data?.length ? <ul className="space-y-3">{list.data.map((r) => <Booking key={r.id} booking={r} manager={canManage} refresh={() => list.mutate()} />)}</ul>
        : <EmptyState title="No bookings in this period">Confirmed reservations appear here.</EmptyState>}
    </div>
  )
}
