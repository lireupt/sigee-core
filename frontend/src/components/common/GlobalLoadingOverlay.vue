<script setup lang="ts">
import { useLoading } from '../../composables/useLoading'

const { isLoading, loadingMessage } = useLoading()
</script>

<template>
  <Transition name="global-loading-fade">
    <div
      v-if="isLoading"
      class="fixed inset-0 z-[9999] flex items-center justify-center bg-gray-950/55 px-4 backdrop-blur-sm"
      aria-live="polite"
      aria-busy="true"
      role="status"
    >
      <div class="flex w-full max-w-sm flex-col items-center gap-4 rounded-lg border border-white/15 bg-white/95 px-8 py-7 text-gray-950 shadow-2xl dark:bg-gray-900/95 dark:text-white">
        <span
          class="h-10 w-10 animate-spin rounded-full border-4 border-gray-300 border-t-primary dark:border-gray-700 dark:border-t-primary"
          aria-hidden="true"
        />
        <p class="text-center text-sm font-medium">
          {{ loadingMessage }}
        </p>
        <p class="text-center text-xs text-gray-500 dark:text-gray-400">
          Aguarde até a operação terminar.
        </p>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.global-loading-fade-enter-active,
.global-loading-fade-leave-active {
  transition: opacity 160ms ease;
}

.global-loading-fade-enter-from,
.global-loading-fade-leave-to {
  opacity: 0;
}
</style>
