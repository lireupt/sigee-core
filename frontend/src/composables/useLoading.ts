import { computed, ref } from 'vue'

const DEFAULT_LOADING_MESSAGE = 'A processar...'

const activeCount = ref(0)
const messageStack = ref<string[]>([])

const isLoading = computed(() => activeCount.value > 0)
const loadingMessage = computed(() => {
  const lastMessage = messageStack.value[messageStack.value.length - 1]
  return lastMessage || DEFAULT_LOADING_MESSAGE
})

export function useLoading() {
  function showLoading(message = DEFAULT_LOADING_MESSAGE) {
    activeCount.value += 1
    messageStack.value = [...messageStack.value, message || DEFAULT_LOADING_MESSAGE]
  }

  function hideLoading() {
    activeCount.value = Math.max(0, activeCount.value - 1)
    messageStack.value = messageStack.value.slice(0, Math.max(0, messageStack.value.length - 1))
  }

  async function withLoading<T>(message: string, callback: () => Promise<T>) {
    showLoading(message)

    try {
      return await callback()
    } finally {
      hideLoading()
    }
  }

  return {
    isLoading,
    loadingMessage,
    showLoading,
    hideLoading,
    withLoading
  }
}
