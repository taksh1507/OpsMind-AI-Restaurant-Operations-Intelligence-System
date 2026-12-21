'use client'
import Link from 'next/link'
import { Search } from 'lucide-react'
import { Logo } from '@/components/brand/Logo'
import { UserMenu } from './UserMenu'

/** Compact top bar for < lg screens. Navigation lives in the bottom bar, never here. */
export function MobileHeader() {
  return (
    <header className="on-dark z-30 flex h-16 shrink-0 items-center justify-between bg-charcoal px-4 pt-[env(safe-area-inset-top)] lg:hidden" style={{ height: 'calc(4rem + env(safe-area-inset-top))' }}>
      <Link href="/" aria-label="OpsMind AI home"><Logo size={36} showName tone="dark" priority /></Link>
      <div className="flex items-center gap-1">
        <button type="button" aria-label="Search" onClick={() => document.dispatchEvent(new Event('opsmind:open-search'))}
          className="flex size-11 items-center justify-center rounded-full text-white/85"><Search size={20} /></button>
        <UserMenu compact />
      </div>
    </header>
  )
}
