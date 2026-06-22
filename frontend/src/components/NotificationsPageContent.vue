<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useNotificationsStore } from '../stores/notifications'
import {
  notificationTarget,
  notificationTypeColor,
  notificationTypeLabel,
  type AppNotification
} from '../utils/notifications'

const router = useRouter()
const notificationsStore = useNotificationsStore()
const selectedFilter = ref<'all' | 'unread'>('all')
const error = ref('')

const filterItems = [{
  label: 'Todas',
  value: 'all'
}, {
  label: 'Não lidas',
  value: 'unread'
}]

const filterParams = computed(() => ({
  page_size: 100,
  ...(selectedFilter.value === 'unread' ? { is_read: false } : {})
}))

function formatDateTime(value: string) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''

  return new Intl.DateTimeFormat('pt-PT', {
    dateStyle: 'short',
    timeStyle: 'short'
  }).format(date)
}

async function loadNotifications() {
  error.value = ''
  try {
    await Promise.all([
      notificationsStore.fetchNotifications(filterParams.value),
      notificationsStore.fetchUnreadCount()
    ])
  } catch {
    error.value = 'Não foi possível carregar as notificações.'
  }
}

async function markRead(notification: AppNotification) {
  if (notification.is_read) return

  try {
    await notificationsStore.markRead(notification.id)
  } catch {
    error.value = 'Não foi possível marcar a notificação como lida.'
  }
}

async function markAllRead() {
  error.value = ''
  try {
    await notificationsStore.markAllRead()
    await loadNotifications()
  } catch {
    error.value = 'Não foi possível marcar as notificações como lidas.'
  }
}

async function deleteNotification(notification: AppNotification) {
  error.value = ''
  try {
    await notificationsStore.deleteOne(notification.id)
    await notificationsStore.fetchUnreadCount()
  } catch {
    error.value = 'Não foi possível apagar a notificação.'
  }
}

async function deleteReadNotifications() {
  error.value = ''
  try {
    await notificationsStore.deleteRead()
    await loadNotifications()
  } catch {
    error.value = 'Não foi possível apagar as notificações lidas.'
  }
}

async function openNotification(notification: AppNotification) {
  await markRead(notification)
  const target = notificationTarget(notification)
  if (target) {
    await router.push(target)
  }
}

onMounted(() => {
  void loadNotifications()
})

watch(selectedFilter, () => {
  void loadNotifications()
})
</script>

<template>
  <UDashboardPanel id="notifications">
    <UDashboardNavbar title="Notificações">
      <template #leading>
        <UDashboardSidebarCollapse />
      </template>

      <template #trailing>
        <UBadge :label="notificationsStore.unreadCount.value" variant="subtle" />
      </template>

      <template #right>
        <UTabs
          v-model="selectedFilter"
          :items="filterItems"
          :content="false"
          size="xs"
        />
      </template>
    </UDashboardNavbar>

    <div class="flex flex-1 flex-col gap-4 overflow-y-auto p-4 sm:p-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <p class="text-sm text-muted">
          {{ notificationsStore.count.value }} notificações
        </p>
        <UButton
          label="Marcar todas como lidas"
          icon="i-lucide-check-check"
          color="neutral"
          variant="outline"
          :disabled="notificationsStore.unreadCount.value === 0"
          @click="markAllRead"
        />
        <UButton
          label="Apagar lidas"
          icon="i-lucide-trash-2"
          color="neutral"
          variant="outline"
          @click="deleteReadNotifications"
        />
      </div>

      <UAlert
        v-if="error"
        color="error"
        variant="soft"
        icon="i-lucide-circle-alert"
        :description="error"
      />

      <div
        v-if="notificationsStore.loading.value"
        class="rounded-lg border border-default bg-elevated/20 px-4 py-10 text-center text-sm text-muted"
      >
        A carregar...
      </div>

      <div
        v-else-if="notificationsStore.notifications.value.length === 0"
        class="rounded-lg border border-dashed border-default px-4 py-10 text-center text-sm text-muted"
      >
        Sem notificações.
      </div>

      <div v-else class="divide-y divide-default overflow-hidden rounded-lg border border-default bg-default">
        <article
          v-for="notification in notificationsStore.notifications.value"
          :key="notification.id"
          class="group flex gap-3 p-4 transition-colors hover:bg-elevated/50"
        >
          <button
            type="button"
            class="flex min-w-0 flex-1 gap-3 text-left"
            @click="openNotification(notification)"
          >
            <span
              class="mt-1.5 size-2.5 shrink-0 rounded-full"
              :class="notification.is_read ? 'bg-transparent' : 'bg-primary'"
            />
            <span class="min-w-0 flex-1">
              <span class="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                <span class="flex min-w-0 flex-wrap items-center gap-2">
                  <strong class="text-sm font-semibold text-highlighted">{{ notification.title }}</strong>
                  <UBadge
                    v-if="notificationTypeLabel(notification.type)"
                    size="xs"
                    :color="notificationTypeColor(notification.type)"
                    variant="subtle"
                  >
                    {{ notificationTypeLabel(notification.type) }}
                  </UBadge>
                </span>
                <time class="text-xs text-muted" :datetime="notification.created_at">
                  {{ formatDateTime(notification.created_at) }}
                </time>
              </span>
              <span class="mt-1 block text-sm text-muted">{{ notification.message }}</span>
            </span>
          </button>

          <UButton
            v-if="!notification.is_read"
            label="Marcar como lida"
            icon="i-lucide-check"
            color="neutral"
            variant="ghost"
            size="xs"
            class="shrink-0 self-start"
            @click="markRead(notification)"
          />
          <UButton
            icon="i-lucide-trash-2"
            aria-label="Apagar notificação"
            color="neutral"
            variant="ghost"
            size="xs"
            class="shrink-0 self-start"
            @click="deleteNotification(notification)"
          />
        </article>
      </div>
    </div>
  </UDashboardPanel>
</template>
