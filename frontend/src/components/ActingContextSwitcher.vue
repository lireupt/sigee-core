<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { resolvePostLoginPath } from '../utils/identity'

defineProps<{
  collapsed?: boolean
}>()

const auth = useAuthStore()
const router = useRouter()

const contextOptions = computed(() =>
  (auth.state.allowedContexts || []).map(entry => ({
    label: contextOptionLabel(entry.code, entry.label),
    value: entry.code,
    defaultRoute: entry.defaultRoute
  }))
)

const activeContextLabel = computed(() => {
  const current = contextOptions.value.find(item => item.value === auth.state.selectedContext)
  return current?.label || auth.roleLabel.value
})

function contextOptionLabel(code: string | null | undefined, fallback: string) {
  const normalized = String(code || '').trim().toLowerCase()
  if (normalized === 'director' || normalized === 'course_director') {
    return 'Diretor de Curso'
  }
  if (normalized === 'super_director') {
    return 'Super Diretor'
  }
  return fallback
}

async function applySelectedContext(value: string | number) {
  const nextValue = String(value || '').trim().toLowerCase()
  if (!nextValue || !(await auth.setSelectedContext(nextValue))) {
    return
  }

  const selected = contextOptions.value.find(entry => entry.value === nextValue)
  const fallbackRoute = resolvePostLoginPath({
    selectedContext: nextValue,
    role: auth.state.role,
    actualRole: auth.state.actualRole
  })

  await router.replace(selected?.defaultRoute || fallbackRoute)
}
</script>

<template>
  <div
    v-if="!collapsed && auth.hasMultipleContexts.value"
    class="rounded-xl border border-default bg-default/60 p-3"
  >
    <div class="space-y-2">
      <div>
        <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">
          Mudar modo
        </p>
        <p class="text-xs text-toned">
          {{ activeContextLabel }}
        </p>
      </div>

      <USelect
        :model-value="auth.state.selectedContext || ''"
        :items="contextOptions"
        class="w-full"
        size="sm"
        @update:model-value="applySelectedContext"
      />
    </div>
  </div>
</template>
