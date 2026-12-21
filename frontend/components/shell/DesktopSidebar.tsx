'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useState } from 'react'
import { ChevronsLeft, ChevronsRight, LogOut } from 'lucide-react'
import { useLogout } from '@/hooks/useAuth'
import { isActive, visibleNav } from '@/lib/nav'
import type { UserRole } from '@/hooks/useUserRole'

/** Slim dark rail for operational and admin modules; expands to show labels. */
export function DesktopSidebar({ role }: { role: UserRole | null }) {
  const pathname = usePathname()
  const { logout } = useLogout()
  const [expanded, setExpanded] = useState(false)
  const items = visibleNav(role).filter((i) => i.zone === 'rail')
  const toggle = () => setExpanded((v) => !v)

  const base = 'group relative flex h-12 items-center gap-3 rounded-2xl px-3.5 text-sm font-bold transition-colors'
  const tip = 'pointer-events-none absolute left-full z-50 ml-3 whitespace-nowrap rounded-lg bg-charcoal-2 px-2.5 py-1.5 text-xs font-semibold text-white opacity-0 shadow-lg transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100'
  return (
    <aside aria-label="Modules" className={`on-dark hidden shrink-0 flex-col justify-between bg-charcoal px-3 pb-5 pt-4 transition-[width] duration-200 lg:flex ${expanded ? 'w-56' : 'w-[76px]'}`}>
      <nav className="flex flex-col gap-2">
        {items.map((item) => {
          const active = isActive(pathname, item.href)
          const Icon = item.icon
          return (
            <Link key={item.href} href={item.href} aria-label={item.label} aria-current={active ? 'page' : undefined}
              className={`${base} ${active ? 'bg-lime text-charcoal' : 'text-white/70 hover:bg-white/10 hover:text-white'}`}>
              <Icon size={22} className="shrink-0" />
              {expanded ? <span className="truncate">{item.label}</span> : <span className={tip} role="tooltip">{item.label}</span>}
            </Link>
          )
        })}
      </nav>
      <div className="flex flex-col gap-2">
        <button type="button" onClick={logout} aria-label="Sign out" className={`${base} text-white/70 hover:bg-white/10 hover:text-white`}>
          <LogOut size={22} className="shrink-0" />
          {expanded ? <span>Sign out</span> : <span className={tip} role="tooltip">Sign out</span>}
        </button>
        <button type="button" onClick={toggle} aria-label={expanded ? 'Collapse navigation' : 'Expand navigation'} aria-expanded={expanded}
          className={`${base} bg-white/10 text-white hover:bg-white/20`}>
          {expanded ? <ChevronsLeft size={22} className="shrink-0" /> : <ChevronsRight size={22} className="shrink-0" />}
          {expanded && <span>Collapse</span>}
        </button>
      </div>
    </aside>
  )
}
