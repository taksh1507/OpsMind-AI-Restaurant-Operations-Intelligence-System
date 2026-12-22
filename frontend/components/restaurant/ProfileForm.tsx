'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { useUserRole } from '@/hooks/useUserRole'
import { api, type Profile } from '@/lib/restaurant-api'
import { Button, Check, Field, inputClass, useAction } from './ui'
import { ErrorState } from '@/components/ui/States'

type Def = [key: string, label: string, type: 'text' | 'number', ownerOnly?: boolean]
const LISTING: Def[] = [['cuisine', 'Cuisine', 'text'], ['address', 'Address', 'text'], ['city', 'City', 'text'], ['phone', 'Phone', 'text'], ['timezone', 'Timezone (e.g. Asia/Kolkata)', 'text']]
const GROUPS: [string, Def[]][] = [
  ['Prices', [['tax_rate', 'Tax rate (0.05 = 5%)', 'number', true], ['packaging_fee', 'Takeaway packaging fee', 'number', true], ['reservation_fee', 'Table booking charge (0 = free)', 'number', true]]],
  ['Reservations', [['reservation_slot_minutes', 'Slot length (min)', 'number'], ['reservation_duration_minutes', 'Table held for (min)', 'number'], ['turnover_buffer_minutes', 'Cleaning buffer (min)', 'number'], ['min_advance_minutes', 'Minimum notice (min)', 'number'], ['max_advance_days', 'Book up to (days)', 'number'], ['max_reservations_per_slot', 'Bookings per slot (0 = tables only)', 'number'], ['grace_minutes', 'No-show grace (min)', 'number'], ['hold_minutes', 'Payment hold (min)', 'number']]],
  ['Kitchen', [['pickup_slot_minutes', 'Pickup slot (min)', 'number'], ['max_orders_per_slot', 'Orders per pickup slot', 'number'], ['max_concurrent_orders', 'Orders cooking at once', 'number'], ['extra_delay_minutes', 'Extra delay now (min)', 'number']]],
  ['Cancellation and refunds', [['cancel_cutoff_hours', 'Full refund until (hours before)', 'number', true], ['late_cancel_refund_percent', 'Late cancellation refund %', 'number', true], ['preparing_cancel_refund_percent', 'Refund % once cooking', 'number', true], ['no_show_refund_percent', 'No-show refund %', 'number', true]]],
  ['Pickup code security', [['otp_ttl_minutes', 'Code valid for (min)', 'number', true], ['otp_max_rotations', 'Code replacements before lock', 'number', true], ['otp_cooldown_seconds', 'Cooldown after replacement (sec)', 'number', true]]],
]

function Form({ initial, refresh }: { initial: Profile; refresh: () => unknown }) {
  const { isOwner } = useUserRole()
  const { busy, run } = useAction(refresh)
  const [draft, setDraft] = useState<Profile>(initial)
  const set = (key: string, value: string | number | boolean | null) => setDraft((d) => ({ ...d, [key]: value }))
  const paused = !!draft.ordering_paused_until && new Date(draft.ordering_paused_until) > new Date()

  function save(e: React.FormEvent) {
    e.preventDefault()
    // Send only what changed, so managers never resubmit owner-only settings.
    const changed = Object.fromEntries(Object.entries(draft).filter(([k, v]) => v !== initial[k]))
    run(() => api.saveProfile(changed), 'Saved')
  }
  function pause(minutes: number) {
    const until = minutes ? new Date(Date.now() + minutes * 60000).toISOString() : null
    run(async () => { await api.saveProfile({ ordering_paused_until: until }); set('ordering_paused_until', until) }, minutes ? 'Online ordering paused' : 'Online ordering resumed')
  }
  const field = ([key, label, type, ownerOnly]: Def) => (
    <Field key={key} label={label} type={type} step="any" disabled={ownerOnly && !isOwner}
      value={String(draft[key] ?? '')} onChange={(e) => set(key, e.target.value)} />
  )

  return (
    <form onSubmit={save} className="space-y-5">
      <section className="card space-y-3 p-5">
        <h2 className="text-lg font-bold">Listing in the customer app</h2>
        <Check label="Published (customers can find and book this restaurant)" checked={draft.is_published} disabled={!isOwner} onChange={(v) => set('is_published', v)} />
        <label className="block text-sm font-semibold">Description
          <textarea value={draft.description} maxLength={2000} onChange={(e) => set('description', e.target.value)} className={`${inputClass} mt-1`} rows={3} />
        </label>
        <div className="grid gap-3 md:grid-cols-2">{LISTING.map(field)}</div>
        <label className="block text-sm font-semibold">Restaurant photo (only images you have the right to use)
          <input type="file" accept="image/jpeg,image/png,image/webp" className="mt-1 block text-sm"
            onChange={(e) => { const file = e.target.files?.[0]; if (file) run(async () => set('image_url', await api.uploadImage(file)), 'Uploaded. Save to apply.') }} />
          {draft.image_url && <span className="text-xs font-normal text-muted">{draft.image_url}</span>}
        </label>
        <div className="flex flex-wrap gap-4">
          <Check label="Table reservations" checked={draft.accepts_reservations} onChange={(v) => set('accepts_reservations', v)} />
          <Check label="Advance dine-in orders" checked={draft.accepts_advance_orders} onChange={(v) => set('accepts_advance_orders', v)} />
          <Check label="Takeaway" checked={draft.accepts_takeaway} onChange={(v) => set('accepts_takeaway', v)} />
        </div>
      </section>
      {GROUPS.map(([title, fields]) => (
        <section key={title} className="card space-y-3 p-5">
          <h2 className="text-lg font-bold">{title}</h2>
          <div className="grid gap-3 md:grid-cols-3">{fields.map(field)}</div>
          {title === 'Kitchen' && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-semibold">{paused ? 'Ordering is paused.' : 'Ordering is open.'}</span>
              <Button tone="plain" onClick={() => pause(30)}>Pause 30 min</Button>
              <Button tone="plain" onClick={() => pause(120)}>Pause 2 hours</Button>
              {paused && <Button tone="lime" onClick={() => pause(0)}>Resume</Button>}
            </div>
          )}
        </section>
      ))}
      <Button type="submit" tone="lime" disabled={busy}>Save settings</Button>
    </form>
  )
}

export function ProfileForm() {
  const { data, error, mutate } = useSWR('manage-profile', api.profile, { revalidateOnFocus: false })
  if (error) return <ErrorState message="Unable to load settings." onRetry={() => mutate()} />
  if (!data) return <div className="skeleton h-64" />
  return <Form key={JSON.stringify(data)} initial={data} refresh={() => mutate()} />
}
