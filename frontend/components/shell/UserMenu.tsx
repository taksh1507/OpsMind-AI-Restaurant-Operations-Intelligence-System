'use client'
import Link from 'next/link'
import { useEffect, useRef, useState } from 'react'
import { KeyRound, LogOut } from 'lucide-react'
import { useLogout } from '@/hooks/useAuth'
import { useSession } from '@/hooks/useSession'

/** Avatar button with account details, change-password and sign-out. */
export function UserMenu({ compact = false }: { compact?: boolean }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const { email, role, restaurantName } = useSession()
  const { logout } = useLogout()
  const initials = (email ?? '?').slice(0, 2).toUpperCase()

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open])

  return (
    <div ref={ref} className="relative">
      <button type="button" aria-haspopup="menu" aria-expanded={open} aria-label="Account menu"
        onClick={() => setOpen((v) => !v)}
        className={`flex items-center justify-center rounded-full bg-lime font-extrabold text-charcoal ${compact ? 'size-10 text-xs' : 'size-11 text-sm'}`}>
        {initials}
      </button>
      {open && (
        <div role="menu" className="animate-rise absolute right-0 top-full z-50 mt-3 w-64 rounded-2xl border border-line bg-surface p-2 text-foreground shadow-[0_20px_40px_-16px_rgb(0_0_0/0.35)]">
          <div className="px-3 py-2">
            {restaurantName && <p className="truncate text-sm font-bold">{restaurantName}</p>}
            <p className="truncate text-xs text-muted">{email}</p>
            {role && <p className="mt-1 inline-block rounded-full bg-surface-2 px-2 py-0.5 text-[11px] font-bold capitalize">{role}</p>}
          </div>
          <Link role="menuitem" href="/change-password" onClick={() => setOpen(false)}
            className="flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-semibold hover:bg-surface-2"><KeyRound size={16} />Change password</Link>
          <button role="menuitem" type="button" onClick={logout}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-semibold hover:bg-surface-2"><LogOut size={16} />Sign out</button>
        </div>
      )}
    </div>
  )
}
