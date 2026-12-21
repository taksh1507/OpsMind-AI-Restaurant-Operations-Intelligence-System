import Link from 'next/link'
import { ChevronRight } from 'lucide-react'
import type { SalesSummary } from '@/lib/analytics-api'
import type { BacktestSummary, TrainingJob } from '@/hooks/useDashboardData'

type Tone = 'ok' | 'warn' | 'none'
const DOT = { ok: 'bg-success', warn: 'bg-warning', none: 'bg-muted/50' } as const

export function DataHealthCard({ metrics, job, model, modelMissing, canManage }: { metrics?: SalesSummary['metrics']; job?: TrainingJob; model?: BacktestSummary; modelMissing: boolean; canManage: boolean }) {
  const rows: { name: string; status: string; tone: Tone }[] = [
    { name: 'Sales records', status: metrics ? (metrics.transaction_count ? `${metrics.transaction_count} in period` : 'None in period') : 'Loading', tone: metrics?.transaction_count ? 'ok' : 'warn' },
  ]
  if (canManage) {
    rows.push({ name: 'Forecast model', status: model ? `Ready · MAE ${model.xgboost_mae}` : modelMissing ? 'Not trained yet' : 'Loading', tone: model ? 'ok' : 'none' })
    rows.push({ name: 'Last training', status: job ? `${job.status}${job.finished_at ? ` · ${job.finished_at.slice(0, 10)}` : ''}` : 'Never run', tone: job?.status === 'succeeded' || job?.status === 'completed' ? 'ok' : job?.status === 'failed' ? 'warn' : 'none' })
  }
  return (
    <section className="card animate-rise p-5">
      <Link href={canManage ? '/model-performance' : '/'} className="flex items-center justify-between"><h2 className="text-xl font-extrabold">Data health</h2>{canManage && <ChevronRight aria-label="Open model performance" className="text-muted" />}</Link>
      <p className="text-sm text-muted">Status of your data and models</p>
      <ul className="mt-3 divide-y divide-line">
        {rows.map((r) => (
          <li key={r.name} className="flex items-center justify-between gap-3 py-2.5 text-sm">
            <span className="font-semibold">{r.name}</span>
            <span className="flex items-center gap-2 text-muted"><span className={`size-2 rounded-full ${DOT[r.tone]}`} aria-hidden />{r.status}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
