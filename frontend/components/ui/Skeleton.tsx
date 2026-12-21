'use client'

export function StatCardSkeleton() {
  return (
    <div className="relative overflow-hidden rounded-xl p-6 bg-surface border border-line">
      {/* Animated pulse effect */}
      <div className="animate-pulse space-y-4">
        {/* Title skeleton */}
        <div className="h-3 skeleton rounded w-24"></div>

        {/* Value skeleton */}
        <div className="h-10 skeleton rounded w-32"></div>

        {/* Footer skeleton */}
        <div className="flex items-center gap-2 pt-4 border-t border-accent/10">
          <div className="h-6 skeleton rounded w-16"></div>
          <div className="h-3 skeleton rounded flex-1"></div>
        </div>
      </div>
    </div>
  )
}

export function DashboardSkeleton() {
  return (
    <div className="space-y-8">
      {/* Header skeleton */}
      <div className="border-b border-line pb-6">
        <div className="h-10 skeleton rounded w-48 mb-2"></div>
        <div className="h-4 skeleton rounded w-96"></div>
      </div>

      {/* Stats grid skeleton */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <StatCardSkeleton key={i} />
        ))}
      </div>

      {/* Secondary stats skeleton */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {Array.from({ length: 2 }).map((_, i) => (
          <StatCardSkeleton key={i} />
        ))}
      </div>

      {/* Insights section skeleton */}
      <div className="relative p-6 rounded-xl border border-line bg-surface animate-pulse">
        <div className="h-6 skeleton rounded w-40 mb-4"></div>
        <div className="space-y-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-4 skeleton rounded"></div>
          ))}
        </div>
      </div>
    </div>
  )
}
