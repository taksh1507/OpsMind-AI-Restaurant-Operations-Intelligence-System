'use client'

import { useEffect, useState, type ReactNode } from 'react'
import { Sparkles, AlertTriangle, TrendingUp } from 'lucide-react'
import apiClient from '@/lib/api-client'
import { extractApiError } from '@/lib/menu-api'

interface Briefing {
  star_dish?: { name?: string; quantity_sold?: number; revenue_generated?: number; reason?: string }
  underperformer?: { name?: string; margin_percent?: number; reason?: string; problem?: string }
  price_recommendation?: {
    item?: string
    current_price?: number
    suggested_price?: number
    rationale?: string
    risk_level?: string
  }
  inventory_saving?: { area?: string; proposed_change?: string; one_sentence_action?: string }
  overall_health?: { rating?: string; current_margin_percent?: number; key_finding?: string; trajectory?: string }
  top_priorities?: { priority?: number; action?: string; expected_result?: string }[]
}

interface BriefingResponse {
  status: string
  briefing: Briefing
  cache_hit?: boolean
}

const inr = (n?: number) => (typeof n === 'number' ? `₹${Math.round(n).toLocaleString('en-IN')}` : '')

function Tile({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-2xl bg-white/10 p-4">
      <p className="text-xs font-bold uppercase tracking-wide text-white/60">{title}</p>
      <div className="mt-1 space-y-1 text-sm leading-relaxed">{children}</div>
    </div>
  )
}

export function AISummaryBanner() {
  const [briefing, setBriefing] = useState<Briefing | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [cacheHit, setCacheHit] = useState(false)

  useEffect(() => {
    const load = async () => {
      try {
        setLoading(true)
        // The first (uncached) briefing can take over a minute.
        const response = await apiClient.get<BriefingResponse>('/analytics/ai-briefing', { timeout: 180_000 })
        if (response.data.status === 'success') {
          setBriefing(response.data.briefing)
          setCacheHit(response.data.cache_hit || false)
          setError(null)
        } else {
          setError('Could not generate AI summary')
        }
      } catch (err) {
        setError(extractApiError(err) ?? 'Unable to generate AI insights')
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  if (error) {
    return (
      <div role="alert" className="w-full rounded-3xl border border-alert/30 bg-alert/10 p-5">
        <div className="flex items-start gap-3">
          <AlertTriangle size={22} className="mt-0.5 shrink-0 text-alert" aria-hidden />
          <div>
            <h3 className="text-base font-extrabold">AI analysis unavailable</h3>
            <p className="mt-1 text-sm">{error}</p>
          </div>
        </div>
      </div>
    )
  }

  const b = briefing ?? {}
  const hasContent = Object.values(b).some((v) => v && (Array.isArray(v) ? v.length : true))

  return (
    <div className="card-dark on-dark w-full p-6">
      <div className="flex items-start gap-4">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-lime text-charcoal">
          {loading ? <span className="size-5 animate-spin rounded-full border-2 border-charcoal/30 border-t-charcoal" /> : <Sparkles size={22} aria-hidden />}
        </span>
        <div className="min-w-0 flex-1">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <h3 className="text-lg font-extrabold">AI strategic insight</h3>
            {b.overall_health?.rating && <span className="rounded-full bg-lime px-2.5 py-0.5 text-xs font-bold text-charcoal">{b.overall_health.rating}</span>}
            {cacheHit && <span className="rounded-full bg-white/15 px-2 py-0.5 text-xs font-bold">Cached</span>}
          </div>
          {loading ? (
            <div className="space-y-2">
              <div className="skeleton h-4 w-3/4 opacity-20" />
              <div className="skeleton h-4 w-1/2 opacity-20" />
              <p className="pt-1 text-xs text-white/60">Analysing your sales. The first run can take a minute or two.</p>
            </div>
          ) : !hasContent ? (
            <p className="text-sm italic text-white/60">No AI insights available at this time.</p>
          ) : (
            <div className="space-y-4">
              {b.overall_health?.key_finding && (
                <p className="text-base font-medium leading-relaxed">
                  {b.overall_health.key_finding}
                  {b.overall_health.trajectory ? ` ${b.overall_health.trajectory}` : ''}
                </p>
              )}
              <div className="grid gap-3 sm:grid-cols-2">
                {b.star_dish?.name && (
                  <Tile title="Star dish">
                    <p className="font-bold">{b.star_dish.name}</p>
                    <p className="text-white/70">
                      {b.star_dish.quantity_sold?.toLocaleString('en-IN')} sold · {inr(b.star_dish.revenue_generated)}
                    </p>
                    {b.star_dish.reason && <p className="text-white/80">{b.star_dish.reason}</p>}
                  </Tile>
                )}
                {b.underperformer?.name && (
                  <Tile title="Needs attention">
                    <p className="font-bold">{b.underperformer.name}</p>
                    {b.underperformer.problem && <p className="text-white/80">{b.underperformer.problem}</p>}
                    {b.underperformer.reason && <p className="text-white/70">{b.underperformer.reason}</p>}
                  </Tile>
                )}
                {b.price_recommendation?.item && (
                  <Tile title="Pricing">
                    <p className="font-bold">
                      {b.price_recommendation.item}: {inr(b.price_recommendation.current_price)} → {inr(b.price_recommendation.suggested_price)}
                    </p>
                    {b.price_recommendation.rationale && <p className="text-white/80">{b.price_recommendation.rationale}</p>}
                    {b.price_recommendation.risk_level && <p className="text-white/70">Risk: {b.price_recommendation.risk_level}</p>}
                  </Tile>
                )}
                {b.inventory_saving?.area && (
                  <Tile title="Cost saving">
                    <p className="font-bold">{b.inventory_saving.area}</p>
                    {(b.inventory_saving.one_sentence_action || b.inventory_saving.proposed_change) && (
                      <p className="text-white/80">{b.inventory_saving.one_sentence_action || b.inventory_saving.proposed_change}</p>
                    )}
                  </Tile>
                )}
              </div>
              {!!b.top_priorities?.length && (
                <div>
                  <p className="mb-2 text-xs font-bold uppercase tracking-wide text-white/60">Top priorities</p>
                  <ol className="space-y-2 text-sm">
                    {b.top_priorities.map((p, i) => (
                      <li key={i} className="flex gap-3">
                        <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-lime text-xs font-extrabold text-charcoal">{p.priority ?? i + 1}</span>
                        <span>
                          <span className="font-semibold">{p.action}</span>
                          {p.expected_result && <span className="text-white/70"> — {p.expected_result}</span>}
                        </span>
                      </li>
                    ))}
                  </ol>
                </div>
              )}
            </div>
          )}
          <div className="mt-4 flex items-center gap-2 text-xs text-white/60"><TrendingUp size={14} aria-hidden /><span>AI-generated analysis</span></div>
        </div>
      </div>
    </div>
  )
}
