// Restaurant setup, desk operations and analytics for the customer app.
import apiClient, { fetchAllPages } from './api-client'
import { extractApiError } from './menu-api'

export interface Profile {
  is_published: boolean; description: string; cuisine: string; address: string; city: string; phone: string
  image_url: string | null; timezone: string
  accepts_reservations: boolean; accepts_advance_orders: boolean; accepts_takeaway: boolean
  tax_rate: string; packaging_fee: string; reservation_fee: string
  ordering_paused_until: string | null
  [key: string]: string | number | boolean | null
}
export interface Period { kind: 'dining' | 'kitchen'; weekday: number; name: string; open_minute: number; close_minute: number }
export interface SpecialDay { id: number; day: string; is_closed: boolean; open_minute: number | null; close_minute: number | null; note: string }
export interface TableInput {
  code: string; name: string; seats: number; section: string; is_outdoor: boolean; is_active: boolean
  under_maintenance: boolean; online_bookable: boolean; duration_minutes: number | null; turnover_buffer_minutes: number | null
}
export interface Table extends TableInput { id: number }
export interface ItemOption { group_name: string; name: string; price: string; single_choice: boolean; is_available: boolean }
export interface ItemDetail {
  image_url: string | null; dietary: string[]; prep_minutes: number; allow_takeaway: boolean; allow_dine_in: boolean; options: ItemOption[]
}
export interface DeskOrder {
  id: number; number: string; order_type: 'takeaway' | 'dine_in'; status: string; state: string; customer_name: string
  scheduled_for: string; estimated_ready_at: string; prep_start_at: string; prep_minutes: number; delayed: boolean
  notes: string; total?: string; payment?: { status: string } | null; reservation_status?: string
  pickup_locked: boolean; failed_pickup_attempts: number; cancel_reason: string
  items: { name: string; quantity: number; options: string[]; instructions: string }[]
}
export interface DeskReservation {
  id: number; reference: string; guest_name: string; guests: number; starts_at: string; status: string; state: string
  walk_in: boolean; notes: string; table: { code: string; section: string; seats: number }
  payment: { status: string } | null; checked_in_at: string | null; seated_at: string | null; cancel_reason: string
}
export interface FloorTable {
  id: number; code: string; name: string; seats: number; section: string; is_outdoor: boolean
  state: 'available' | 'reserved' | 'occupied' | 'unavailable'
  schedule: { id: number; reference: string; starts_at: string; guests: number; status: string }[]
}
export interface VerifyResult { verified: boolean; detail: string; attempts_remaining: number; code_replaced: boolean; locked: boolean }
export interface Activity { id: number; at: string; actor: string; action: string; entity: string; entity_id: number | null }

const get = async <T>(url: string, params?: Record<string, unknown>) => (await apiClient.get<T>(url, { params })).data

export const api = {
  profile: () => get<Profile>('/manage/profile'),
  saveProfile: (body: Partial<Profile>) => apiClient.put('/manage/profile', body),
  hours: () => get<{ periods: Period[]; special_days: SpecialDay[] }>('/manage/hours'),
  saveHours: (periods: Period[]) => apiClient.put('/manage/hours', { periods }),
  saveSpecialDay: (body: Omit<SpecialDay, 'id'>) => apiClient.put('/manage/special-days', body),
  deleteSpecialDay: (id: number) => apiClient.delete(`/manage/special-days/${id}`),
  tables: () => get<Table[]>('/manage/tables'),
  saveTable: (body: TableInput, id?: number) => (id ? apiClient.put(`/manage/tables/${id}`, body) : apiClient.post('/manage/tables', body)),
  deleteTable: (id: number) => apiClient.delete(`/manage/tables/${id}`),
  blocks: () => get<{ id: number; table_id: number | null; starts_at: string; ends_at: string; reason: string }[]>('/manage/blocks'),
  addBlock: (body: { table_id: number | null; starts_at: string; ends_at: string; reason: string }) => apiClient.post('/manage/blocks', body),
  deleteBlock: (id: number) => apiClient.delete(`/manage/blocks/${id}`),
  menuItems: () => fetchAllPages<{ id: number; name: string }>('/menu-items', { include_unavailable: true }),
  itemDetail: (id: number) => get<ItemDetail>(`/manage/menu-items/${id}`),
  saveItemDetail: (id: number, body: ItemDetail) => apiClient.put(`/manage/menu-items/${id}`, body),
  uploadImage: async (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return (await apiClient.post<{ url: string }>('/manage/images', form, { headers: { 'Content-Type': 'multipart/form-data' } })).data.url
  },

  orders: (view: string, q: string, delayed: boolean) => get<DeskOrder[]>('/desk/orders', { view, q, delayed }),
  orderAction: (id: number, action: string, reason = '') => apiClient.post(`/desk/orders/${id}/action`, { action, reason }),
  delayOrder: (id: number, minutes: number) => apiClient.post(`/desk/orders/${id}/delay`, { minutes }),
  // A wrong code is a normal answer (4xx with a result body), not an exception.
  verifyPickup: async (id: number, code: string): Promise<VerifyResult> => {
    const response = await apiClient.post<VerifyResult>(`/desk/orders/${id}/verify-pickup`, { code }, {
      validateStatus: (s) => s === 200 || s === 403 || s === 409 || s === 410 || s === 423 || s === 429,
    })
    return response.data
  },
  recoverPickup: (id: number, reason: string) => apiClient.post(`/desk/orders/${id}/recover-pickup`, { reason }),
  reservations: (day: string, days: number) => get<DeskReservation[]>('/desk/reservations', { day: day || undefined, days }),
  reservationAction: (id: number, action: string, reason = '') => apiClient.post(`/desk/reservations/${id}/action`, { action, reason }),
  floor: () => get<FloorTable[]>('/desk/floor'),
  walkIn: (table_id: number, guests: number) => apiClient.post('/desk/walk-ins', { table_id, guests }),
  activity: () => get<Activity[]>('/desk/activity'),
  analytics: (start?: string, end?: string) => get<Record<string, unknown>>('/restaurant-analytics', { start, end }),
}

export const errorText = (error: unknown) => extractApiError(error) ?? 'Something went wrong. Try again.'
export const when = (iso: string) => new Date(iso).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
export const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
