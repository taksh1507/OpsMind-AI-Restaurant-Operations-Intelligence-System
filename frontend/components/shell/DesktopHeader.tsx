'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { Search } from 'lucide-react'
import { Logo } from '@/components/brand/Logo'
import { UserMenu } from './UserMenu'
import { isActive, visibleNav } from '@/lib/nav'
import type { UserRole } from '@/hooks/useUserRole'

export function DesktopHeader({ role }: { role: UserRole | null }) {
  const pathname = usePathname()
  const items = visibleNav(role).filter((i) => i.zone === 'header')
  return (
    <header className="on-dark relative z-30 hidden h-20 shrink-0 items-stretch bg-charcoal lg:flex">
      <Link href="/" aria-label="OpsMind AI home"
        className="flex w-[340px] shrink-0 items-center rounded-br-[40px] bg-surface px-6 text-foreground">
        <Logo size={48} showName subtitle priority />
      </Link>
      <nav aria-label="Primary" className="flex flex-1 items-center gap-2 px-6">
        {items.map((item) => {
          const active = isActive(pathname, item.href)
          return (
            <Link key={item.href} href={item.href} aria-current={active ? 'page' : undefined}
              className={`rounded-full px-5 py-2.5 text-sm font-bold transition-colors ${active ? 'bg-lime text-charcoal' : 'bg-white/10 text-white/85 hover:bg-white/20'}`}>
              {item.label}
            </Link>
          )
        })}
      </nav>
      <div className="flex items-center gap-3 pr-6">
        <button type="button" aria-label="Search (Ctrl+K)" title="Search (Ctrl+K)"
          onClick={() => document.dispatchEvent(new Event('opsmind:open-search'))}
          className="flex size-11 items-center justify-center rounded-full text-white/85 transition-colors hover:bg-white/10">
          <Search size={20} />
        </button>
        <UserMenu />
      </div>
    </header>
  )
}
