'use client'

import { useState, type FormEvent } from 'react'
import { UploadCloud } from 'lucide-react'
import { EmptyState } from '@/components/ui/States'
import axios from 'axios'
import apiClient from '@/lib/api-client'
import { useUserRole } from '@/hooks/useUserRole'

interface ImportResult {
  rows_inserted: number
  items_matched: number
  menu_items_created?: string[]
  orders_skipped: number
  validation_errors: { row: number; errors: string[] }[]
}

export default function ImportSalesPage() {
  const { canManage, loading } = useUserRole()
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [createItems, setCreateItems] = useState(true)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ImportResult | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setResult(null)
    if (!file || !file.name.toLowerCase().endsWith('.csv')) { setError('Choose a CSV file.'); return }
    if (file.size > 5 * 1024 * 1024) { setError('The CSV must be 5 MB or smaller.'); return }
    setBusy(true)
    setError('')
    const body = new FormData()
    body.append('file', file)
    body.append('create_missing_items', String(createItems))
    try {
      const response = await apiClient.post<ImportResult>('/data/upload-sales', body, {
        headers: { 'Content-Type': undefined }, timeout: 60000,
      })
      setResult(response.data)
    } catch (failure: unknown) {
      const detail: unknown = axios.isAxiosError(failure) ? failure.response?.data?.detail : undefined
      setError(typeof detail === 'string' ? detail : 'Import failed. Please try again.')
    } finally { setBusy(false) }
  }

  if (loading) return <div className="skeleton h-40 max-w-4xl !rounded-3xl" />
  if (!canManage) return <EmptyState title="Managers and owners only">Only managers and owners can import sales.</EmptyState>
  return <div className="max-w-4xl space-y-6">
    <div>
      <h1 className="text-3xl font-extrabold">Import sales</h1>
      <p className="mt-1 text-muted">Upload historical orders in INR. Use your existing menu item names and a stable order ID from your sales system.</p>
    </div>
    <form onSubmit={submit} className="card space-y-4 p-5 sm:p-6">
      <label className="flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-line px-6 py-10 text-center transition-colors hover:border-charcoal focus-within:border-charcoal">
        <span className="flex size-12 items-center justify-center rounded-full bg-lime text-charcoal"><UploadCloud size={22} aria-hidden /></span>
        <span className="font-bold">{file ? file.name : 'Choose a CSV file'}</span>
        <span className="text-sm text-muted">{file ? `${(file.size / 1024).toFixed(1)} KB` : 'Up to 5 MB and 10,000 rows. Dates are UTC; save as UTF-8.'}</span>
        <input className="sr-only" type="file" accept=".csv,text/csv" disabled={busy}
          onChange={event => { setFile(event.target.files?.[0] ?? null); setError(''); setResult(null) }} />
      </label>
      <label className="flex items-start gap-3 text-sm"><input type="checkbox" className="mt-1 size-4 accent-[#191B19]" checked={createItems} disabled={busy} onChange={event => setCreateItems(event.target.checked)} /><span><span className="font-bold">Add menu items that don&apos;t exist yet</span><br /><span className="text-muted">New items use the CSV price and an estimated cost of 40% (edit it on the Menu page). Turn off to reject unknown items instead.</span></span></label>
      <div className="flex flex-wrap items-center gap-3">
        <button disabled={busy || !file} className="rounded-full bg-accent px-6 py-2.5 font-bold text-charcoal disabled:opacity-50">{busy ? 'Importing…' : 'Import sales'}</button>
        <a className="text-sm font-bold text-accent-ink underline" href="/sales-import-template.csv" download>Download CSV template</a>
      </div>
      {error && <p role="alert" className="rounded-xl border border-alert/40 bg-alert/10 p-3 text-sm font-semibold">{error}</p>}
    </form>
    {result && <section aria-live="polite" className="card space-y-3 p-5 sm:p-6">
      <h2 className="text-xl font-extrabold">Import results</h2>
      {!!result.menu_items_created?.length && <p className="rounded-xl bg-surface-2 p-3 text-sm"><b>{result.menu_items_created.length} menu items added:</b> {result.menu_items_created.join(', ')}. Review their cost prices on the Menu page.</p>}
      <div className="grid gap-3 sm:grid-cols-3">
        {[['Orders imported', result.rows_inserted], ['Lines matched', result.items_matched], ['Orders skipped', result.orders_skipped]].map(([k, v]) => <div key={k} className="rounded-2xl bg-surface-2 p-3"><p className="text-xs text-muted">{k}</p><p className="font-data text-2xl font-extrabold">{v}</p></div>)}
      </div>
      {result.validation_errors.length > 0 && <div className="scroll-x"><table className="w-full min-w-[420px] text-left text-sm"><thead><tr className="border-b border-line text-muted"><th className="py-2 pr-4 font-semibold">Data row</th><th className="py-2 font-semibold">Issue</th></tr></thead><tbody>
        {result.validation_errors.map((issue, index) => <tr key={`${issue.row}-${index}`} className="border-b border-line/60 last:border-0"><td className="py-2 pr-4 align-top font-bold">{issue.row}</td><td className="py-2">{issue.errors.join('; ')}</td></tr>)}
      </tbody></table></div>}
    </section>}
    <details className="card p-5 text-sm sm:p-6">
      <summary className="cursor-pointer font-extrabold">File format and rules</summary>
      <div className="mt-3 space-y-2 text-muted">
        <p>Required: order_id, date, item_name, quantity, unit_price, total_amount, payment_method, tax_amount. customer_id is optional.</p>
        <p>Repeat the order subtotal, tax, payment method, date and customer on each line. The subtotal must equal the sum of line prices × quantities. Tax is an INR amount, not a percentage.</p>
        <p>Up to 100 lines per order and 1,000 units per line.</p>
        <p>Exact retries are skipped. Reusing an order ID with different content is rejected. One invalid line rejects the whole order; other valid orders are imported.</p>
        <p>Replace the example item names before uploading. Older exports need the new columns; check for orders already imported before these retry safeguards were added.</p>
      </div>
    </details>
  </div>
}
