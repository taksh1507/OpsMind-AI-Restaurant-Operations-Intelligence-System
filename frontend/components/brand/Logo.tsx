import Image from 'next/image'

interface LogoProps {
  size?: number
  /** Show the "OpsMind AI" wordmark and subtitle next to the mark. */
  showName?: boolean
  subtitle?: boolean
  tone?: 'light' | 'dark'
  priority?: boolean
}

/** Official OpsMind AI mark. The image is square and never stretched. */
export function Logo({ size = 40, showName = false, subtitle = false, tone = 'light', priority = false }: LogoProps) {
  return (
    <span className="inline-flex items-center gap-3">
      <Image src="/logo.png" alt={showName ? '' : 'OpsMind AI'} width={size} height={size}
        priority={priority} className="shrink-0 rounded-full" style={{ width: size, height: size }} />
      {showName && (
        <span className="flex flex-col leading-none">
          <span className={`text-xl font-extrabold tracking-tight ${tone === 'dark' ? 'text-white' : 'text-foreground'}`}>OpsMind AI</span>
          {subtitle && <span className={`mt-1 text-xs ${tone === 'dark' ? 'text-white/60' : 'text-muted'}`}>Restaurant Operations Intelligence</span>}
        </span>
      )}
    </span>
  )
}
