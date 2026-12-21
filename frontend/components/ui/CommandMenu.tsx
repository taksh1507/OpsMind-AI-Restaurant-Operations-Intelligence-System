'use client'

import React, { useCallback, useEffect, useState } from 'react'
import { Command, defaultFilter } from 'cmdk'
import { Search, Menu, UtensilsCrossed, Users } from 'lucide-react'
import { visibleNav } from '@/lib/nav'
import { useRouter } from 'next/navigation'
import { useSearch } from '@/hooks/useSearch'
import { useUserRole } from '@/hooks/useUserRole'
import { showToast } from '@/hooks/useWebSocket'

export function CommandMenu() {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const { results: searchResults, loading, error, search, clear } = useSearch()
  const { canManage, role } = useUserRole()
  const router = useRouter()
  const close = useCallback(() => { clear(); setQuery(''); setOpen(false) }, [clear])

  // Keyboard shortcut handler
  useEffect(() => {
    let awaitingNavigation = false
    let shortcutTimer: ReturnType<typeof setTimeout> | undefined
    const openSearch = () => setOpen(true)
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        if (open) close()
        else setOpen(true)
        return
      }

      // Close on Escape
      if (e.key === 'Escape') {
        close()
        return
      }
      const target = e.target
      if (open || (target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)))) return
      if (awaitingNavigation) {
        awaitingNavigation = false
        clearTimeout(shortcutTimer)
        const routes: Record<string, string> = { d: '/', m: '/menu', ...(canManage ? { a: '/insights', s: '/sales' } : {}) }
        if (routes[e.key]) { e.preventDefault(); router.push(routes[e.key]) }
      } else if (e.key === 'g') {
        awaitingNavigation = true
        shortcutTimer = setTimeout(() => { awaitingNavigation = false }, 2000)
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    document.addEventListener('opsmind:open-search', openSearch)
    return () => {
      document.removeEventListener('keydown', handleKeyDown)
      document.removeEventListener('opsmind:open-search', openSearch)
      clearTimeout(shortcutTimer)
    }
  }, [open, router, close, canManage])

  // Search handler
  const handleSearch = (value: string) => {
    setQuery(value)
    search(value)
  }

  const handleNavigation = (path: string) => {
    router.push(path)
    close()
  }

  if (!open) {
    return null
  }

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-20">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/50 "
        onClick={close}
      />

      {/* Command Menu */}
      <div role="dialog" aria-modal="true" aria-label="Global search" className="relative mx-4 w-full max-w-xl overflow-hidden rounded-3xl border border-line bg-surface shadow-2xl">
        <Command className="cmdk-root" filter={(value, input) => value.startsWith("search-result:") ? 1 : defaultFilter(value, input)}>
          <div className="flex items-center border-b border-line px-4 py-3">
            <Search className="mr-2 h-4 w-4 shrink-0 opacity-50" />
            <Command.Input
              autoFocus
              placeholder={canManage ? 'Search menu, staff, or navigate...' : 'Search menu or navigate...'}
              value={query}
              maxLength={100}
              className="h-11 w-full bg-transparent text-sm text-foreground placeholder:text-muted"
              onValueChange={handleSearch}
            />
          </div>

          <Command.List className="max-h-96 overflow-y-auto">
            {!loading && !error && <Command.Empty className="px-4 py-8 text-center text-sm text-cream-dim">
              No results found.
            </Command.Empty>}

            {error && <p role="alert" className="px-4 py-2 text-sm text-alert">{error}</p>}
            {loading && <p role="status" className="px-4 py-2 text-sm text-cream-dim">Searching…</p>}
            {/* Search Results */}
            {searchResults.length > 0 && (
              <Command.Group heading="Search Results">
                {searchResults.map((result) => (
                  <Command.Item
                    key={`${result.category}:${result.id}`}
                    value={`search-result:${result.category}:${result.id}:${result.name}`}
                    onSelect={() => {
                      if (result.category === 'menu') {
                        handleNavigation(`/menu?id=${result.id}`)
                      } else if (result.category === 'staff') {
                        showToast(`${result.name}: ${result.description ?? 'Staff member'}`)
                        close()
                      } else {
                        handleNavigation(`/menu?category=${result.id}`)
                      }
                    }}
                    
                  >
                    <div>
                      {result.category === 'menu' && <UtensilsCrossed className="mr-2 h-4 w-4" />}
                      {result.category === 'staff' && <Users className="mr-2 h-4 w-4" />}
                      {result.category === 'category' && <Menu className="mr-2 h-4 w-4" />}
                    </div>
                    <div className="flex flex-col">
                      <span className="font-medium text-foreground">{result.name}</span>
                      {result.description && (
                        <span className="text-xs text-cream-dim">{result.description}</span>
                      )}
                    </div>
                  </Command.Item>
                ))}
              </Command.Group>
            )}

            <Command.Group heading="Go to">
              {visibleNav(role).map((item) => (
                <Command.Item key={item.href} value={`go ${item.label}`} onSelect={() => handleNavigation(item.href)}>
                  <item.icon aria-hidden />
                  <span>{item.label}</span>
                </Command.Item>
              ))}
            </Command.Group>
          </Command.List>

          <div className="border-t border-line px-4 py-2 text-right text-xs text-cream-dim">
            <div className="flex items-center justify-end gap-2">
              <kbd className="rounded px-2 py-1 bg-surface-2 text-cream-dim text-xs font-semibold">
                ESC
              </kbd>
              <span>to close</span>
            </div>
          </div>
        </Command>
      </div>
    </div>
  )
}
