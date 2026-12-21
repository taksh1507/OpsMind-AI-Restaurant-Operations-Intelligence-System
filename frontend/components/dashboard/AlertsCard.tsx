import { AlertOctagon, AlertTriangle, CheckCircle2, Info } from 'lucide-react'
import type { SalesSummary } from '@/lib/analytics-api'
import type { TrainingJob } from '@/hooks/useDashboardData'

type Severity = 'critical' | 'warning' | 'info'
interface Alert { severity: Severity; text: string }

/** Alerts derived only from facts we have: period comparisons, empty data and model-training status. */
export function buildAlerts(m: SalesSummary['metrics'] | undefined, job: TrainingJob | undefined, modelMissing: boolean): Alert[] {
  const out: Alert[] = []
  if (m) {
    if (m.transaction_count === 0) out.push({ severity: 'info', text: 'No sales recorded in this period.' })
    if (typeof m.revenue_change === 'number' && m.revenue_change < 0) out.push({ severity: 'warning', text: `Revenue is ${Math.round(Math.abs(m.revenue_change) * 10) / 10}% below the previous period.` })
    if (typeof m.profit_change === 'number' && m.profit_change < 0) out.push({ severity: 'warning', text: `Gross profit is ${Math.round(Math.abs(m.profit_change) * 10) / 10}% below the previous period.` })
  }
  if (job?.status === 'failed') out.push({ severity: 'critical', text: `Last model training failed${job.error ? `: ${job.error}` : '.'}` })
  else if (modelMissing) out.push({ severity: 'info', text: 'No forecasting model report yet. Run retraining on the Model Performance page.' })
  return out
}

const STYLE = {
  critical: { icon: AlertOctagon, label: 'Critical', cls: 'bg-white/20' },
  warning: { icon: AlertTriangle, label: 'Warning', cls: 'bg-white/20' },
  info: { icon: Info, label: 'Notice', cls: 'bg-white/20' },
} as const

export function AlertsCard({ alerts, loading }: { alerts: Alert[]; loading: boolean }) {
  const hot = alerts.some((a) => a.severity !== 'info')
  return (
    <section className={`animate-rise rounded-3xl p-5 shadow-card ${hot ? 'bg-[#E85858] text-white' : 'card'}`}>
      <h2 className="text-xl font-extrabold">Operations alerts</h2>
      <p className={`font-data text-4xl font-extrabold ${hot ? '' : 'text-foreground'}`}>{loading ? '—' : alerts.length}<span className={`ml-2 text-sm font-semibold ${hot ? 'text-white/80' : 'text-muted'}`}>active</span></p>
      <ul className="mt-3 space-y-2">
        {!loading && alerts.length === 0 && <li className="flex items-center gap-2 text-sm text-muted"><CheckCircle2 size={16} className="text-success" aria-hidden />Nothing needs attention right now.</li>}
        {alerts.map((a, i) => { const S = STYLE[a.severity]; return (
          <li key={i} className={`flex items-start gap-3 rounded-2xl px-3 py-2 text-sm ${hot ? S.cls : 'bg-surface-2'}`}>
            <S.icon size={16} className="mt-0.5 shrink-0" aria-hidden /><span><span className="font-bold">{S.label}: </span>{a.text}</span>
          </li>) })}
      </ul>
    </section>
  )
}
