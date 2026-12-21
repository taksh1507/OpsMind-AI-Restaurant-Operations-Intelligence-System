import Link from 'next/link'
import { ChevronRight } from 'lucide-react'
import { formatRupee } from '@/lib/format-utils'
import type { SalesSummary } from '@/lib/analytics-api'

/** Dark panel with a lime ring. The measure is gross margin; no composite score is invented. */
export function PerformancePanel({ metrics, periodEnd }: { metrics?: SalesSummary['metrics']; periodEnd?: string }) {
  const margin = metrics ? Math.max(0, Math.min(100, metrics.profit_margin_percent)) : 0
  const r = 70, c = 2 * Math.PI * r
  return (
    <section className="card-dark on-dark flex h-full flex-col p-6">
      <Link href="/sales" className="flex items-start justify-between gap-2">
        <div><h2 className="text-xl font-extrabold">Gross margin</h2><p className="text-sm text-white/60">Revenue left after menu costs</p></div>
        <ChevronRight aria-label="Open sales detail" className="mt-1 text-white/60" />
      </Link>
      <div className="my-5 flex justify-center">
        {!metrics ? <div className="skeleton size-44 !rounded-full opacity-20" /> : (
          <div className="relative size-44" role="img" aria-label={`Gross margin ${margin.toFixed(1)} percent`}>
            <svg viewBox="0 0 180 180" className="size-full -rotate-90">
              <circle cx="90" cy="90" r={r} fill="none" stroke="rgb(255 255 255 / 0.12)" strokeWidth="14" />
              <circle cx="90" cy="90" r={r} fill="none" stroke="var(--lime)" strokeWidth="14" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - margin / 100)} className="transition-[stroke-dashoffset] duration-700 motion-reduce:transition-none" />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center"><span className="font-data text-4xl font-extrabold">{margin.toFixed(1)}<span className="text-xl text-white/60">%</span></span></div>
          </div>
        )}
      </div>
      <dl className="mt-auto grid grid-cols-2 gap-3 text-sm">
        {[['Revenue', metrics && formatRupee(metrics.total_revenue_inr)], ['Menu cost', metrics && formatRupee(metrics.cost_of_goods_sold_inr)], ['Gross profit', metrics && formatRupee(metrics.total_profit_inr)], ['Items sold', metrics?.total_items_sold]].map(([k, v]) => (
          <div key={String(k)} className="rounded-2xl bg-white/10 px-3 py-2"><dt className="text-xs text-white/60">{k}</dt><dd className="font-data font-extrabold">{v ?? '—'}</dd></div>
        ))}
      </dl>
      <p className="mt-4 text-xs text-white/50">(Revenue − menu cost) ÷ revenue, using current menu costs. Excludes tax and overheads.{periodEnd ? ` Data through ${periodEnd.slice(0, 10)}.` : ''}</p>
    </section>
  )
}
