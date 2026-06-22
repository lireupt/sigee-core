<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import {
  fetchPlatformContext,
  fetchSchoolYears,
  summarizePlatformAdminError,
  type SchoolYear
} from '../../utils/platformAdmin'

const auth = useAuthStore()

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const requiresSetup = ref(false)
const schoolYears = ref<SchoolYear[]>([])

type UiColor = 'warning' | 'success' | 'neutral' | 'error' | 'info' | 'primary' | 'secondary'

const plannedCount = computed(() =>
  schoolYears.value.filter(item => (item.status || '').toLowerCase() === 'planned').length
)
const closedCount = computed(() =>
  schoolYears.value.filter(item => (item.status || '').toLowerCase() === 'closed').length
)

const activeYear = computed(() =>
  schoolYears.value.find(item => item.code === activeYearCode.value) || null
)

const importantAlerts = computed(() => {
  const alerts: Array<{
    color: UiColor
    icon: string
    title: string
    description: string
    to: string
    label: string
  }> = []
  if (requiresSetup.value) {
    alerts.push({
      color: 'warning',
      icon: 'i-lucide-triangle-alert',
      title: 'Ano letivo por configurar',
      description: 'Ative um ano letivo para permitir o funcionamento normal dos processos da plataforma.',
      to: '/administrator/school-years',
      label: 'Configurar ano letivo'
    })
  }

  if (plannedCount.value > 0) {
    alerts.push({
      color: 'info',
      icon: 'i-lucide-calendar-range',
      title: 'Existem anos letivos planeados',
      description: `${plannedCount.value} ano(s) letivo(s) preparado(s) aguardam acompanhamento.`,
      to: '/administrator/school-years',
      label: 'Ver anos letivos'
    })
  }

  return alerts
})

const platformStatus = computed(() => [
  {
    title: 'Disponibilidade',
    value: requiresSetup.value ? 'Configuração necessária' : 'Operacional',
    description: requiresSetup.value ? 'Falta ativar um ano letivo.' : 'Existe um ano letivo ativo.',
    icon: requiresSetup.value ? 'i-lucide-triangle-alert' : 'i-lucide-circle-check',
    color: (requiresSetup.value ? 'warning' : 'success') as UiColor
  },
  {
    title: 'Anos letivos registados',
    value: String(schoolYears.value.length),
    description: `${closedCount.value} fechado(s), ${plannedCount.value} planeado(s).`,
    icon: 'i-lucide-calendar-days',
    color: 'primary' as UiColor
  },
  {
    title: 'Perfil institucional',
    value: 'Configurável',
    description: 'Dados oficiais da escola ou agrupamento.',
    icon: 'i-lucide-building-2',
    color: 'neutral' as UiColor
  }
])

const quickActions = computed(() => [
  {
    label: requiresSetup.value ? 'Configurar ano letivo' : 'Gerir anos letivos',
    description: requiresSetup.value ? 'Necessário para iniciar a operação.' : 'Consultar, ativar ou fechar anos letivos.',
    icon: 'i-lucide-calendar-range',
    to: '/administrator/school-years',
    color: (requiresSetup.value ? 'warning' : 'primary') as UiColor
  },
  {
    label: 'Atualizar perfil institucional',
    description: 'Manter contactos, morada e identidade institucional.',
    icon: 'i-lucide-building-2',
    to: '/administrator/institution-profile',
    color: 'neutral' as UiColor
  },
  {
    label: 'Consultar auditoria',
    description: 'Acompanhar alterações relevantes na plataforma.',
    icon: 'i-lucide-history',
    to: '/administrator/audit',
    color: 'neutral' as UiColor
  }
])

async function loadDashboard() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const [context, years] = await Promise.all([
      fetchPlatformContext(auth.state.accessToken),
      fetchSchoolYears(auth.state.accessToken)
    ])

    activeYearCode.value = context.active_school_year?.code || ''
    requiresSetup.value = context.requires_setup === true || context.has_active_school_year === false
    schoolYears.value = years
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível carregar o resumo de administração.')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadDashboard()
})
</script>

<template>
  <UDashboardPanel id="admin-dashboard">
    <template #header>
      <UDashboardNavbar title="Administração">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex justify-end">
          <UButton
            label="Atualizar"
            color="neutral"
            variant="outline"
            icon="i-lucide-rotate-ccw"
            :loading="loading"
            @click="loadDashboard"
          />
        </div>

        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <UPageCard
          title="Ano letivo"
          :description="activeYearCode ? 'Contexto ativo da plataforma.' : 'Ainda não existe um ano letivo ativo.'"
          icon="i-lucide-calendar-check-2"
          variant="subtle"
        >
          <template #body>
            <div class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
              <div class="space-y-2">
                <p class="text-3xl font-semibold text-highlighted">
                  {{ activeYearCode || 'Sem ano ativo' }}
                </p>
                <p class="text-sm text-toned">
                  {{ activeYear ? 'Ano letivo atualmente em uso pelos fluxos da plataforma.' : 'Defina um ano letivo ativo para iniciar a operação.' }}
                </p>
              </div>
              <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                <p class="text-xs font-medium uppercase text-toned">Estado</p>
                <UBadge class="mt-2" :color="requiresSetup ? 'warning' : 'success'" variant="subtle">
                  {{ requiresSetup ? 'Requer configuração' : 'Ativo' }}
                </UBadge>
              </div>
            </div>
          </template>
        </UPageCard>

        <div v-if="importantAlerts.length > 0" class="space-y-3">
          <UAlert
            v-for="alert in importantAlerts"
            :key="alert.title"
            :color="alert.color"
            variant="soft"
            :icon="alert.icon"
            :title="alert.title"
            :description="alert.description"
          >
            <template #actions>
              <UButton :to="alert.to" :color="alert.color" variant="solid" :label="alert.label" />
            </template>
          </UAlert>
        </div>

        <section class="space-y-3">
          <h2 class="text-base font-semibold text-highlighted">Estado da plataforma</h2>
          <div class="grid gap-4 lg:grid-cols-3">
            <div
              v-for="item in platformStatus"
              :key="item.title"
              class="rounded-xl border border-default bg-default/40 px-4 py-4"
            >
              <div class="flex items-start justify-between gap-3">
                <div class="min-w-0">
                  <p class="text-sm font-medium text-toned">{{ item.title }}</p>
                  <p class="mt-2 text-xl font-semibold text-highlighted">{{ item.value }}</p>
                  <p class="mt-1 text-sm text-toned">{{ item.description }}</p>
                </div>
                <UIcon :name="item.icon" class="mt-0.5 size-5 shrink-0 text-primary" />
              </div>
            </div>
          </div>
        </section>

        <section class="space-y-3">
          <h2 class="text-base font-semibold text-highlighted">Acessos rápidos</h2>
          <div class="grid gap-3 lg:grid-cols-3">
            <UButton
              v-for="action in quickActions"
              :key="action.to"
              :to="action.to"
              :color="action.color"
              variant="outline"
              size="xl"
              class="justify-start"
            >
              <template #leading>
                <UIcon :name="action.icon" class="size-5" />
              </template>
              <span class="text-left">
                <span class="block font-medium">{{ action.label }}</span>
                <span class="block text-xs opacity-80">{{ action.description }}</span>
              </span>
            </UButton>
          </div>
        </section>
      </div>
    </template>
  </UDashboardPanel>
</template>
