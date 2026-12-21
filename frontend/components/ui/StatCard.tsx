'use client'

import React from 'react'
import { TrendingUp, TrendingDown } from 'lucide-react'

export interface MetricCardProps {
  title: string
  value: string | number
  /** Percentage change vs the previous period. Omit when it cannot be computed. */
  change?: number | null
  icon?: React.ReactNode
  description?: string
  className?: string
}

/** Compact KPI card: label, large tabular value, optional trend pill. */
export function MetricCard({ title, value, change, icon, description, className = '' }: MetricCardProps) {
  const hasChange = typeof change === 'number'
  const up = hasChange && change > 0
  const down = hasChange && change < 0
  return (
    <div className={`card animate-rise p-5 transition-shadow hover:shadow-[0_12px_32px_-14px_rgb(21_23_21/0.25)] ${className}`}>
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-semibold text-muted">{title}</p>
        {icon && <span className="flex size-9 items-center justify-center rounded-full bg-surface-2 text-foreground">{icon}</span>}
      </div>
      <div className="mt-3 flex flex-wrap items-end gap-x-3 gap-y-1">
        <p className="font-data text-[28px] font-extrabold leading-none text-foreground sm:text-[32px]">{value}</p>
        {hasChange && (
          <span className={`stamp ${up ? 'stamp-up' : down ? 'stamp-down' : 'bg-surface-2 text-muted'}`}>
            {up ? <TrendingUp size={12} aria-hidden /> : down ? <TrendingDown size={12} aria-hidden /> : null}
            <span className="sr-only">{up ? 'Up' : down ? 'Down' : 'Unchanged'}</span>
            {up ? '+' : ''}{Math.round(change * 10) / 10}%
          </span>
        )}
      </div>
      {description && <p className="mt-2 text-xs text-muted">{description}</p>}
    </div>
  )
}

/** Existing pages import this name. */
export const StatCard = MetricCard
