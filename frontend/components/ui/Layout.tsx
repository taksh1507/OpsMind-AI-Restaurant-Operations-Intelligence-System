'use client'

import React from 'react'
import { usePathname } from 'next/navigation'
import { CommandMenu } from './CommandMenu'
import { ToastContainer } from './ToastContainer'
import { ApplicationShell } from '@/components/shell/ApplicationShell'
import { useWebSocket } from '@/hooks/useWebSocket'

const AUTH_PATHS = ['/login', '/register', '/change-password', '/forgot-password', '/reset-password', '/privacy', '/delete-account']

export function Layout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  // /track/<code> is the customer's public order page: no login, no app shell.
  const isAuthPage = AUTH_PATHS.includes(pathname) || pathname.startsWith('/track/')

  // Real-time sale/order events surface as toasts inside the hook.
  useWebSocket({ enabled: !isAuthPage, autoReconnect: true, reconnectDelay: 3000 })

  if (isAuthPage) {
    return <div className="h-dvh overflow-y-auto bg-background text-foreground">{children}</div>
  }
  return (
    <>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-full focus:bg-lime focus:px-4 focus:py-2 focus:font-bold focus:text-charcoal">Skip to content</a>
      <CommandMenu />
      <ToastContainer />
      <ApplicationShell>{children}</ApplicationShell>
    </>
  )
}
