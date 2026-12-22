'use client'

import useSWR from 'swr'
import { useParams } from 'next/navigation'
import { Printer } from 'lucide-react'
import { fetchInvoice } from '@/lib/orders-api'
import { InvoiceView } from '@/components/orders/InvoiceView'
import { ErrorState } from '@/components/ui/States'

export default function InvoicePage() {
  const { id } = useParams<{ id: string }>()
  const { data, error, isLoading, mutate } = useSWR(id ? `invoice-${id}` : null, () => fetchInvoice(Number(id)), { revalidateOnFocus: false })
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <style>{'@media print{header,nav,aside,.no-print{display:none!important}main{padding:0!important}.card{box-shadow:none!important;border:0!important}}'}</style>
      <div className="no-print flex items-center justify-between">
        <h1 className="text-3xl font-extrabold">Invoice</h1>
        <button type="button" onClick={() => window.print()} disabled={!data} className="flex items-center gap-2 rounded-full bg-accent px-5 py-2.5 font-bold text-charcoal disabled:opacity-50"><Printer size={16} aria-hidden />Print</button>
      </div>
      {error ? <ErrorState message="Unable to load this invoice." onRetry={() => mutate()} />
        : isLoading || !data ? <div className="skeleton h-72" /> : <InvoiceView invoice={data} />}
    </div>
  )
}
