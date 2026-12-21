import { Store } from 'lucide-react'
import { useSession } from '@/hooks/useSession'

export function RestaurantCard() {
  const { restaurantName, role, isLoading } = useSession()
  return (
    <div className="card flex items-center gap-4 p-4">
      <span className="flex size-14 shrink-0 items-center justify-center rounded-2xl bg-charcoal text-lime"><Store size={26} aria-hidden /></span>
      <div className="min-w-0">
        {isLoading ? <div className="skeleton h-5 w-40" /> : <p className="truncate text-lg font-extrabold">{restaurantName ?? 'Your restaurant'}</p>}
        <p className="text-sm text-muted">Current restaurant{role ? <> · <span className="capitalize">{role}</span></> : null}</p>
      </div>
    </div>
  )
}
