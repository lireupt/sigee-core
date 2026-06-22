<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useNotificationsStore } from '../stores/notifications'
import {
  notificationTarget,
  notificationTypeColor,
  notificationTypeLabel,
  type AppNotification
} from '../utils/notifications'
import { resolveNotificationsRoute } from '../utils/notificationRoutes'

defineProps<{
  collapsed?: boolean
}>()

const router = useRouter()
const auth = useAuthStore()
const notificationsStore = useNotificationsStore()
const popoverOpen = ref(false)

const unreadLabel = computed(() => {
  const count = notificationsStore.unreadCount.value
  if (count > 99) return '99+'
  return count > 0 ? String(count) : ''
})

function formatDateTime(value: string) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''

  return new Intl.DateTimeFormat('pt-PT', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  }).format(date)
}

async function refreshUnreadCount() {
  if (!auth.state.accessToken) {
    notificationsStore.clear()
    return
  }

  await notificationsStore.fetchUnreadCount().catch(() => {})
}

async function refreshLatest() {
  if (!auth.state.accessToken) return

  await notificationsStore.fetchUnreadCount().catch(() => null)
  await notificationsStore.fetchLatestNotifications({
    page_size: 5,
    is_read: false
  }).catch(() => null)
}

async function openNotification(notification: AppNotification) {
  if (!notification.is_read) {
    await notificationsStore.markRead(notification.id).catch(() => null)
  }

  popoverOpen.value = false
  const target = notificationTarget(notification)
  if (target) {
    await router.push(target)
  }
}

async function markAllRead() {
  await notificationsStore.markAllRead().catch(() => null)
  await refreshLatest()
}

async function goToNotifications() {
  popoverOpen.value = false
  await router.push(resolveNotificationsRoute(auth.appRole.value))
}

onMounted(() => {
  void refreshUnreadCount()
})

watch(
  () => auth.state.accessToken,
  () => {
    void refreshUnreadCount()
  }
)
</script>

<template>
  <UPopover
    v-model:open="popoverOpen"
    :content="{ align: 'end', collisionPadding: 12 }"
    @update:open="value => value && refreshLatest()"
  >
    <button
      type="button"
      class="relative flex min-w-0 items-center gap-2 overflow-hidden rounded-xl px-3 py-2 text-left transition-colors hover:bg-elevated/60"
      :class="collapsed ? 'size-10 justify-center px-0' : 'w-full'"
      aria-label="Notificações"
    >
      <UIcon name="i-lucide-bell" class="size-5 shrink-0 text-muted" />
      <span v-if="!collapsed" class="truncate text-sm font-medium text-highlighted">Notificações</span>
      <span
        v-if="unreadLabel"
        class="absolute right-1.5 top-1 inline-flex min-w-4 items-center justify-center rounded-full bg-error px-1 text-[10px] font-semibold leading-4 text-white"
      >
        {{ unreadLabel }}
      </span>
    </button>

    <template #content>
      <div class="w-80 p-2">
        <div class="flex items-center justify-between gap-2 px-2 py-1.5">
          <h2 class="text-sm font-semibold text-highlighted">
            Notificações
          </h2>
          <UButton
            label="Ver todas"
            size="xs"
            variant="ghost"
            color="neutral"
            @click.prevent.stop="goToNotifications"
          />
        </div>

        <div v-if="notificationsStore.latestLoading.value" class="px-2 py-6 text-center text-sm text-muted">
          A carregar notificações...
        </div>

        <div
          v-else-if="notificationsStore.latestError.value"
          class="rounded-lg border border-error/30 bg-error/5 px-4 py-6 text-center text-sm text-error"
        >
          Não foi possível carregar as notificações.
        </div>

        <div
          v-else-if="notificationsStore.latestNotifications.value.length === 0"
          class="rounded-lg border border-dashed border-default px-4 py-6 text-center text-sm text-muted"
        >
          Sem notificações por ler.
        </div>

        <div v-else class="max-h-96 overflow-y-auto py-1">
          <button
            v-for="notification in notificationsStore.latestNotifications.value"
            :key="notification.id"
            type="button"
            class="flex w-full min-w-0 gap-3 rounded-lg px-2 py-2.5 text-left transition-colors hover:bg-elevated/60"
            @click="openNotification(notification)"
          >
            <span
              class="mt-1 size-2 shrink-0 rounded-full"
              :class="notification.is_read ? 'bg-transparent' : 'bg-primary'"
            />
            <span class="min-w-0 flex-1">
              <span class="flex items-start justify-between gap-3">
                <span class="min-w-0 space-y-1">
                  <span class="block truncate text-sm font-medium text-highlighted">{{ notification.title }}</span>
                  <UBadge
                    v-if="notificationTypeLabel(notification.type)"
                    size="xs"
                    :color="notificationTypeColor(notification.type)"
                    variant="subtle"
                  >
                    {{ notificationTypeLabel(notification.type) }}
                  </UBadge>
                </span>
                <time class="shrink-0 text-xs text-muted" :datetime="notification.created_at">
                  {{ formatDateTime(notification.created_at) }}
                </time>
              </span>
              <span class="mt-0.5 line-clamp-2 text-sm text-muted">{{ notification.message }}</span>
            </span>
          </button>
        </div>

        <div class="mt-1 border-t border-default px-2 pt-2">
          <UButton
            label="Marcar todas como lidas"
            icon="i-lucide-check-check"
            size="sm"
            variant="ghost"
            color="neutral"
            block
            :disabled="notificationsStore.unreadCount.value === 0"
            @click.prevent.stop="markAllRead"
          />
        </div>
      </div>
    </template>
  </UPopover>
</template>
