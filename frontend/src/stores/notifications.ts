import { computed, reactive } from 'vue'
import {
  deleteNotification,
  deleteReadNotifications,
  fetchNotificationUnreadCount,
  fetchNotifications as fetchNotificationList,
  markAllNotificationsRead,
  markNotificationRead,
  type AppNotification,
  type NotificationListParams
} from '../utils/notifications'
import { useAuthStore } from './auth'

const state = reactive({
  notifications: [] as AppNotification[],
  latestNotifications: [] as AppNotification[],
  unreadCount: 0,
  count: 0,
  loading: false,
  latestLoading: false,
  latestError: ''
})

function requireToken() {
  const auth = useAuthStore()
  return auth.state.accessToken
}

export function useNotificationsStore() {
  async function fetchNotifications(params: NotificationListParams = {}) {
    const token = requireToken()
    if (!token) {
      state.notifications = []
      state.count = 0
      return { items: [], count: 0 }
    }

    state.loading = true
    try {
      const result = await fetchNotificationList(token, params)
      state.notifications = result.items
      state.count = result.count
      return result
    } finally {
      state.loading = false
    }
  }

  async function fetchLatestNotifications(params: NotificationListParams = {}) {
    const token = requireToken()
    if (!token) {
      state.latestNotifications = []
      return { items: [], count: 0 }
    }

    state.latestLoading = true
    state.latestError = ''
    try {
      const result = await fetchNotificationList(token, { page_size: 5, ...params })
      state.latestNotifications = result.items
      return result
    } catch (error) {
      state.latestNotifications = []
      state.latestError = 'Não foi possível carregar as notificações.'
      throw error
    } finally {
      state.latestLoading = false
    }
  }

  async function fetchUnreadCount() {
    const token = requireToken()
    if (!token) {
      state.unreadCount = 0
      return 0
    }

    state.unreadCount = await fetchNotificationUnreadCount(token)
    return state.unreadCount
  }

  async function markRead(id: number) {
    const token = requireToken()
    if (!token) return null

    const updated = await markNotificationRead(token, id)
    state.notifications = state.notifications.map(item => item.id === id ? updated : item)
    state.latestNotifications = state.latestNotifications
      .map(item => item.id === id ? updated : item)
      .filter(item => !item.is_read)
    if (updated.is_read) {
      state.unreadCount = Math.max(0, state.unreadCount - 1)
    }
    return updated
  }

  async function markAllRead() {
    const token = requireToken()
    if (!token) return

    await markAllNotificationsRead(token)
    state.notifications = state.notifications.map(item => ({ ...item, is_read: true }))
    state.latestNotifications = state.latestNotifications.map(item => ({ ...item, is_read: true }))
    state.unreadCount = 0
  }

  async function deleteOne(id: number) {
    const token = requireToken()
    if (!token) return

    const existing = [...state.notifications, ...state.latestNotifications].find(item => item.id === id)
    await deleteNotification(token, id)
    state.notifications = state.notifications.filter(item => item.id !== id)
    state.latestNotifications = state.latestNotifications.filter(item => item.id !== id)
    state.count = Math.max(0, state.count - 1)
    if (existing && !existing.is_read) {
      state.unreadCount = Math.max(0, state.unreadCount - 1)
    }
  }

  async function deleteRead() {
    const token = requireToken()
    if (!token) return { deleted: 0 }

    const result = await deleteReadNotifications(token)
    state.notifications = state.notifications.filter(item => !item.is_read)
    state.latestNotifications = state.latestNotifications.filter(item => !item.is_read)
    state.count = Math.max(0, state.count - Number(result.deleted || 0))
    return result
  }

  function clear() {
    state.notifications = []
    state.latestNotifications = []
    state.unreadCount = 0
    state.count = 0
    state.loading = false
    state.latestLoading = false
    state.latestError = ''
  }

  return {
    state,
    notifications: computed(() => state.notifications),
    latestNotifications: computed(() => state.latestNotifications),
    unreadCount: computed(() => state.unreadCount),
    count: computed(() => state.count),
    loading: computed(() => state.loading),
    latestLoading: computed(() => state.latestLoading),
    latestError: computed(() => state.latestError),
    fetchNotifications,
    fetchLatestNotifications,
    fetchUnreadCount,
    markRead,
    markAllRead,
    deleteOne,
    deleteRead,
    clear
  }
}
