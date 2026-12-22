'use client'

import { useState } from 'react'
import useSWR from 'swr'
import Link from 'next/link'
import { api, type ItemDetail, type ItemOption } from '@/lib/restaurant-api'
import { Button, Check, Field, inputClass, useAction } from './ui'
import { Modal } from '@/components/ui/Modal'
import { EmptyState } from '@/components/ui/States'

function Editor({ id, initial, onClose }: { id: number; initial: ItemDetail; onClose: () => void }) {
  const [draft, setDraft] = useState(initial)
  const [dietary, setDietary] = useState(initial.dietary.join(', '))
  const { busy, run } = useAction()
  const set = (change: Partial<ItemDetail>) => setDraft((d) => ({ ...d, ...change }))
  const option = (i: number, change: Partial<ItemOption>) => set({ options: draft.options.map((o, k) => (k === i ? { ...o, ...change } : o)) })

  async function save(e: React.FormEvent) {
    e.preventDefault()
    const body = { ...draft, dietary: dietary.split(',').map((s) => s.trim()).filter(Boolean) }
    if (await run(() => api.saveItemDetail(id, body), 'Saved')) onClose()
  }
  return (
    <form onSubmit={save} className="max-h-[70vh] space-y-3 overflow-y-auto">
      <label className="block text-sm font-semibold">Food photo (only images you have the right to use)
        <input type="file" accept="image/jpeg,image/png,image/webp" className="mt-1 block text-sm"
          onChange={(e) => { const file = e.target.files?.[0]; if (file) run(async () => set({ image_url: await api.uploadImage(file) }), 'Uploaded. Save to apply.') }} />
        {draft.image_url && <span className="text-xs font-normal text-muted">{draft.image_url}</span>}
      </label>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Preparation time (min)" type="number" min={1} value={draft.prep_minutes} onChange={(e) => set({ prep_minutes: Number(e.target.value) })} />
        <Field label="Dietary labels" placeholder="Vegetarian, Gluten free" value={dietary} onChange={(e) => setDietary(e.target.value)} />
      </div>
      <div className="flex gap-4">
        <Check label="Takeaway" checked={draft.allow_takeaway} onChange={(v) => set({ allow_takeaway: v })} />
        <Check label="Dine-in" checked={draft.allow_dine_in} onChange={(v) => set({ allow_dine_in: v })} />
      </div>
      <h3 className="font-bold">Customisations and add-ons</h3>
      {draft.options.map((o, i) => (
        <div key={i} className="space-y-1 rounded-xl border border-line p-2">
          <div className="grid grid-cols-3 gap-2">
            <input aria-label="Group" placeholder="Group" value={o.group_name} onChange={(e) => option(i, { group_name: e.target.value })} className={inputClass} />
            <input aria-label="Option name" placeholder="Name" required value={o.name} onChange={(e) => option(i, { name: e.target.value })} className={inputClass} />
            <input aria-label="Extra price" type="number" step="0.01" min={0} value={o.price} onChange={(e) => option(i, { price: e.target.value })} className={inputClass} />
          </div>
          <div className="flex items-center gap-4">
            <Check label="Pick one in group" checked={o.single_choice} onChange={(v) => option(i, { single_choice: v })} />
            <Check label="Available" checked={o.is_available} onChange={(v) => option(i, { is_available: v })} />
            <Button tone="danger" onClick={() => set({ options: draft.options.filter((_, k) => k !== i) })}>Remove</Button>
          </div>
        </div>
      ))}
      <Button tone="plain" onClick={() => set({ options: [...draft.options, { group_name: 'Add-ons', name: '', price: '0', single_choice: false, is_available: true }] })}>Add option</Button>
      <Button type="submit" tone="lime" disabled={busy} className="w-full">Save</Button>
    </form>
  )
}

export function AppMenu() {
  const items = useSWR('app-menu-items', api.menuItems)
  const [open, setOpen] = useState<{ id: number; name: string } | null>(null)
  const detail = useSWR(open ? ['item-detail', open.id] : null, () => api.itemDetail(open!.id), { revalidateOnFocus: false })
  if (!items.data) return <div className="skeleton h-64" />
  if (!items.data.length) return <EmptyState title="No menu items">Create items on the Menu page first.</EmptyState>
  return (
    <section className="card space-y-3 p-5">
      <p className="text-sm text-muted">Names, prices and availability are edited on the <Link href="/menu" className="font-bold underline">Menu page</Link>. Set app-only details here.</p>
      <ul className="divide-y divide-line">
        {items.data.map((i) => (
          <li key={i.id} className="flex items-center justify-between py-2 text-sm font-semibold">{i.name}<Button tone="plain" onClick={() => setOpen(i)}>Photo, prep and options</Button></li>
        ))}
      </ul>
      {open && (
        <Modal open title={open.name} onClose={() => setOpen(null)}>
          {detail.data ? <Editor key={open.id} id={open.id} initial={detail.data} onClose={() => { setOpen(null); detail.mutate() }} /> : <div className="skeleton h-40" />}
        </Modal>
      )}
    </section>
  )
}
