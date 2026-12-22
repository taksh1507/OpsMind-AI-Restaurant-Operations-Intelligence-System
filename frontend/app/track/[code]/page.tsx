'use client'

import useSWR from 'swr'
import { useParams } from 'next/navigation'
import { CheckCircle2, Circle } from 'lucide-react'
import axios from 'axios'
import { fetchTracking, STATUS_LABEL, type OrderStatus, type TrackingView } from '@/lib/orders-api'
import { InvoiceView } from '@/components/orders/InvoiceView'
import { Logo } from '@/components/brand/Logo'

const STEPS: OrderStatus[] = ['new', 'preparing', 'ready', 'completed']

function stepLabel(step: OrderStatus, v: TrackingView) {
  if (step === 'completed') return v.order_type === 'takeaway' ? 'Collected' : 'Served'
  return STATUS_LABEL[step]
}

function headline(v: TrackingView) {
  if (v.status === 'new') return 'We have your order'
  if (v.status === 'preparing') return 'Your food is being prepared'
  if (v.status === 'ready') return v.order_type === 'takeaway' ? 'Ready for pickup. Show your OTP at the counter' : 'Ready. It is coming to your table'
  return v.order_type === 'takeaway' ? 'Collected. Enjoy your meal!' : 'Served. Enjoy your meal!'
}

export default function TrackPage() {
  const { code } = useParams<{ code: string }>()
  const { data, error, isLoading } = useSWR(code ? `track-${code}` : null, () => fetchTracking(code), {
    refreshInterval: (d) => (d?.status === 'completed' ? 0 : 5000), shouldRetryOnError: false,
  })
  const notFound = axios.isAxiosError(error) && error.response?.status === 404

  return (
    <main className="mx-auto min-h-dvh max-w-xl space-y-4 p-4 sm:p-6">
      <div className="flex items-center gap-2"><Logo size={36} /><span className="font-extrabold">OpsMind AI</span></div>
      {isLoading ? <div className="skeleton h-64" />
        : notFound || (error && !data) ? <div role="alert" className="card p-6"><h1 className="text-xl font-extrabold">Order not found</h1><p className="text-muted">Check the link on your token slip, or ask at the counter.</p></div>
        : data && (
          <>
            <section className="card-dark on-dark space-y-2 p-6 text-center">
              <p className="text-sm text-white/70">{data.restaurant_name}{data.customer_name ? ` · ${data.customer_name}` : ''}</p>
              <p className="font-data text-5xl font-extrabold tracking-wide text-lime" aria-label={`Token ${data.token}`}>{data.token}</p>
              <p className="text-lg font-bold" aria-live="polite">{headline(data)}</p>
              <p className="text-sm text-white/70">{data.order_type === 'takeaway' ? 'Takeaway' : `Dine-in · Table ${data.table_number}`}</p>
            </section>

            {data.pickup_otp && (
              <section className="card space-y-1 p-5 text-center" aria-label="Pickup OTP">
                <p className="text-sm font-semibold text-muted">Your pickup OTP</p>
                <p className="font-data text-4xl font-extrabold tracking-[0.4em]">{data.pickup_otp}</p>
                <p className="text-xs text-muted">Tell this to the staff when you collect. Do not share it with anyone else.</p>
              </section>
            )}

            <section className="card p-5" aria-label="Order progress">
              <ol className="space-y-4">{STEPS.map((step) => {
                const ev = data.timeline.find((e) => e.status === step)
                return (
                  <li key={step} className="flex items-center gap-3">
                    {ev ? <CheckCircle2 className="text-success" aria-hidden /> : <Circle className="text-line" aria-hidden />}
                    <span className={ev ? 'font-bold' : 'text-muted'}>{stepLabel(step, data)}</span>
                    {ev && <span className="ml-auto text-sm text-muted">{new Date(ev.at).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}</span>}
                  </li>)
              })}</ol>
            </section>

            <InvoiceView invoice={data.invoice} />
          </>
        )}
    </main>
  )
}
