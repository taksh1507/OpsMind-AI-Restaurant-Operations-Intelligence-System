import Link from 'next/link'
import { CheckCircle2, ChevronRight } from 'lucide-react'
import type { Recommendation } from '@/hooks/useDashboardData'

export function RecommendationsCard({ items, loading, error }: { items?: Recommendation[]; loading: boolean; error: boolean }) {
  return (
    <section className="animate-rise rounded-3xl bg-lime p-5 text-charcoal shadow-card">
      <Link href="/insights" className="flex items-center justify-between">
        <h2 className="text-xl font-extrabold">AI recommendations</h2><ChevronRight aria-label="Open all recommendations" />
      </Link>
      <ul className="mt-3 space-y-3">
        {loading && <li className="skeleton h-12 !bg-charcoal/10" />}
        {error && <li className="text-sm font-semibold">Recommendations could not be loaded.</li>}
        {items?.length === 0 && <li className="text-sm font-semibold">No pending recommendations.</li>}
        {items?.map((r) => (
          <li key={r.id} className="flex items-start gap-3">
            <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden />
            <p className="text-sm"><span className="block font-extrabold">{r.category}</span><span className="line-clamp-2 font-medium">{r.content}</span></p>
          </li>
        ))}
      </ul>
    </section>
  )
}
