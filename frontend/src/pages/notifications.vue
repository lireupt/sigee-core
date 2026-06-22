<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { resolveNotificationsRoute } from '../utils/notificationRoutes'

const auth = useAuthStore()
const router = useRouter()

onMounted(() => {
  void router.replace(resolveNotificationsRoute(auth.appRole.value))
})
</script>

<template>
  <UDashboardPanel id="notifications-redirect">
    <div class="flex flex-1 items-center justify-center p-6 text-sm text-muted">
      A abrir notificações...
    </div>
  </UDashboardPanel>
</template>
