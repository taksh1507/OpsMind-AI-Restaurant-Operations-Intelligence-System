import React from 'react'
import { BarChart3, Lock, Sparkles } from 'lucide-react'
import { Logo } from '@/components/brand/Logo'

const HIGHLIGHTS = [
  { icon: <BarChart3 size={16} />, title: 'Sales analytics', desc: 'Revenue, orders and gross margin for any period.' },
  { icon: <Sparkles size={16} />, title: 'AI recommendations', desc: 'Forecasts and suggestions built from your own sales.' },
  { icon: <Lock size={16} />, title: 'Secure by design', desc: 'Role-based access with isolated restaurant data.' },
]

/** Two-column shell for the sign-in family of pages. The brand panel is hidden below `lg`. */
export function AuthShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-full w-full lg:grid lg:grid-cols-[1fr_1.1fr]">
      <aside className="on-dark relative hidden flex-col justify-between overflow-hidden bg-charcoal p-12 text-white lg:flex">
        <Logo size={56} showName subtitle tone="dark" priority />
        <div className="max-w-md">
          <h2 className="text-4xl font-extrabold leading-tight">Know how your restaurant is really performing.</h2>
          <p className="mt-3 text-sm leading-relaxed text-white/65">Operations intelligence that turns your sales data into clear decisions.</p>
          <ul className="mt-8 space-y-4">
            {HIGHLIGHTS.map((h) => (
              <li key={h.title} className="flex items-start gap-3">
                <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-full bg-lime text-charcoal">{h.icon}</span>
                <div><p className="text-sm font-bold">{h.title}</p><p className="text-xs leading-relaxed text-white/60">{h.desc}</p></div>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-white/40">OpsMind AI · Restaurant Operations Intelligence</p>
      </aside>
      <main className="flex min-h-full flex-col items-center justify-center px-5 py-10 sm:px-8">
        <div className="w-full max-w-md">
          <div className="mb-8 flex justify-center lg:hidden"><Logo size={48} showName subtitle priority /></div>
          {children}
        </div>
      </main>
    </div>
  )
}
