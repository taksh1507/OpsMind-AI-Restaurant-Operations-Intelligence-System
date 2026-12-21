'use client'
import type { ReactNode } from 'react'
import { useUserRole } from '@/hooks/useUserRole'
import { DesktopHeader } from './DesktopHeader'
import { DesktopSidebar } from './DesktopSidebar'
import { MobileHeader } from './MobileHeader'
import { MobileBottomNavigation } from './MobileBottomNavigation'

/** One coherent frame: curved charcoal header + rail on desktop, header + fixed bottom bar on mobile. */
export function ApplicationShell({ children }: { children: ReactNode }) {
  const { role } = useUserRole()
  return (
    <div className="flex h-dvh flex-col bg-charcoal">
      <DesktopHeader role={role} />
      <MobileHeader />
      <div className="flex min-h-0 flex-1">
        <DesktopSidebar role={role} />
        <main id="main" className="min-w-0 flex-1 overflow-y-auto bg-background pb-[calc(5.5rem+env(safe-area-inset-bottom))] lg:rounded-tl-[40px] lg:pb-0">
          <div className="mx-auto max-w-[1500px] p-4 sm:p-6 lg:p-8">{children}</div>
        </main>
      </div>
      <MobileBottomNavigation role={role} />
    </div>
  )
}
