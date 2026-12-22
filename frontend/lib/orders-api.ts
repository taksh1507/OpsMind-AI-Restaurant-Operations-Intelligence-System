import apiClient from '@/lib/api-client'

export type OrderStatus = 'new' | 'preparing' | 'ready' | 'completed'

export interface BoardOrder {
  id: number
  token: string
  order_type: 'dine_in' | 'takeaway'
  table_number: string | null
  customer_name: string | null
  status: OrderStatus
  placed_at: string
  items: { name: string; quantity: number }[]
}

export interface InvoiceData {
  invoice_number: string
  restaurant_name: string
  issued_at: string
  order_type: 'dine_in' | 'takeaway'
  table_number: string | null
  token: string | null
  customer_name: string | null
  payment_method: string
  items: { name: string; quantity: number; unit_price: string; line_total: string }[]
  subtotal: string
  tax_amount: string
  tax_rate_percent: string
  total: string
}

export interface TrackingView {
  token: string
  restaurant_name: string
  order_type: 'dine_in' | 'takeaway'
  table_number: string | null
  customer_name: string | null
  status: OrderStatus
  pickup_otp: string | null
  timeline: { status: OrderStatus; at: string }[]
  invoice: InvoiceData
}

export const STATUS_LABEL: Record<OrderStatus, string> = {
  new: 'Order received', preparing: 'Being prepared', ready: 'Ready', completed: 'Done',
}

export const fetchBoard = () => apiClient.get<{ orders: BoardOrder[] }>('/orders/board').then((r) => r.data.orders)
export const moveOrder = (id: number, status: 'preparing' | 'ready') => apiClient.post(`/orders/${id}/status`, { status })
export const handOver = (id: number, otp?: string) => apiClient.post(`/orders/${id}/handover`, { otp: otp || null })
export const fetchInvoice = (id: number) => apiClient.get<InvoiceData>(`/orders/${id}/invoice`).then((r) => r.data)
export const fetchTracking = (code: string) => apiClient.get<TrackingView>(`/public/track/${encodeURIComponent(code)}`).then((r) => r.data)
