import { ref, onMounted, onUnmounted } from 'vue'
import { useAuthStore } from '../stores/auth'

// Show warning after 9 minutes idle (1 minute before the 10-minute access token expires)
const WARNING_IDLE_MS = 9 * 60 * 1000
export const COUNTDOWN_SECONDS = 60

const ACTIVITY_EVENTS = ['mousemove', 'keydown', 'click', 'touchstart', 'scroll'] as const

export const sessionWarningVisible = ref(false)
export const sessionCountdown = ref(COUNTDOWN_SECONDS)

let _warningTimer: ReturnType<typeof setTimeout> | null = null
let _countdownInterval: ReturnType<typeof setInterval> | null = null
let _authStore: ReturnType<typeof useAuthStore> | null = null

function stopAllTimers() {
  if (_warningTimer !== null) {
    clearTimeout(_warningTimer)
    _warningTimer = null
  }
  if (_countdownInterval !== null) {
    clearInterval(_countdownInterval)
    _countdownInterval = null
  }
}

function startWarningCountdown() {
  sessionWarningVisible.value = true
  sessionCountdown.value = COUNTDOWN_SECONDS

  _countdownInterval = setInterval(() => {
    sessionCountdown.value--
    if (sessionCountdown.value <= 0) {
      clearInterval(_countdownInterval!)
      _countdownInterval = null
      // SessionWarningModal watches sessionCountdown reaching 0 and handles logout
    }
  }, 1000)
}

function scheduleWarning() {
  if (!_authStore?.isAuthenticated.value) return
  stopAllTimers()
  _warningTimer = setTimeout(startWarningCountdown, WARNING_IDLE_MS)
}

export async function keepSessionActive() {
  stopAllTimers()
  sessionWarningVisible.value = false
  sessionCountdown.value = COUNTDOWN_SECONDS
  try {
    await _authStore?.refreshAccess()
  } catch {
    // HTTP layer handles refresh failure (clears auth on repeated failure)
  }
  scheduleWarning()
}

export function useInactivityTimer() {
  _authStore = useAuthStore()

  onMounted(() => {
    ACTIVITY_EVENTS.forEach(e => window.addEventListener(e, scheduleWarning, { passive: true }))
    scheduleWarning()
  })

  onUnmounted(() => {
    ACTIVITY_EVENTS.forEach(e => window.removeEventListener(e, scheduleWarning))
    stopAllTimers()
  })
}
