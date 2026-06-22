<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import type { DropdownMenuItem } from '@nuxt/ui'
import { useColorMode } from '@vueuse/core'
import { useLoading } from '../composables/useLoading'
import { useAuthStore } from '../stores/auth'
import { clearCompanyBranding, getCompanyBranding, loadCompanyBranding } from '../utils/companyBranding'
import { resolvePostLoginPath, resolveProfilePath } from '../utils/identity'

defineProps<{
  collapsed?: boolean
}>()

const colorMode = useColorMode()
const router = useRouter()
const auth = useAuthStore()
const { withLoading } = useLoading()
const companyBranding = getCompanyBranding()
const dropdownOpen = ref(false)
const profileTarget = computed(() => resolveProfilePath(auth.appRole.value))
const avatarIcon = computed(() => auth.appRole.value === 'company' ? 'i-lucide-building-2' : 'i-lucide-user-round')
const avatarSrc = computed(() =>
  auth.appRole.value === 'company'
    ? companyBranding.logoUrl || undefined
    : auth.state.picture ?? undefined
)
const contextMenuItems = computed<DropdownMenuItem[]>(() =>
  (auth.state.allowedContexts || []).map(entry => ({
    label: contextOptionLabel(entry.code, entry.label),
    icon: auth.state.selectedContext === entry.code ? 'i-lucide-check' : 'i-lucide-arrow-right-left',
    onSelect: () => {
      void applySelectedContext(entry.code)
    }
  }))
)
const activeContextLabel = computed(() => {
  const selected = (auth.state.allowedContexts || []).find(entry => entry.code === auth.state.selectedContext)
  return contextOptionLabel(selected?.code || auth.state.selectedContext || auth.state.actualRole || auth.state.role, selected?.label || auth.roleLabel.value)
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

async function goToProfile() {
  dropdownOpen.value = false
  await router.push(profileTarget.value)
}

async function applySelectedContext(value: string | number) {
  const nextValue = String(value || '').trim().toLowerCase()
  if (!nextValue || !(await auth.setSelectedContext(nextValue))) {
    return
  }

  dropdownOpen.value = false
  const selected = (auth.state.allowedContexts || []).find(entry => entry.code === nextValue)
  const fallbackRoute = resolvePostLoginPath({
    selectedContext: nextValue,
    role: auth.state.role,
    actualRole: auth.state.actualRole
  })

  await router.replace(selected?.defaultRoute || fallbackRoute)
}

async function handleLogout() {
  await withLoading('A terminar sessão...', async () => {
    clearCompanyBranding()
    await auth.logout()
    await router.replace('/')
  })
}

async function syncCompanyBranding() {
  if (auth.appRole.value !== 'company' || !auth.state.accessToken) {
    clearCompanyBranding()
    return
  }
  await loadCompanyBranding(auth.state.accessToken)
}

onMounted(() => {
  void syncCompanyBranding()
})

watch(
  () => [auth.appRole.value, auth.state.accessToken] as const,
  () => {
    void syncCompanyBranding()
  }
)

const items = computed<DropdownMenuItem[][]>(() => [
  [{
    label: 'Abrir perfil',
    icon: 'i-lucide-user-round',
    onSelect: () => {
      void goToProfile()
    }
  }],
  [{
    label: auth.state.userEmail ?? 'Conta autenticada',
    icon: 'i-lucide-mail'
  }, {
    label: `Modo atual: ${activeContextLabel.value}`,
    icon: 'i-lucide-shield'
  }, {
    label: `Identidade: ${auth.state.identityType === 'company'
      ? 'Empresa'
      : auth.state.identityType === 'student'
        ? 'Aluno'
        : auth.state.identityType === 'school_staff'
          ? 'Equipa escolar'
          : auth.state.identityType === 'platform_admin'
            ? 'Administração da plataforma'
            : 'Sessão autenticada'}`,
    icon: 'i-lucide-badge-check'
  }],
  ...(auth.hasMultipleContexts.value
    ? [[{
        label: 'Mudar modo de trabalho',
        icon: 'i-lucide-arrow-right-left',
        children: contextMenuItems.value
      }]]
    : []),
  [{
    label: 'Tema',
    icon: 'i-lucide-palette',
    children: [{
      label: 'Claro',
      icon: 'i-lucide-sun',
      type: 'checkbox',
      checked: colorMode.value === 'light',
      onSelect(e: Event) {
        e.preventDefault()

        colorMode.value = 'light'
      }
    }, {
      label: 'Escuro',
      icon: 'i-lucide-moon',
      type: 'checkbox',
      checked: colorMode.value === 'dark',
      onUpdateChecked(checked: boolean) {
        if (checked) {
          colorMode.value = 'dark'
        }
      },
      onSelect(e: Event) {
        e.preventDefault()
      }
    }]
  }],
  [{
    label: 'Terminar sessão',
    icon: 'i-lucide-log-out',
    onSelect: () => {
      void handleLogout()
    }
  }]
])
</script>

<template>
  <UDropdownMenu
    v-model:open="dropdownOpen"
    :items="items"
    :content="{ align: 'end', collisionPadding: 12 }"
    :ui="{ content: 'w-56' }"
  >
    <button
      type="button"
      class="flex max-w-full min-w-0 items-center gap-2 rounded-xl py-2 text-left transition-colors hover:bg-elevated/60"
      :class="collapsed ? 'size-10 justify-center px-0' : 'w-full items-center px-1.5'"
    >
      <UAvatar
        :src="avatarSrc"
        :alt="auth.displayName.value"
        :icon="avatarIcon"
        size="md"
      />

      <div v-if="!collapsed" class="min-w-0 flex-1 overflow-hidden">
        <p class="truncate text-sm font-medium text-highlighted" :title="auth.displayName.value">
          {{ auth.displayName.value }}
        </p>
        <p class="truncate text-xs text-muted">
          {{ auth.roleLabel.value }}
        </p>
      </div>

      <UIcon
        v-if="!collapsed"
        name="i-lucide-ellipsis-vertical"
        class="shrink-0 text-muted"
      />
    </button>
  </UDropdownMenu>
</template>
