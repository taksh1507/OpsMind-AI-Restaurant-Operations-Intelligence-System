'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useState } from 'react'
import { LogOut, Menu, X } from 'lucide-react'
import { useLogout } from '@/hooks/useAuth'
import { isActive, visibleNav, type NavItem } from '@/lib/nav'
import type { UserRole } from '@/hooks/useUserRole'

/**
 * Fixed, full-width bottom bar. Opening the menu slides the extra modules in
 * sideways within the same single row; nothing overlays the page.
 */
export function MobileBottomNavigation({ role }: { role: UserRole | null }) {
  const pathname = usePathname()
  const { logout } = useLogout()
  const [open, setOpen] = useState(false)
  const all = visibleNav(role)
  // Default row shows three modules (plus the menu button); roles with fewer primaries are topped up.
  const primary = [...all.filter((i) => i.mobilePrimary), ...all.filter((i) => !i.mobilePrimary)].slice(0, 3)
  const more = all.filter((i) => !primary.includes(i))

  const item = (n: NavItem) => {
    const active = isActive(pathname, n.href)
    const Icon = n.icon
    return (
      <Link key={n.href} href={n.href} tabIndex={0} aria-current={active ? 'page' : undefined}
        className={`flex min-w-[76px] flex-1 flex-col items-center justify-center gap-1 px-2 text-[11px] font-bold ${active ? 'text-lime' : 'text-white/70'}`}>
        <span className={`flex h-7 w-12 items-center justify-center rounded-full ${active ? 'bg-lime text-charcoal' : ''}`}><Icon size={20} /></span>
        {n.short ?? n.label}
      </Link>
    )
  }
  const slide = 'absolute inset-0 flex items-stretch transition-transform duration-300 ease-out motion-reduce:transition-none'
  return (
    <nav aria-label="Primary" className="on-dark fixed inset-x-0 bottom-0 z-40 flex h-16 items-stretch bg-charcoal pb-[env(safe-area-inset-bottom)] lg:hidden"
      style={{ height: 'calc(4rem + env(safe-area-inset-bottom))' }}>
      <div className="relative h-16 flex-1 overflow-hidden">
        <div className={`${slide} ${open ? '-translate-x-full' : 'translate-x-0'}`} inert={open}>{primary.map(item)}</div>
        <div className={`${slide} scroll-x ${open ? 'translate-x-0' : 'translate-x-full'}`} inert={!open}>
          {more.map(item)}
          <button type="button" onClick={logout} className="flex min-w-[76px] flex-1 flex-col items-center justify-center gap-1 px-2 text-[11px] font-bold text-white/70">
            <span className="flex h-7 w-12 items-center justify-center"><LogOut size={20} /></span>Sign out
          </button>
        </div>
      </div>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-label={open ? 'Close menu' : 'Open menu'}
        className="flex h-16 w-16 shrink-0 flex-col items-center justify-center gap-1 text-[11px] font-bold text-white">
        <span className={`flex h-7 w-12 items-center justify-center rounded-full ${open ? 'bg-white/15' : ''}`}>{open ? <X size={20} /> : <Menu size={20} />}</span>
        {open ? 'Close' : 'Menu'}
      </button>
    </nav>
  )
}
