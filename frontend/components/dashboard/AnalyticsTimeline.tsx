'use client'
import { useState } from 'react'
import { Moon, Sparkles, Sunrise, Utensils } from 'lucide-react'
import apiClient from '@/lib/api-client'
import { extractApiError } from '@/lib/menu-api'
import { formatRupee } from '@/lib/format-utils'
import type { HourlySales } from '@/hooks/useDashboardData'
import { ErrorState } from '@/components/ui/States'

const PARTS = [
  { key: 'breakfast', label: 'Breakfast', hours: [6, 11], icon: Sunrise },
  { key: 'lunch', label: 'Lunch', hours: [11, 16], icon: Utensils },
  { key: 'dinner', label: 'Dinner', hours: [16, 22], icon: Moon },
] as const

interface Forecast { predictions: Record<string, number>; confidence: { confidence_level: string; combined_score: number } }

function Bars({ values }: { values: number[] }) {
  const max = Math.max(...values, 0)
  return (
    <div className="flex h-14 items-end justify-between gap-1.5" aria-hidden>
      {values.map((v, i) => <span key={i} className="max-w-9 flex-1 rounded-t-md bg-charcoal" style={{ height: `${max ? Math.max((v / max) * 100, v > 0 ? 8 : 3) : 3}%`, opacity: v > 0 ? 1 : 0.15 }} />)}
    </div>
  )
}

/** Connected day-part cards built from real hourly sales (UTC), plus an on-demand AI forecast card. */
export function AnalyticsTimeline({ hourly }: { hourly?: HourlySales }) {
  const [forecast, setForecast] = useState<Forecast | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const generate = async () => {
    setBusy(true); setError(null)
    try { setForecast((await apiClient.get<Forecast>('/analytics/forecast?days=14', { timeout: 60_000 })).data) }
    catch (e) { setError(extractApiError(e)) }
    finally { setBusy(false) }
  }
  const total = hourly?.hours.reduce((s, h) => s + h.revenue, 0) ?? 0

  return (
    <section aria-label="Day parts" className="relative">
      <div aria-hidden className="absolute left-0 right-0 top-[22px] hidden h-0.5 bg-lime lg:block" />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {PARTS.map(({ key, label, hours: [from, to], icon: Icon }) => {
          const slice = hourly?.hours.filter((h) => h.hour >= from && h.hour < to) ?? []
          const revenue = slice.reduce((s, h) => s + h.revenue, 0)
          const orders = slice.reduce((s, h) => s + h.transactions, 0)
          return (
            <div key={key} className="relative pt-0 lg:pt-0">
              <span className="relative z-10 mb-3 flex size-11 items-center justify-center rounded-full bg-lime text-charcoal shadow-card"><Icon size={20} aria-hidden /></span>
              <article className="card p-5">
                <div className="flex items-center justify-between"><h3 className="text-lg font-extrabold">{label}</h3><span className="rounded-full bg-surface-2 px-2 py-0.5 text-[11px] font-bold">Actual</span></div>
                <p className="text-xs text-muted">{String(from).padStart(2, '0')}:00 – {String(to).padStart(2, '0')}:00 UTC</p>
                {!hourly ? <div className="skeleton mt-4 h-24" /> : (
                  <>
                    <div className="mt-4"><Bars values={slice.map((h) => h.revenue)} /></div>
                    <p className="font-data mt-3 text-2xl font-extrabold">{formatRupee(revenue)}</p>
                    <dl className="mt-2 grid grid-cols-2 gap-2 text-sm">
                      <div><dt className="text-muted">Orders</dt><dd className="font-data font-bold">{orders}</dd></div>
                      <div><dt className="text-muted">Avg. order</dt><dd className="font-data font-bold">{orders ? formatRupee(revenue / orders) : '—'}</dd></div>
                    </dl>
                    <p className="mt-2 text-xs text-muted">{total ? `${Math.round((revenue / total) * 100)}% of the day's sales` : 'No sales on this day'}</p>
                  </>
                )}
              </article>
            </div>
          )
        })}
        <div className="relative">
          <span className="relative z-10 mb-3 flex size-11 items-center justify-center rounded-full bg-charcoal text-lime shadow-card"><Sparkles size={20} aria-hidden /></span>
          <article className="card-dark border border-dashed border-lime/50 p-5">
            <div className="flex items-center justify-between"><h3 className="text-lg font-extrabold">Forecast</h3><span className="rounded-full bg-lime px-2 py-0.5 text-[11px] font-bold text-charcoal">Predicted</span></div>
            <p className="text-xs text-white/60">Next 3 days · AI estimate</p>
            {forecast ? (
              <>
                <ul className="mt-4 space-y-2">
                  {Object.values(forecast.predictions).map((v, i) => (
                    <li key={i} className="flex items-center justify-between text-sm"><span className="text-white/70">Day +{i + 1}</span><span className="font-data font-extrabold text-lime">{formatRupee(v)}</span></li>
                  ))}
                </ul>
                <p className="mt-3 text-xs text-white/60">Confidence: {forecast.confidence.confidence_level} ({forecast.confidence.combined_score}%)</p>
              </>
            ) : error ? <div className="mt-3"><ErrorState message={error} onRetry={generate} /></div> : (
              <>
                <p className="mt-4 text-sm text-white/70">Generated on request from your recent sales; each run uses your AI quota.</p>
                <button type="button" onClick={generate} disabled={busy} className="mt-4 w-full rounded-full bg-lime py-2.5 text-sm font-bold text-charcoal disabled:opacity-60">{busy ? 'Generating…' : 'Generate forecast'}</button>
              </>
            )}
          </article>
        </div>
      </div>
    </section>
  )
}
