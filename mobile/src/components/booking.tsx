import { useQueryClient } from '@tanstack/react-query'
import * as WebBrowser from 'expo-web-browser'
import { useState } from 'react'
import { request } from '../lib/api'
import { money, time } from '../lib/format'
import type { Payment } from '../lib/types'
import { Body, Button, Card, Heading, Row } from './ui'

export function PaymentCard({ payment }: { payment: Payment }) {
  const queries = useQueryClient()
  async function pay() {
    await WebBrowser.openBrowserAsync(payment.checkout_url!)
    await request(`/app/payments/${payment.id}`).catch(() => {})
    await queries.invalidateQueries()
  }
  const status: Record<string, string> = {
    created: 'Waiting for payment', paid: 'Payment successful', failed: 'Payment failed', expired: 'Payment expired',
    refund_pending: 'Refund in progress', refunded: 'Refunded', partially_refunded: 'Partly refunded', not_required: 'No charge',
  }
  return (
    <Card>
      <Heading>{status[payment.status] ?? payment.status}</Heading>
      <Row left="Amount" right={money(payment.amount, payment.currency)} />
      {payment.receipt_number && <Row left="Receipt" right={payment.receipt_number} />}
      {payment.status === 'created' && payment.checkout_url && (
        <>
          <Body muted>Pay before {time(payment.expires_at)} to keep your booking.</Body>
          <Button title="Pay now" tone="lime" onPress={pay} />
        </>
      )}
    </Card>
  )
}

/** Two taps to cancel, with the refund stated afterwards. */
export function CancelButton({ path, onDone, title = 'Cancel booking' }: { path: string; onDone: () => void; title?: string }) {
  const [armed, setArmed] = useState(false)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  async function cancel() {
    if (!armed) return setArmed(true)
    setBusy(true)
    try {
      const result = await request<{ refund_amount: string }>(path, 'POST')
      setMessage(Number(result.refund_amount) > 0 ? `Cancelled. ${money(result.refund_amount)} will be refunded.` : 'Cancelled. No refund is due.')
    } catch (error) {
      setMessage((error as Error).message)
    } finally {
      setBusy(false)
      setArmed(false)
      onDone()
    }
  }
  return (
    <>
      {!!message && <Body bold>{message}</Body>}
      <Button title={armed ? 'Tap again to confirm cancellation' : title} tone="danger" busy={busy} onPress={cancel} />
    </>
  )
}
