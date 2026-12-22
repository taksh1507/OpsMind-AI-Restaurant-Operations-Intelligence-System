'use client'
import { useState } from 'react'
import { redirect } from 'next/navigation'
import { Banknote, Percent, Receipt, ShoppingBag } from 'lucide-react'
import { MetricCard } from '@/components/ui/StatCard'
import { ErrorState } from '@/components/ui/States'
import { useAuth } from '@/hooks/useAuth'
import { useUserRole } from '@/hooks/useUserRole'
import { useDashboardData } from '@/hooks/useDashboardData'
import { StaffHome } from '@/components/dashboard/StaffHome'
import { formatPercentage, formatRupee } from '@/lib/format-utils'
import { FilterBar } from '@/components/dashboard/FilterBar'
import { RestaurantCard } from '@/components/dashboard/RestaurantCard'
import { AnalyticsTimeline } from '@/components/dashboard/AnalyticsTimeline'
import { PerformancePanel } from '@/components/dashboard/PerformancePanel'
import { AlertsCard, buildAlerts } from '@/components/dashboard/AlertsCard'
import { RecommendationsCard } from '@/components/dashboard/RecommendationsCard'
import { DataHealthCard } from '@/components/dashboard/DataHealthCard'
import { rangeFor, type DateRange, type PeriodKey } from '@/components/dashboard/periods'

export default function Home() {
  const { isAuthenticated } = useAuth()
  const { role, canManage, loading: roleLoading } = useUserRole()
  const [period, setPeriod] = useState<PeriodKey>('30d')
  const [range, setRange] = useState<DateRange>(() => rangeFor('30d'))
  const { summary, hourly, recs, jobs, model } = useDashboardData(range, canManage)
  if (isAuthenticated === null || roleLoading) return null
  if (role === 'chef') redirect('/kitchen') // kitchen accounts only use the order board
  // Staff cannot read analytics (the API returns 403), so they get a view built only from data they may see.
  if (!canManage) return <StaffHome />

  const m = summary.data?.metrics
  const modelMissing = !!model.error
  const alerts = buildAlerts(m, jobs.data?.[0], modelMissing)
  const aov = m && m.transaction_count ? m.total_revenue_inr / m.transaction_count : null
  const loading = summary.isLoading

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 xl:flex-row xl:items-stretch">
        <div className="xl:w-[340px] xl:shrink-0"><RestaurantCard /></div>
        <div className="grid flex-1 grid-cols-2 gap-3 lg:grid-cols-4">
          {loading || !m ? Array.from({ length: 4 }).map((_, i) => <div key={i} className="skeleton h-[118px] !rounded-3xl" />) : (
            <>
              <MetricCard title="Revenue" value={formatRupee(m.total_revenue_inr)} change={m.revenue_change} icon={<Banknote size={18} />} />
              <MetricCard title="Orders" value={m.transaction_count} icon={<ShoppingBag size={18} />} description={`${m.total_items_sold} items sold`} />
              <MetricCard title="Average order" value={aov === null ? '—' : formatRupee(aov)} icon={<Receipt size={18} />} />
              <MetricCard title="Gross profit" value={formatRupee(m.total_profit_inr)} change={m.profit_change} icon={<Percent size={18} />} description={`${formatPercentage(m.profit_margin_percent)} margin`} />
            </>
          )}
        </div>
      </div>

      <FilterBar period={period} range={range}
        onPeriod={(k) => { setPeriod(k); setRange(rangeFor(k)) }}
        onCustom={(r) => { setPeriod('custom'); setRange(r) }} />

      {summary.error && <ErrorState message="Unable to load dashboard data." onRetry={() => summary.mutate()} />}

      <div className="grid gap-5 2xl:grid-cols-[1fr_360px]">
        <div className="min-w-0 space-y-2">
          <h2 className="text-sm font-bold text-muted">Day parts · {hourly.data?.date ?? range.end} (UTC)</h2>
          {hourly.error ? <ErrorState message="Unable to load hourly sales." onRetry={() => hourly.mutate()} /> : <AnalyticsTimeline hourly={hourly.data} />}
        </div>
        <PerformancePanel metrics={m} periodEnd={range.end} />
      </div>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        <AlertsCard alerts={alerts} loading={loading} />
        {canManage && <RecommendationsCard items={recs.data} loading={recs.isLoading} error={!!recs.error} />}
        <DataHealthCard metrics={m} job={jobs.data?.[0]} model={model.data} modelMissing={modelMissing} canManage={canManage} />
      </div>

      <p className="hidden rounded-full bg-surface px-5 py-3 text-sm text-muted lg:block">
        Period {range.start} to {range.end} (UTC, inclusive) · {m ? `${m.transaction_count} sales records` : 'loading'} · refreshes every minute · amounts in INR, excluding tax
      </p>
    </div>
  )
}
