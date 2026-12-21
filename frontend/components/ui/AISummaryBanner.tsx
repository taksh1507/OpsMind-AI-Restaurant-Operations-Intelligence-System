'use client'

import { useEffect, useState } from 'react'
import { Sparkles, AlertTriangle, TrendingUp } from 'lucide-react'
import apiClient from '@/lib/api-client'
import { extractApiError } from '@/lib/menu-api'

interface AIBriefing {
  health_assessment?: string
  star_dishes?: string[]
  pricing_opportunities?: string[]
  cost_optimization_opportunities?: string[]
  top_recommendation?: string
  executive_summary?: string
}

interface IAPISummaryResponse {
  status: string
  briefing: AIBriefing
  cache_hit?: boolean
}

export function AISummaryBanner() {
  const [summary, setSummary] = useState<string>('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [cacheHit, setCacheHit] = useState(false)

  useEffect(() => {
    const fetchAISummary = async () => {
      try {
        setLoading(true)
        const response = await apiClient.get<IAPISummaryResponse>('/analytics/ai-briefing')

        if (response.data.status === 'success') {
          const briefing = response.data.briefing
          
          // Generate summary from briefing data
          let summaryText = ""
          
          if (briefing.top_recommendation) {
            summaryText = briefing.top_recommendation
          } else if (briefing.executive_summary) {
            summaryText = briefing.executive_summary
          } else if (briefing.health_assessment) {
            summaryText = briefing.health_assessment
          } else {
            // Fallback summary
            summaryText = ""
          }
          
          setSummary(summaryText)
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

    fetchAISummary()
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

  return (
    <div className="card-dark on-dark w-full p-6">
      <div className="flex items-start gap-4">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-lime text-charcoal">
          {loading ? <span className="size-5 animate-spin rounded-full border-2 border-charcoal/30 border-t-charcoal" /> : <Sparkles size={22} aria-hidden />}
        </span>
        <div className="flex-1">
          <div className="mb-2 flex items-center gap-2">
            <h3 className="text-lg font-extrabold">AI strategic insight</h3>
            {cacheHit && <span className="rounded-full bg-white/15 px-2 py-0.5 text-xs font-bold">Cached</span>}
          </div>
          {loading ? (
            <div className="space-y-2"><div className="skeleton h-4 w-3/4 opacity-20" /><div className="skeleton h-4 w-1/2 opacity-20" /></div>
          ) : summary ? (
            <p className="text-base font-medium leading-relaxed">{summary}</p>
          ) : (
            <p className="text-sm italic text-white/60">No AI insights available at this time.</p>
          )}
          <div className="mt-4 flex items-center gap-2 text-xs text-white/60"><TrendingUp size={14} aria-hidden /><span>AI-generated analysis</span></div>
        </div>
      </div>
    </div>
  )
}
