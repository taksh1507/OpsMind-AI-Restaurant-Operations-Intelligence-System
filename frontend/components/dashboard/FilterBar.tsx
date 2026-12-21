'use client'
import { PERIOD_LABELS, type DateRange, type PeriodKey } from './periods'

interface Props {
  period: PeriodKey
  range: DateRange
  onPeriod: (key: Exclude<PeriodKey, 'custom'>) => void
  onCustom: (range: DateRange) => void
}

const pill = (on: boolean) => `rounded-full px-4 py-2 text-sm font-bold transition-colors ${on ? 'bg-lime text-charcoal' : 'bg-surface text-foreground hover:bg-surface-2'}`

export function FilterBar({ period, range, onPeriod, onCustom }: Props) {
  const today = new Date().toISOString().slice(0, 10)
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Reporting period">
      {(['today', '7d', '30d'] as const).map((k) => (
        <button key={k} type="button" aria-pressed={period === k} className={pill(period === k)} onClick={() => onPeriod(k)}>{PERIOD_LABELS[k]}</button>
      ))}
      <span className={`flex items-center gap-2 rounded-full ${period === 'custom' ? 'bg-lime' : 'bg-surface'} px-3 py-1`}>
        <label className="text-sm font-bold text-charcoal"><span className="sr-only">Start date</span>
          <input type="date" value={range.start} max={range.end} onChange={(e) => e.target.value && onCustom({ ...range, start: e.target.value })} className="bg-transparent text-sm font-semibold" />
        </label>
        <span aria-hidden className="text-muted">–</span>
        <label className="text-sm font-bold text-charcoal"><span className="sr-only">End date</span>
          <input type="date" value={range.end} min={range.start} max={today} onChange={(e) => e.target.value && onCustom({ ...range, end: e.target.value })} className="bg-transparent text-sm font-semibold" />
        </label>
      </span>
    </div>
  )
}
