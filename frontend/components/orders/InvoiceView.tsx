import { formatRupee } from '@/lib/format-utils'
import type { InvoiceData } from '@/lib/orders-api'

const PAYMENT: Record<string, string> = { cash: 'Cash', upi: 'UPI', card: 'Card', digital_wallet: 'Wallet', bank_transfer: 'Bank transfer' }

/** The bill, generated in the app. Used by staff (/invoice/[id]) and the customer's tracking page. */
export function InvoiceView({ invoice }: { invoice: InvoiceData }) {
  const when = new Date(invoice.issued_at).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' })
  return (
    <article className="card space-y-4 p-6" aria-label="Invoice">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-4">
        <div>
          <h2 className="text-xl font-extrabold">{invoice.restaurant_name}</h2>
          <p className="text-sm text-muted">Tax invoice</p>
        </div>
        <div className="text-right text-sm">
          <p className="font-data font-bold">{invoice.invoice_number}</p>
          <p className="text-muted">{when}</p>
        </div>
      </header>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4">
        <div><dt className="text-muted">Token</dt><dd className="font-data font-bold">{invoice.token ?? '—'}</dd></div>
        <div><dt className="text-muted">Order</dt><dd className="font-semibold">{invoice.order_type === 'takeaway' ? 'Takeaway' : `Dine-in · Table ${invoice.table_number ?? '—'}`}</dd></div>
        <div><dt className="text-muted">Customer</dt><dd className="font-semibold">{invoice.customer_name ?? '—'}</dd></div>
        <div><dt className="text-muted">Paid by</dt><dd className="font-semibold">{PAYMENT[invoice.payment_method.toLowerCase()] ?? invoice.payment_method}</dd></div>
      </dl>
      <table className="w-full text-sm">
        <thead><tr className="border-b border-line text-left text-muted"><th className="py-2 font-semibold">Item</th><th className="py-2 text-right font-semibold">Qty</th><th className="py-2 text-right font-semibold">Price</th><th className="py-2 text-right font-semibold">Amount</th></tr></thead>
        <tbody>{invoice.items.map((i, k) => (
          <tr key={k} className="border-b border-line/60 last:border-0">
            <td className="py-2 pr-2 font-semibold">{i.name}</td><td className="py-2 text-right font-data">{i.quantity}</td>
            <td className="py-2 text-right font-data">{formatRupee(Number(i.unit_price))}</td><td className="py-2 text-right font-data">{formatRupee(Number(i.line_total))}</td>
          </tr>))}</tbody>
      </table>
      <dl className="ml-auto w-full max-w-xs space-y-1 text-sm">
        <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd className="font-data">{formatRupee(Number(invoice.subtotal))}</dd></div>
        <div className="flex justify-between"><dt className="text-muted">Tax ({Number(invoice.tax_rate_percent)}%)</dt><dd className="font-data">{formatRupee(Number(invoice.tax_amount))}</dd></div>
        <div className="flex justify-between border-t border-line pt-2 text-base font-extrabold"><dt>Total</dt><dd className="font-data">{formatRupee(Number(invoice.total))}</dd></div>
      </dl>
    </article>
  )
}
