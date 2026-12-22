'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { api, when, type Period, type Table, type TableInput } from '@/lib/restaurant-api'
import { Button, Check, Field, inputClass, useAction } from './ui'
import { Modal } from '@/components/ui/Modal'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const toTime = (m: number) => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
const toMinutes = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
// A closing time at or before opening means "after midnight".
const closing = (open: number, t: string) => (toMinutes(t) <= open ? toMinutes(t) + 1440 : toMinutes(t))

function PeriodEditor({ initial, refresh }: { initial: Period[]; refresh: () => unknown }) {
  const { busy, run } = useAction(refresh)
  const [rows, setRows] = useState(initial)
  const patch = (i: number, change: Partial<Period>) => setRows(rows.map((r, k) => (k === i ? { ...r, ...change } : r)))
  return (
    <section className="card space-y-3 p-5">
      <h2 className="text-lg font-bold">Opening hours</h2>
      <p className="text-sm text-muted">Booking and pickup times come from these periods. Kitchen rows are optional and default to dining hours.</p>
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-2 items-center gap-2 md:grid-cols-6">
          <select aria-label="Day" value={r.weekday} onChange={(e) => patch(i, { weekday: Number(e.target.value) })} className={inputClass}>{DAYS.map((d, k) => <option key={d} value={k}>{d}</option>)}</select>
          <select aria-label="Type" value={r.kind} onChange={(e) => patch(i, { kind: e.target.value as Period['kind'] })} className={inputClass}><option value="dining">Dining</option><option value="kitchen">Kitchen</option></select>
          <input aria-label="Name" placeholder="Lunch, Dinner…" value={r.name} onChange={(e) => patch(i, { name: e.target.value })} className={inputClass} />
          <input aria-label="Opens" type="time" value={toTime(r.open_minute)} onChange={(e) => patch(i, { open_minute: toMinutes(e.target.value) })} className={inputClass} />
          <input aria-label="Closes" type="time" value={toTime(r.close_minute)} onChange={(e) => patch(i, { close_minute: closing(r.open_minute, e.target.value) })} className={inputClass} />
          <Button tone="danger" onClick={() => setRows(rows.filter((_, k) => k !== i))}>Remove</Button>
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        <Button tone="plain" onClick={() => setRows([...rows, { kind: 'dining', weekday: 0, name: 'Dinner', open_minute: 1140, close_minute: 1320 }])}>Add period</Button>
        {rows.length > 0 && <Button tone="plain" onClick={() => { const first = rows.filter((r) => r.weekday === rows[0].weekday); setRows(DAYS.flatMap((_, d) => first.map((r) => ({ ...r, weekday: d })))) }}>Copy {DAYS[rows[0].weekday]} to every day</Button>}
        <Button tone="lime" disabled={busy} onClick={() => run(() => api.saveHours(rows), 'Hours saved')}>Save hours</Button>
      </div>
    </section>
  )
}

export function Hours() {
  const { data, mutate } = useSWR('manage-hours', api.hours, { revalidateOnFocus: false })
  const blocks = useSWR('manage-blocks', api.blocks)
  const { busy, run } = useAction(() => Promise.all([mutate(), blocks.mutate()]))
  const [day, setDay] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  if (!data) return <div className="skeleton h-64" />
  return (
    <div className="space-y-5">
      <PeriodEditor key={JSON.stringify(data.periods)} initial={data.periods} refresh={() => mutate()} />
      <section className="card space-y-3 p-5">
        <h2 className="text-lg font-bold">Holidays</h2>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Closed on" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
          <Button disabled={busy || !day} onClick={() => run(() => api.saveSpecialDay({ day, is_closed: true, open_minute: null, close_minute: null, note: 'Holiday' }), 'Closure saved')}>Add closure</Button>
        </div>
        {data.special_days.map((s) => (
          <p key={s.id} className="flex items-center gap-3 text-sm">{s.day} · {s.is_closed ? 'Closed' : `${toTime(s.open_minute!)}–${toTime(s.close_minute!)}`}
            <Button tone="danger" onClick={() => run(() => api.deleteSpecialDay(s.id), 'Removed')}>Remove</Button></p>
        ))}
      </section>
      <section className="card space-y-3 p-5">
        <h2 className="text-lg font-bold">Temporarily block bookings</h2>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="From" type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} />
          <Field label="Until" type="datetime-local" value={to} onChange={(e) => setTo(e.target.value)} />
          <Button disabled={busy || !from || !to} onClick={() => run(() => api.addBlock({ table_id: null, starts_at: new Date(from).toISOString(), ends_at: new Date(to).toISOString(), reason: 'Blocked by manager' }), 'Time blocked')}>Block</Button>
        </div>
        {blocks.data?.map((b) => (
          <p key={b.id} className="flex flex-wrap items-center gap-3 text-sm">{when(b.starts_at)} → {when(b.ends_at)}
            <Button tone="danger" onClick={() => run(() => api.deleteBlock(b.id), 'Removed')}>Remove</Button></p>
        ))}
      </section>
    </div>
  )
}

const NEW_TABLE: TableInput = { code: '', name: '', seats: 2, section: 'Main', is_outdoor: false, is_active: true, under_maintenance: false, online_bookable: true, duration_minutes: null, turnover_buffer_minutes: null }

export function Tables() {
  const { data, mutate } = useSWR('manage-tables', api.tables)
  const { busy, run } = useAction(() => mutate())
  const [editing, setEditing] = useState<{ id?: number; draft: TableInput } | null>(null)
  const set = (change: Partial<TableInput>) => setEditing((e) => e && { ...e, draft: { ...e.draft, ...change } })
  const edit = (table: Table) => { const { id, ...draft } = table; setEditing({ id, draft }) }

  async function save(e: React.FormEvent) {
    e.preventDefault()
    if (editing && await run(() => api.saveTable(editing.draft, editing.id), 'Table saved')) setEditing(null)
  }
  if (!data) return <div className="skeleton h-64" />
  return (
    <section className="card space-y-3 p-5">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold">{data.length} tables · {data.reduce((n, t) => n + t.seats, 0)} seats</h2>
        <Button tone="lime" onClick={() => setEditing({ draft: { ...NEW_TABLE, code: `T${String(data.length + 1).padStart(2, '0')}` } })}>Add table</Button>
      </div>
      <ul className="divide-y divide-line">
        {data.map((t) => (
          <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
            <span><b className="font-data">{t.code}</b> · {t.seats} seats · {t.section} · {t.is_outdoor ? 'Outdoor' : 'Indoor'}
              {!t.is_active ? ' · inactive' : t.under_maintenance ? ' · maintenance' : !t.online_bookable ? ' · walk-ins only' : ''}</span>
            <span className="flex gap-2">
              <Button tone="plain" onClick={() => edit(t)}>Edit</Button>
              <Button tone="danger" disabled={busy} onClick={() => window.confirm(`Delete table ${t.code}?`) && run(() => api.deleteTable(t.id), 'Table deleted')}>Delete</Button>
            </span>
          </li>
        ))}
      </ul>
      {editing && (
        <Modal open title={editing.id ? 'Edit table' : 'New table'} onClose={() => setEditing(null)}>
          <form onSubmit={save} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Table number" required value={editing.draft.code} onChange={(e) => set({ code: e.target.value })} />
              <Field label="Name" value={editing.draft.name} onChange={(e) => set({ name: e.target.value })} />
              <Field label="Seats" type="number" min={1} required value={editing.draft.seats} onChange={(e) => set({ seats: Number(e.target.value) })} />
              <Field label="Section" required value={editing.draft.section} onChange={(e) => set({ section: e.target.value })} />
              <Field label="Booking length (min)" type="number" hint="Blank = default" value={editing.draft.duration_minutes ?? ''} onChange={(e) => set({ duration_minutes: e.target.value ? Number(e.target.value) : null })} />
              <Field label="Buffer (min)" type="number" hint="Blank = default" value={editing.draft.turnover_buffer_minutes ?? ''} onChange={(e) => set({ turnover_buffer_minutes: e.target.value ? Number(e.target.value) : null })} />
            </div>
            <div className="grid grid-cols-2">
              <Check label="Outdoor" checked={editing.draft.is_outdoor} onChange={(v) => set({ is_outdoor: v })} />
              <Check label="Active" checked={editing.draft.is_active} onChange={(v) => set({ is_active: v })} />
              <Check label="Under maintenance" checked={editing.draft.under_maintenance} onChange={(v) => set({ under_maintenance: v })} />
              <Check label="Bookable online" checked={editing.draft.online_bookable} onChange={(v) => set({ online_bookable: v })} />
            </div>
            <Button type="submit" tone="lime" disabled={busy} className="w-full">Save table</Button>
          </form>
        </Modal>
      )}
    </section>
  )
}
