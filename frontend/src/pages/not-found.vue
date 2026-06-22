<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()

const dashboardPath = computed(() => {
  const role = auth.appRole.value

  if (role === 'platform_admin') return '/administrator/dashboard'
  if (role === 'super_director') return '/super-director/dashboard'
  if (role === 'director' || role === 'course_director') return '/director/dashboard'
  if (role === 'student') return '/student/dashboard'
  if (role === 'company') return '/company/dashboard'

  return '/login'
})

function goBack() {
  router.back()
}
</script>

<template>
  <main class="flex min-h-screen items-center justify-center bg-default px-4 py-10">
    <UPageCard
      title="Página não encontrada"
      description="A página que tentou aceder não existe ou foi movida."
      icon="i-lucide-circle-alert"
      variant="subtle"
      class="w-full max-w-xl"
    >
      <template #footer>
        <div class="flex flex-col gap-3 sm:flex-row sm:justify-end">
          <UButton
            color="neutral"
            variant="ghost"
            label="Voltar atrás"
            icon="i-lucide-arrow-left"
            @click="goBack"
          />
          <UButton
            :to="dashboardPath"
            label="Voltar ao painel"
            icon="i-lucide-layout-dashboard"
          />
        </div>
      </template>
    </UPageCard>
  </main>
</template>
