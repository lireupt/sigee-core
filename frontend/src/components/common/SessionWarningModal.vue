<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  sessionWarningVisible,
  sessionCountdown,
  keepSessionActive,
  COUNTDOWN_SECONDS
} from '../../composables/useInactivityTimer'

const auth = useAuthStore()
const router = useRouter()

const loggingOut = ref(false)
const loggingOutCountdown = ref(5)
let loggingOutTimer: ReturnType<typeof setInterval> | null = null

watch(sessionCountdown, async (val) => {
  if (val <= 0 && !loggingOut.value) {
    loggingOut.value = true
    loggingOutCountdown.value = 5

    loggingOutTimer = setInterval(() => {
      loggingOutCountdown.value--
      if (loggingOutCountdown.value <= 0) {
        clearInterval(loggingOutTimer!)
        loggingOutTimer = null
        executeLogout()
      }
    }, 1000)
  }
})

async function executeLogout() {
  sessionWarningVisible.value = false
  loggingOut.value = false
  loggingOutCountdown.value = 5
  await auth.logout()
  router.push('/')
}

async function handleKeepSession() {
  await keepSessionActive()
}

const progressPercent = () =>
  Math.round((sessionCountdown.value / COUNTDOWN_SECONDS) * 100)
</script>

<template>
  <UModal
    :open="sessionWarningVisible || loggingOut"
    :dismissible="false"
    :close="false"
    :ui="{ content: 'max-w-md' }"
  >
    <template #content>
      <div class="p-6 text-center space-y-5">
        <!-- Logging out phase -->
        <template v-if="loggingOut">
          <div class="flex justify-center">
            <div class="w-14 h-14 rounded-full bg-red-100 flex items-center justify-center">
              <UIcon name="i-lucide-log-out" class="w-7 h-7 text-red-600" />
            </div>
          </div>
          <div class="space-y-1">
            <h2 class="text-lg font-semibold text-gray-900">A sair...</h2>
            <p class="text-sm text-gray-500">
              A sua sessão expirou. Será redirecionado em
              <span class="font-semibold text-red-600">{{ loggingOutCountdown }}s</span>.
            </p>
          </div>
          <UProgress :value="loggingOutCountdown" :max="5" color="error" size="sm" />
        </template>

        <!-- Warning phase -->
        <template v-else>
          <div class="flex justify-center">
            <div class="w-14 h-14 rounded-full bg-amber-100 flex items-center justify-center">
              <UIcon name="i-lucide-clock" class="w-7 h-7 text-amber-600" />
            </div>
          </div>
          <div class="space-y-1">
            <h2 class="text-lg font-semibold text-gray-900">Sessão prestes a expirar</h2>
            <p class="text-sm text-gray-500">
              Deseja manter-se na plataforma? A sessão termina em
            </p>
            <p class="text-3xl font-bold text-amber-600 tabular-nums">
              {{ sessionCountdown }}s
            </p>
          </div>
          <UProgress :value="progressPercent()" :max="100" color="warning" size="sm" />
          <div class="flex flex-col gap-2 pt-1">
            <UButton
              label="Manter sessão"
              color="primary"
              block
              @click="handleKeepSession"
            />
            <UButton
              label="Terminar sessão"
              color="neutral"
              variant="ghost"
              block
              @click="executeLogout"
            />
          </div>
        </template>
      </div>
    </template>
  </UModal>
</template>
