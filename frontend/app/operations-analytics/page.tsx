'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { api } from '@/lib/restaurant-api'
import { Header, inputClass } from '@/components/restaurant/ui'
import { MetricCard } from '@/components/ui/StatCard'
import { ErrorState } from '@/components/ui/States'

type Section = Record<string, unknown>
type Kind = 'money' | 'percent' | 'number'

const SECTIONS: [string, string, [string, string, Kind][]][] = [
  ['revenue', 'Revenue (online payments)', [['net', 'Net revenue', 'money'], ['gross', 'Collected', 'money'], ['refunds', 'Refunded', 'money'], ['takeaway', 'Takeaway', 'money'], ['advance_dine_in', 'Advance dine-in', 'money'], ['reservation', 'Booking charges', 'money'], ['average_order_value', 'Average order', 'money'], ['growth', 'Growth vs previous', 'percent'], ['payment_success_rate', 'Payment success', 'percent']]],
  ['reservations', 'Reservations', [['total', 'Total', 'number'], ['confirmed', 'Confirmed', 'number'], ['completed', 'Completed', 'number'], ['cancellation_rate', 'Cancellation rate', 'percent'], ['no_show_rate', 'No-show rate', 'percent'], ['conversion_rate', 'Conversion', 'percent'], ['average_party_size', 'Party size', 'number'], ['average_days_booked_ahead', 'Days booked ahead', 'number']]],
  ['tables', 'Tables', [['seats', 'Seats', 'number'], ['utilisation_rate', 'Utilisation', 'percent'], ['average_occupancy_minutes', 'Occupancy (min)', 'number'], ['turnover_per_table_per_day', 'Turns per table per day', 'number'], ['app_food_revenue_per_table', 'App food per table', 'money'], ['app_food_revenue_per_seat', 'App food per seat', 'money']]],
  ['kitchen', 'Kitchen', [['orders_prepared', 'Orders prepared', 'number'], ['average_preparation_minutes', 'Actual prep (min)', 'number'], ['average_estimated_minutes', 'Estimated prep (min)', 'number'], ['delay_rate', 'Delay rate', 'percent'], ['average_items_per_order', 'Items per order', 'number']]],
  ['takeaway', 'Takeaway and pickup', [['total', 'Orders', 'number'], ['completed', 'Picked up', 'number'], ['average_wait_after_ready_minutes', 'Wait after ready (min)', 'number'], ['on_time_pickup_rate', 'On-time pickup', 'percent'], ['late_pickups', 'Late pickups', 'number'], ['failed_code_attempts', 'Failed codes', 'number'], ['code_rotations', 'Codes replaced', 'number']]],
  ['customers', 'Customers', [['active', 'Active', 'number'], ['new', 'New', 'number'], ['returning', 'Returning', 'number'], ['retention_rate', 'Retention', 'percent'], ['average_lifetime_value', 'Lifetime spend', 'money'], ['bookings_per_customer', 'Bookings each', 'number']]],
]

function show(value: unknown, kind: Kind) {
  if (value === null || value === undefined) return '—'
  if (kind === 'money') return `₹${Number(value).toLocaleString('en-IN')}`
  if (kind === 'percent') return `${Math.round(Number(value) * 1000) / 10}%`
  return String(value)
}

function List({ title, rows }: { title: string; rows: [string, string | number][] }) {
  return (
    <div className="card p-5">
      <h3 className="mb-2 font-bold">{title}</h3>
      {rows.length ? <ul className="space-y-1 text-sm">{rows.map(([k, v]) => <li key={k} className="flex justify-between gap-3"><span className="capitalize">{k}</span><b className="font-data">{v}</b></li>)}</ul> : <p className="text-sm text-muted">No data in this period.</p>}
    </div>
  )
}

export default function OperationsAnalyticsPage() {
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const { data, error, mutate } = useSWR(['operations-analytics', start, end], () => api.analytics(start || undefined, end || undefined), { refreshInterval: 30000 })
  const section = (key: string) => (data?.[key] ?? {}) as Section
  const peaks = (key: string) => ((section(key).peak_hours ?? []) as { hour: number; count: number }[]).map((p) => [`${p.hour}:00`, p.count] as [string, number])
  const outlook = section('outlook') as { available?: boolean; reason?: string; method?: string; days?: { date: string; expected_orders: number; low: number; high: number }[] }

  return (
    <div className="space-y-6">
      <Header title="Operations analytics" action={
        <div className="flex gap-2">
          <input type="date" aria-label="From" value={start} onChange={(e) => setStart(e.target.value)} className={inputClass} />
          <input type="date" aria-label="To" value={end} onChange={(e) => setEnd(e.target.value)} className={inputClass} />
        </div>
      }>From recorded bookings, orders and payments. Last 30 days by default. A dash means not enough data.</Header>
      {error ? <ErrorState message="Unable to load. Finish Restaurant setup first." onRetry={() => mutate()} />
        : !data ? <div className="skeleton h-64" />
        : (
          <>
            {SECTIONS.map(([key, title, metrics]) => (
              <section key={key} className="space-y-3">
                <h2 className="text-lg font-bold">{title}</h2>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {metrics.map(([field, label, kind]) => <MetricCard key={field} title={label} value={show(section(key)[field], kind)} />)}
                </div>
              </section>
            ))}
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
              <List title="Revenue by meal period" rows={Object.entries((section('revenue').by_meal_period ?? {}) as Record<string, string>).map(([k, v]) => [k, show(v, 'money')])} />
              <List title="Peak booking hours" rows={peaks('reservations')} />
              <List title="Peak kitchen hours" rows={peaks('kitchen')} />
              <List title="Most ordered" rows={((section('kitchen').top_items ?? []) as { name: string; quantity: number }[]).map((i) => [i.name, i.quantity])} />
            </div>
            <section className="card p-5">
              <h2 className="text-lg font-bold">Demand outlook</h2>
              {outlook.available ? (
                <>
                  <p className="text-sm text-muted">{outlook.method}</p>
                  <ul className="mt-2 space-y-1 text-sm">{outlook.days?.map((d) => <li key={d.date} className="flex justify-between"><span>{d.date}</span><b className="font-data">{d.expected_orders} ({d.low}–{d.high})</b></li>)}</ul>
                </>
              ) : <p className="text-sm text-muted">{outlook.reason}</p>}
            </section>
          </>
        )}
    </div>
  )
}
