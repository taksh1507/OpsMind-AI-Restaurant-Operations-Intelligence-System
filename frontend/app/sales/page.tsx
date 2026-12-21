'use client'
import useSWR from 'swr'
import { StatCard } from '@/components/ui'
import { ErrorState } from '@/components/ui/States'
import { analyticsFetcher, type SalesSummary } from '@/lib/analytics-api'
import { formatRupee, formatPercentage } from '@/lib/format-utils'

interface Hourly { date: string; hours: { hour: number; revenue: number; transactions: number }[] }
interface Daily { daily_trends: { date: string; revenue: number; cost: number }[] }
export default function SalesPage() {
  const { data: summary, error: summaryError } = useSWR<SalesSummary>('/analytics/summary', analyticsFetcher, { refreshInterval: 60000 })
  const { data: hourly, error: hourlyError } = useSWR<Hourly>('/analytics/hourly-sales', analyticsFetcher, { refreshInterval: 60000 })
  const { data: daily, error: dailyError } = useSWR<Daily>('/analytics/daily-trends?days=7', analyticsFetcher, { refreshInterval: 60000 })
  if (summaryError || hourlyError || dailyError) return <ErrorState message="Unable to load sales analytics. Please try again." />
  if (!summary || !hourly || !daily) return <div className="space-y-4"><div className="skeleton h-10 w-64" /><div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map(i => <div key={i} className="skeleton h-28 !rounded-3xl" />)}</div></div>
  const metrics = summary.metrics
  const maxRevenue = Math.max(1, ...hourly.hours.map(hour => hour.revenue))
  return <div className="space-y-6">
    <h1 className="text-3xl font-extrabold">Sales analytics</h1>
    <p className="text-cream-dim">Last 30 days · INR · sales exclude tax. Refreshes every minute.</p>
    <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-4">
      <StatCard title="Revenue" value={formatRupee(metrics.total_revenue_inr)} change={metrics.revenue_change ?? undefined} description="vs previous equal period" />
      <StatCard title="Average order value" value={formatRupee(metrics.transaction_count ? metrics.total_revenue_inr / metrics.transaction_count : 0)} />
      <StatCard title="Completed orders" value={metrics.transaction_count} />
      <StatCard title="Estimated COGS ratio" value={formatPercentage(metrics.total_revenue_inr ? metrics.cost_of_goods_sold_inr / metrics.total_revenue_inr * 100 : 0)} description="Uses current menu costs" />
    </div>
    {metrics.transaction_count === 0 && <p>No recorded sales in this period.</p>}
    <section className="card space-y-3 p-5 sm:p-6"><h2 className="text-xl font-extrabold">Hourly sales · {hourly.date} UTC</h2>
      {!hourly.hours.some(hour => hour.transactions) && <p>No sales recorded today.</p>}
      {hourly.hours.map(hour => <div key={hour.hour}><div className="flex justify-between text-sm"><span>{String(hour.hour).padStart(2, '0')}:00</span><span>{formatRupee(hour.revenue)} · {hour.transactions} orders</span></div><div className="h-2 rounded bg-surface-2"><div className="h-2 rounded bg-charcoal" style={{ width: `${hour.revenue / maxRevenue * 100}%` }} /></div></div>)}
    </section>
    <section className="card p-5 sm:p-6"><h2 className="mb-3 text-xl font-extrabold">Daily sales · past 7 days (UTC)</h2>
      {daily.daily_trends.length ? <div className="scroll-x"><table className="w-full min-w-[420px] text-left text-sm"><thead><tr className="border-b border-line text-muted"><th className="py-2 font-semibold">Date</th><th className="py-2 font-semibold">Revenue</th><th className="py-2 font-semibold">Estimated COGS</th></tr></thead><tbody>{daily.daily_trends.map(day => <tr key={day.date} className="border-b border-line/60 last:border-0"><td className="py-2.5">{day.date}</td><td className="font-data py-2.5 font-bold">{formatRupee(day.revenue)}</td><td className="font-data py-2.5">{formatRupee(day.cost)}</td></tr>)}</tbody></table></div> : <p>No daily history available.</p>}
    </section>
  </div>
}
