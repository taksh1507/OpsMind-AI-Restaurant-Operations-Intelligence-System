import {
  LayoutDashboard, UtensilsCrossed, Receipt, Sparkles, LineChart, Upload, Users, Settings,
  type LucideIcon,
} from 'lucide-react'
import type { UserRole } from '@/hooks/useUserRole'

export interface NavItem {
  label: string
  /** Shorter label for the mobile bottom bar. */
  short?: string
  href: string
  icon: LucideIcon
  roles?: UserRole[]
  /** Where the item lives on desktop: header pills (analytics) or the side rail (operations/admin). */
  zone: 'header' | 'rail'
  /** Shown in the mobile bottom bar's default row (before the menu is opened). */
  mobilePrimary?: boolean
}

const MANAGERS: UserRole[] = ['owner', 'manager']

export const NAV_ITEMS: NavItem[] = [
  { label: 'Dashboard', short: 'Home', href: '/', icon: LayoutDashboard, zone: 'header', mobilePrimary: true },
  { label: 'Sales', href: '/sales', icon: Receipt, roles: MANAGERS, zone: 'header', mobilePrimary: true },
  { label: 'AI Insights', short: 'Insights', href: '/insights', icon: Sparkles, roles: MANAGERS, zone: 'header', mobilePrimary: true },
  { label: 'Model Performance', short: 'Models', href: '/model-performance', icon: LineChart, roles: MANAGERS, zone: 'header' },
  { label: 'Menu', href: '/menu', icon: UtensilsCrossed, zone: 'rail' },
  { label: 'Import Sales', short: 'Import', href: '/import-sales', icon: Upload, roles: MANAGERS, zone: 'rail' },
  { label: 'Team', href: '/team', icon: Users, roles: ['owner'], zone: 'rail' },
  { label: 'Settings', href: '/settings', icon: Settings, roles: ['owner'], zone: 'rail' },
]

export function visibleNav(role: UserRole | null): NavItem[] {
  return NAV_ITEMS.filter((i) => !i.roles || (role !== null && i.roles.includes(role)))
}

export function isActive(pathname: string, href: string): boolean {
  return href === '/' ? pathname === '/' : pathname === href || pathname.startsWith(`${href}/`)
}
