import { httpRequest } from '../lib/http'

type PaginatedResponse<T> = {
  count?: number
  results?: T[]
}

export type AppNotification = {
  id: number
  type: string
  title: string
  message: string
  link?: string
  target_url?: string
  metadata?: Record<string, unknown>
  is_read: boolean
  created_at: string
  updated_at?: string
  read_at?: string | null
  deleted_at?: string | null
}

export type NotificationListParams = {
  is_read?: boolean | string
  page?: number
  page_size?: number
}

export type NotificationListResult = {
  items: AppNotification[]
  count: number
}

function buildQuery(params: NotificationListParams = {}) {
  const query = new URLSearchParams()

  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    query.set(key, String(value))
  }

  return query.toString()
}

function normalizePaginated(data: PaginatedResponse<AppNotification> | AppNotification[]): NotificationListResult {
  if (Array.isArray(data)) {
    return {
      items: data,
      count: data.length
    }
  }

  return {
    items: Array.isArray(data.results) ? data.results : [],
    count: Number.isFinite(data.count) ? Number(data.count) : 0
  }
}

export function notificationTarget(notification: AppNotification) {
  const target = notification.target_url || notification.link || ''
  const assignmentId = notification.metadata?.assignment_id
  if (!assignmentId || !target.startsWith('/director/assignments/')) return target
  if (notification.type === 'pending_daily_log_review') {
    return `/director/daily-logs/assignments/${assignmentId}?scope=pending_validation`
  }
  if (notification.type === 'pending_exception') {
    return `/director/daily-logs/assignments/${assignmentId}?scope=pending_exception`
  }
  return target
}

export function notificationDelivery(notification: AppNotification) {
  const value = notification.metadata?.notification_delivery
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'actionable' || normalized === 'supervision' || normalized === 'fyi') return normalized
  return 'actionable'
}

export function notificationTypeLabel(type: string | null | undefined) {
  const normalized = String(type || '').trim().toLowerCase()
  if (normalized === 'tutor_assigned') return 'Tutor atribuído'
  if (normalized === 'tutor_reassigned') return 'Tutor substituído'
  if (normalized === 'tutor_removed') return 'Tutor removido'
  if (normalized === 'assignment_needs_reassignment') return 'Sem tutor'
  if (normalized === 'tutor_deactivated_fallback') return 'Tutor desativado'
  if (normalized === 'assignment_orphaned') return 'Inconsistência'
  return ''
}

export function notificationTypeColor(type: string | null | undefined) {
  const normalized = String(type || '').trim().toLowerCase()
  if (normalized === 'assignment_needs_reassignment') return 'warning'
  if (normalized === 'assignment_orphaned') return 'error'
  if (normalized === 'tutor_assigned' || normalized === 'tutor_reassigned') return 'success'
  if (normalized === 'tutor_removed' || normalized === 'tutor_deactivated_fallback') return 'info'
  return 'neutral'
}

export async function fetchNotifications(token: string, params: NotificationListParams = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/notifications/?${query}` : '/api/notifications/'
  const data = await httpRequest<PaginatedResponse<AppNotification> | AppNotification[]>(path, { token })
  return normalizePaginated(data)
}

export async function fetchNotificationUnreadCount(token: string) {
  const data = await httpRequest<{ unread_count?: number }>('/api/notifications/unread-count/', { token })
  return Number(data.unread_count || 0)
}

export function markNotificationRead(token: string, id: number) {
  return httpRequest<AppNotification>(`/api/notifications/${id}/mark-read/`, {
    method: 'POST',
    token
  })
}

export function markAllNotificationsRead(token: string) {
  return httpRequest<void>('/api/notifications/mark-all-read/', {
    method: 'POST',
    token
  })
}

export function deleteNotification(token: string, id: number) {
  return httpRequest<void>(`/api/notifications/${id}/`, {
    method: 'DELETE',
    token
  })
}

export function deleteReadNotifications(token: string) {
  return httpRequest<{ deleted?: number }>('/api/notifications/delete-read/', {
    method: 'DELETE',
    token
  })
}
