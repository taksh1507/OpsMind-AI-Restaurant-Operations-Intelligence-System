export type PeriodKey = 'today' | '7d' | '30d' | 'custom'

export interface DateRange { start: string; end: string }

const iso = (d: Date) => d.toISOString().slice(0, 10)

/** Date ranges are inclusive and in UTC, matching what the API reports. */
export function rangeFor(key: Exclude<PeriodKey, 'custom'>, now = new Date()): DateRange {
  const end = iso(now)
  const days = key === 'today' ? 0 : key === '7d' ? 6 : 29
  return { start: iso(new Date(now.getTime() - days * 86_400_000)), end }
}

export const PERIOD_LABELS: Record<PeriodKey, string> = { today: 'Today', '7d': 'Last 7 days', '30d': 'Last 30 days', custom: 'Custom' }
