'use client'

import { useState } from 'react'
import useSWR from 'swr'
import apiClient from '@/lib/api-client'
import { useAuth } from '@/hooks/useAuth'
import { showToast } from '@/hooks/useWebSocket'
import { DashboardSkeleton } from '@/components/ui'
import {
  TrendingUp,
  LineChart,
  Play,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Calendar,
  Zap,
  BarChart3,
  RefreshCw
} from 'lucide-react'

// SWR fetcher
const fetcher = async (url: string) => {
  const res = await apiClient.get(url)
  return res.data
}

export default function ModelPerformancePage() {
  const { isAuthenticated } = useAuth()
  const { data, error, isLoading, mutate } = useSWR('/analytics/model-performance', fetcher, {
    revalidateOnFocus: false,
    shouldRetryOnError: false
  })
  const [isRetraining, setIsRetraining] = useState(false)

  // Trigger retraining
  const handleRetrain = async () => {
    setIsRetraining(true)
    showToast('Starting background model retraining and backtesting...', 'info')
    try {
      // Training runs as a background job: queue it, then poll until it finishes.
      const queued = await apiClient.post('/ml/retrain?model_type=all')
      const jobId = queued.data.job_id
      for (let attempt = 0; attempt < 300; attempt++) {
        await new Promise((resolve) => setTimeout(resolve, 2000))
        const { data: job } = await apiClient.get(`/ml/retrain/${jobId}`)
        if (job.status === 'succeeded') {
          showToast('Models successfully retrained and backtesting report updated!', 'success')
          mutate() // Refresh data
          return
        }
        if (job.status === 'failed') {
          showToast(job.error || 'Model retraining failed.', 'error')
          return
        }
      }
      showToast('Retraining is still running; check back shortly.', 'info')
    } catch (err: any) {
      console.error(err)
      const errMsg = err.response?.data?.detail || 'Failed to trigger model retraining.'
      showToast(errMsg, 'error')
    } finally {
      setIsRetraining(false)
    }
  }

  // Auth checking lifecycle
  if (isAuthenticated === null) {
    return <DashboardSkeleton />
  }

  // Loading skeleton
  if (isLoading) {
    return <DashboardSkeleton />
  }

  // Handle 404 or missing report error
  const is404 = error?.response?.status === 404
  if (error && !is404) {
    return (
      <div className="space-y-8">
        <div className="border-b border-line pb-6">
          <h1 className="font-display text-4xl font-bold text-foreground mb-1 flex items-center gap-3">
            <LineChart size={32} className="text-accent-ink" />
            Model Performance
          </h1>
          <p className="text-cream-dim">View forecasting evaluation and model calibration metrics</p>
        </div>
        <div className="p-6 rounded-xl border border-alert/30 bg-alert/10">
          <div className="flex items-start gap-3">
            <AlertCircle className="text-alert flex-shrink-0 mt-1" size={20} />
            <div>
              <h3 className="text-alert font-semibold mb-1">Failed to Load Performance Metrics</h3>
              <p className="text-alert text-sm">
                {error.message || 'An error occurred while loading performance metrics.'}
              </p>
              <button
                onClick={() => mutate()}
                className="mt-3 px-4 py-2 bg-red-600 hover:bg-red-700 text-white rounded-xl transition-colors text-sm font-display font-semibold tracking-wide"
              >
                Retry
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (is404 || !data) {
    return (
      <div className="space-y-8">
        <div className="border-b border-line pb-6">
          <h1 className="font-display text-4xl font-bold text-foreground mb-1 flex items-center gap-3">
            <LineChart size={32} className="text-accent-ink" />
            Model Performance
          </h1>
          <p className="text-cream-dim">View forecasting evaluation and model calibration metrics</p>
        </div>
        <div className="p-8 rounded-xl border border-line bg-surface/40  text-center max-w-2xl mx-auto space-y-6">
          <div className="mx-auto w-16 h-16 rounded-full bg-surface-2 flex items-center justify-center border border-line">
            <Zap className="text-accent-ink animate-pulse" size={28} />
          </div>
          <div className="space-y-2">
            <h2 className="text-2xl font-bold text-foreground">No Backtest Metrics Available</h2>
            <p className="text-cream-dim text-sm">
              Your forecasting model has not been trained yet, or has no historical performance logs.
              Run retraining to build your machine learning pipelines and calculate baseline benchmarking.
            </p>
          </div>
          <button
            onClick={handleRetrain}
            disabled={isRetraining}
            className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-accent hover:bg-accent-dim text-charcoal font-medium transition-all  disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isRetraining ? (
              <>
                <RefreshCw className="animate-spin" size={20} />
                Retraining Models...
              </>
            ) : (
              <>
                <Play size={20} />
                Retrain Models & Run Backtest
              </>
            )}
          </button>
        </div>
      </div>
    )
  }

  // Calculate lift percentage
  const lift = data.naive_mae > 0 ? ((data.naive_mae - data.xgboost_mae) / data.naive_mae) * 100 : 0
  const isLiftPositive = lift >= 0
  const isStable = data.stability_ratio < 0.20

  return (
    <div className="space-y-8 pb-12">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-line pb-6">
        <div>
          <h1 className="font-display text-4xl font-bold text-foreground mb-1 flex items-center gap-3">
            <LineChart size={32} className="text-accent-ink" />
            Model Performance
          </h1>
          <p className="text-cream-dim">View forecasting evaluation and model calibration metrics</p>
        </div>
        <div>
          <button
            onClick={handleRetrain}
            disabled={isRetraining}
            className="flex items-center gap-2 px-5 py-2.5 rounded-full bg-accent hover:bg-accent-dim text-charcoal font-bold transition-all  disabled:opacity-50 disabled:cursor-not-allowed text-sm font-semibold"
          >
            {isRetraining ? (
              <>
                <RefreshCw className="animate-spin" size={16} />
                Retraining...
              </>
            ) : (
              <>
                <RefreshCw size={16} />
                Retrain Models
              </>
            )}
          </button>
        </div>
      </div>

      {/* Plain-language accuracy (measured on this restaurant's own past weeks) */}
      {data.summary && (
        <div className="card-dark on-dark p-6 space-y-3">
          <h2 className="text-lg font-extrabold">How accurate is the forecast?</h2>
          {data.summary.typical_error_percent != null ? (
            <p className="text-base leading-relaxed">
              On your own sales, the model is typically off by about{' '}
              <b>{data.summary.typical_error_percent}%</b> per item per day
              {data.summary.naive_error_percent != null && (
                <> (guessing &quot;same as last week&quot; is off by {data.summary.naive_error_percent}%)</>
              )}
              .{' '}
              {data.summary.best_method === 'xgboost'
                ? 'It beats both simple methods, so it is used for your forecasts.'
                : data.summary.best_method === 'linear'
                  ? 'A simple trend line did better on your data, so the app uses the trend line instead of the ML model.'
                  : 'Repeating last week did better on your data, so the ML model is not used for your forecasts.'}
            </p>
          ) : (
            <p className="text-base">Not enough history to measure accuracy yet.</p>
          )}
          <p className="text-sm text-white/70">
            Measured by hiding each past week from the model and checking its guess against what actually sold
            ({data.summary.weeks_tested} weeks tested, {data.summary.data_days} days of sales on record).
          </p>
          {data.summary.warning && (
            <p role="alert" className="rounded-xl bg-warning/20 p-3 text-sm font-semibold">{data.summary.warning}</p>
          )}
        </div>
      )}

      {/* Summary Metrics Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* MAE Lift Card */}
        <div className="p-6 rounded-xl border border-line bg-surface/40  relative overflow-hidden group hover:border-accent/40 transition-all">
          <div className="absolute top-0 right-0 p-4 opacity-10 text-accent-ink group-hover:scale-110 transition-transform">
            <TrendingUp size={64} />
          </div>
          <p className="text-sm font-display font-semibold tracking-wide text-cream-dim tracking-tightr">Overall MAE Lift</p>
          <div className="mt-2 flex items-baseline gap-2">
            <span className={`text-3xl font-extrabold ${isLiftPositive ? 'text-success' : 'text-alert'}`}>
              {isLiftPositive ? '+' : ''}{lift.toFixed(1)}%
            </span>
            <span className="text-xs text-cream-dim">improvement</span>
          </div>
          <p className="text-xs text-cream-dim mt-2">
            XGBoost Forecaster average MAE of <span className="text-cream-dim font-semibold">{data.xgboost_mae}</span> vs. Naive baseline of <span className="text-cream-dim font-semibold">{data.naive_mae}</span>.
          </p>
        </div>

        {/* Stability Check Card */}
        <div className="p-6 rounded-xl border border-line bg-surface/40  relative overflow-hidden group hover:border-accent/40 transition-all">
          <div className="absolute top-0 right-0 p-4 opacity-10 text-accent-ink group-hover:scale-110 transition-transform">
            <Zap size={64} />
          </div>
          <p className="text-sm font-display font-semibold tracking-wide text-cream-dim tracking-tightr">Stability Check</p>
          <div className="mt-2 flex items-center gap-2">
            {isStable ? (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-success/20 text-success border border-success/30">
                <CheckCircle2 size={14} /> PASSED
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-alert/20 text-alert border border-alert/30">
                <XCircle size={14} /> FAILED
              </span>
            )}
            <span className="text-2xl font-bold text-foreground">{(data.stability_ratio * 100).toFixed(1)}%</span>
          </div>
          <p className="text-xs text-cream-dim mt-2">
            Stability ratio measures MAE variance. Current ratio is <span className="text-cream-dim font-semibold">{(data.stability_ratio).toFixed(4)}</span> (target threshold &lt; 0.2000).
          </p>
        </div>

        {/* RMSE Performance Card */}
        <div className="p-6 rounded-xl border border-line bg-surface/40  relative overflow-hidden group hover:border-accent/40 transition-all">
          <div className="absolute top-0 right-0 p-4 opacity-10 text-accent-ink group-hover:scale-110 transition-transform">
            <BarChart3 size={64} />
          </div>
          <p className="text-sm font-display font-semibold tracking-wide text-cream-dim tracking-tightr">Model RMSE</p>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-electric-300">{data.xgboost_rmse}</span>
            <span className="text-xs text-cream-dim">avg error scale</span>
          </div>
          <p className="text-xs text-cream-dim mt-2">
            Measures penalty on large outliers. XGBoost RMSE is <span className="text-cream-dim font-semibold">{data.xgboost_rmse}</span>, indicating highly consistent predictions.
          </p>
        </div>
      </div>

      {/* Week-by-Week Backtest Report Table */}
      <div className="border border-line rounded-xl bg-surface/40  overflow-hidden">
        <div className="p-6 border-b border-accent/10 flex items-center justify-between">
          <h2 className="text-xl font-bold text-foreground flex items-center gap-2">
            <Calendar size={20} className="text-accent-ink" />
            Weekly Backtest Performance Logs
          </h2>
          <span className="text-xs text-cream-dim font-mono">Last 8 Windows Evaluated</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-background/40 border-b border-accent/10 text-cream-dim text-xs font-semibold tracking-tightr">
                <th className="px-6 py-4">Week</th>
                <th className="px-6 py-4">Date Range</th>
                <th className="px-6 py-4 text-right">Naive MAE</th>
                <th className="px-6 py-4 text-right">XGB MAE</th>
                <th className="px-6 py-4 text-right">XGB RMSE</th>
                <th className="px-6 py-4 text-right">Performance Lift</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-electric-500/10 text-sm text-cream-dim">
              {data.weeks.map((week: any) => {
                const weekLift = week.naive_mae > 0 ? ((week.naive_mae - week.xgb_mae) / week.naive_mae) * 100 : 0
                const isWeekLiftPositive = weekLift >= 0
                return (
                  <tr key={week.week_idx} className="hover:bg-surface-2/20 transition-colors">
                    <td className="px-6 py-4 font-semibold text-accent-ink">Week {week.week_idx}</td>
                    <td className="px-6 py-4 text-cream-dim">{week.start_date} to {week.end_date}</td>
                    <td className="px-6 py-4 text-right font-mono">₹{week.naive_mae.toFixed(2)}</td>
                    <td className="px-6 py-4 text-right font-mono text-foreground font-semibold">₹{week.xgb_mae.toFixed(2)}</td>
                    <td className="px-6 py-4 text-right font-mono text-cream-dim">₹{week.xgb_rmse.toFixed(2)}</td>
                    <td className={`px-6 py-4 text-right font-mono font-semibold ${isWeekLiftPositive ? 'text-success' : 'text-alert'}`}>
                      {isWeekLiftPositive ? '+' : ''}{weekLift.toFixed(1)}%
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
