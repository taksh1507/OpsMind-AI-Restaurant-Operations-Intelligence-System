'use client'
import useSWR from 'swr'
import { analyticsFetcher, type SalesSummary } from '@/lib/analytics-api'
import type { DateRange } from '@/components/dashboard/periods'

export interface HourlySales { date: string; hours: { hour: number; revenue: number; transactions: number }[] }
export interface Recommendation { id: number; category: string; content: string; status: string }
export interface TrainingJob { job_id: string; status: string; error: string | null; finished_at: string | null; created_at: string | null }
export interface BacktestSummary { xgboost_mae: number; naive_mae: number; stability_ratio: number }

const opts = { revalidateOnFocus: false, shouldRetryOnError: false } as const

/** All dashboard data comes from existing endpoints. Manager-only data is skipped for staff. */
export function useDashboardData(range: DateRange, canManage: boolean) {
  const summary = useSWR<SalesSummary>(canManage ? `/analytics/summary?start_date=${range.start}&end_date=${range.end}` : null, analyticsFetcher, { ...opts, refreshInterval: 60_000 })
  const hourly = useSWR<HourlySales>(canManage ? `/analytics/hourly-sales?analysis_date=${range.end}` : null, analyticsFetcher, opts)
  const recs = useSWR<Recommendation[]>(canManage ? '/recommendations?status_filter=Pending&limit=3' : null, analyticsFetcher, opts)
  const jobs = useSWR<TrainingJob[]>(canManage ? '/ml/jobs?limit=1' : null, analyticsFetcher, opts)
  const model = useSWR<BacktestSummary>(canManage ? '/analytics/model-performance' : null, analyticsFetcher, opts)
  return { summary, hourly, recs, jobs, model }
}
