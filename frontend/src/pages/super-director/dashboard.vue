<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import { useNotificationsStore } from '../../stores/notifications'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
  fetchSuperDirectorCompanies,
  fetchSuperDirectorCourses,
  fetchSuperDirectorDirectors,
  fetchOperationsDashboardSummary,
  summarizeSuperDirectorError,
  type OperationsSummary,
  type SuperDirectorDirector
} from '../../utils/superDirector'

const auth = useAuthStore()
const notificationsStore = useNotificationsStore()

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const summary = ref<OperationsSummary | null>(null)
const governance = ref({
  activeCourses: 0,
  activeCompanies: 0,
  assignedDirectors: 0,
  directorsWithoutCourse: 0
})

const kpiCards = computed(() => [
  {
    title: 'Cursos ativos',
    value: String(governance.value.activeCourses),
    description: 'No ano letivo atual',
    icon: 'i-lucide-book-open-text'
  },
  {
    title: 'Empresas ativas',
    value: String(governance.value.activeCompanies),
    description: 'Com atividade anual',
    icon: 'i-lucide-building-2'
  },
  {
    title: 'Diretores atribuídos',
    value: String(governance.value.assignedDirectors),
    description: 'Com pelo menos um curso',
    icon: 'i-lucide-users'
  },
  {
    title: 'Professores sem curso',
    value: String(governance.value.directorsWithoutCourse),
    description: 'A requerer estágio',
    icon: 'i-lucide-user-round'
  }
])

const attentionCards = computed(() => {
  const cards = []

  if (governance.value.directorsWithoutCourse > 0) {
    cards.push({
      title: 'Professores sem curso',
      value: String(governance.value.directorsWithoutCourse),
      description: 'Falta atribuir cursos',
      icon: 'i-lucide-user-round',
      to: '/super-director/director-assignments',
      label: 'Gerir diretores'
    })
  }

  cards.push({
    title: 'Propostas por resolver',
    value: String(summary.value?.applications?.applied ?? 0),
    description: 'Aguardam decisão',
    icon: 'i-lucide-send'
  })

  cards.push({
    title: 'Propostas de estágio',
    value: String(summary.value?.assignments?.proposed ?? 0),
    description: 'Aguardam resposta',
    icon: 'i-lucide-briefcase-business'
  })

  return cards
})

const governanceCoverageCards = computed(() => {
  return [
    { label: 'Diretores atribuídos', value: governance.value.assignedDirectors, color: '#10b981' },
    { label: 'Professores sem curso', value: governance.value.directorsWithoutCourse, color: '#f59e0b' },
    { label: 'Empresas ativas', value: governance.value.activeCompanies, color: '#38bdf8' },
    { label: 'Cursos ativos', value: governance.value.activeCourses, color: '#a78bfa' }
  ]
})

const governanceCoverageTotal = computed(() =>
  governanceCoverageCards.value.reduce((total, item) => total + item.value, 0)
)

const governanceCoverageDonutStyle = computed(() => {
  const total = governanceCoverageTotal.value
  if (!total) {
    return { background: 'conic-gradient(#e5e7eb 0deg 360deg)' }
  }

  let start = 0
  const segments = governanceCoverageCards.value.map((item) => {
    const size = (item.value / total) * 360
    const segment = `${item.color} ${start}deg ${start + size}deg`
    start += size
    return segment
  })

  return {
    background: `conic-gradient(${segments.join(', ')})`
  }
})

const latestNotifications = computed(() => notificationsStore.latestNotifications.value.slice(0, 3))

async function fetchAllDirectors(token: string, schoolYear: string) {
  const items: SuperDirectorDirector[] = []
  let page = 1
  let count = 0

  do {
    const response = await fetchSuperDirectorDirectors(token, {
      page,
      page_size: 200,
      school_year: schoolYear || undefined
    })

    count = response.count
    items.push(...response.items)
    page += 1
  } while (items.length < count)

  return items
}

async function loadGovernanceMetrics(token: string, schoolYear: string) {
  const [coursesResponse, companiesResponse, directors] = await Promise.all([
    fetchSuperDirectorCourses(token, {
      active: '1',
      page_size: 1,
      school_year: schoolYear || undefined
    }),
    fetchSuperDirectorCompanies(token, {
      active_in_active_school_year: 'true',
      page_size: 1
    }),
    fetchAllDirectors(token, schoolYear)
  ])

  const assignedDirectors = directors.filter(director =>
    (director.courses || []).some(course => course.is_active !== false)
  ).length

  governance.value = {
    activeCourses: coursesResponse.count,
    activeCompanies: companiesResponse.count,
    assignedDirectors,
    directorsWithoutCourse: Math.max(directors.length - assignedDirectors, 0)
  }
}

async function loadDashboard() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const context = await fetchPlatformContext(auth.state.accessToken)
    const resolvedYear = context.active_school_year?.code || ''
    const payload = await fetchOperationsDashboardSummary(auth.state.accessToken, {
      school_year: resolvedYear || undefined
    })
    const effectiveYear = resolvedYear || payload.scope?.school_year || ''

    await Promise.allSettled([
      loadGovernanceMetrics(auth.state.accessToken, effectiveYear),
      notificationsStore.fetchUnreadCount(),
      notificationsStore.fetchLatestNotifications({ page_size: 3 })
    ])

    activeYearCode.value = effectiveYear
    summary.value = payload
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o painel.')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadDashboard()
})
</script>

<template>
  <UDashboardPanel id="super-director-dashboard">
    <template #header>
      <UDashboardNavbar title="Supervisão transversal">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-4">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="space-y-1">
            <h1 class="text-2xl font-semibold text-highlighted">Resumo transversal</h1>
            <p class="text-sm text-toned">
              Indicadores prioritários de supervisão global na área atual.
            </p>
          </div>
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

        <UAlert
          v-else-if="activeYearCode"
          color="info"
          variant="soft"
          icon="i-lucide-calendar-check-2"
          :title="`Ano letivo em contexto: ${activeYearCode}`"
          description="Os indicadores abaixo contam apenas dados do ano letivo ativo no contexto atual."
        />

        <section class="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <div
            v-for="item in kpiCards"
            :key="item.title"
            class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950"
          >
            <div class="flex h-full flex-col gap-4">
              <UIcon :name="item.icon" class="size-6 text-primary" />
              <div class="space-y-2">
                <h2 class="text-sm font-medium text-highlighted">{{ item.title }}</h2>
                <p class="text-3xl font-semibold text-highlighted">{{ loading ? '—' : item.value }}</p>
                <p class="text-xs text-toned">{{ item.description }}</p>
              </div>
            </div>
          </div>
        </section>

        <section class="space-y-3">
          <h2 class="text-base font-semibold text-highlighted">Atenção transversal</h2>

          <div class="grid gap-3 md:grid-cols-3">
            <div
              v-for="item in attentionCards"
              :key="item.title"
              class="rounded-xl border border-warning/35 bg-warning/5 p-4 shadow-sm"
            >
              <div class="flex h-full flex-col gap-3">
                <div class="flex items-center gap-3">
                  <UIcon :name="item.icon" class="size-5 text-warning" />
                  <h3 class="text-sm font-medium text-highlighted">{{ item.title }}</h3>
                  <UBadge
                    :label="Number(item.value) > 0 ? 'Requer análise' : 'Sem pendentes'"
                    :color="Number(item.value) > 0 ? 'warning' : 'neutral'"
                    variant="subtle"
                    size="sm"
                    class="ml-auto"
                  />
                </div>
                <p class="text-2xl font-semibold text-highlighted">{{ loading ? '—' : item.value }}</p>
                <p class="text-xs text-toned">{{ item.description }}</p>
                <UButton
                  v-if="item.to"
                  :to="item.to"
                  :label="item.label"
                  color="warning"
                  variant="soft"
                  size="sm"
                  class="mt-auto w-fit"
                />
              </div>
            </div>
          </div>
        </section>

        <section class="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
          <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <h2 class="text-base font-semibold text-highlighted">Cobertura de governação</h2>

            <div class="mt-6 flex max-w-2xl flex-col gap-6 sm:flex-row sm:items-center">
              <div class="relative size-40 shrink-0 rounded-full" :style="governanceCoverageDonutStyle">
                <div class="absolute inset-8 flex items-center justify-center rounded-full bg-white dark:bg-gray-950">
                  <span class="text-3xl font-semibold text-highlighted">{{ governanceCoverageTotal }}</span>
                </div>
              </div>

              <div class="grid w-full max-w-xs gap-3 sm:w-72">
                <div
                  v-for="item in governanceCoverageCards"
                  :key="item.label"
                  class="flex items-center justify-between gap-4 text-sm"
                >
                  <div class="flex min-w-0 items-center gap-3">
                    <span class="size-3 shrink-0 rounded-sm" :style="{ backgroundColor: item.color }" />
                    <span class="text-toned">{{ item.label }}</span>
                  </div>
                  <span class="font-semibold text-highlighted">{{ item.value }}</span>
                </div>
              </div>
            </div>
          </div>

          <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <div class="flex items-start justify-between gap-4">
              <div>
                <h2 class="text-base font-semibold text-highlighted">Notificações</h2>
                <p class="mt-1 text-xs text-toned">Pendentes no contexto atual</p>
              </div>
              <div class="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <UIcon name="i-lucide-bell" class="size-5" />
              </div>
            </div>

            <div class="mt-5">
              <p class="text-3xl font-semibold text-highlighted">{{ notificationsStore.unreadCount }}</p>
              <p class="mt-1 text-xs text-toned">por ler</p>
            </div>

            <div class="mt-5 space-y-3">
              <div v-if="notificationsStore.latestLoading" class="text-sm text-toned">
                A carregar notificações...
              </div>
              <div v-else-if="!latestNotifications.length" class="text-sm text-toned">
                Sem notificações recentes.
              </div>
              <div
                v-for="notification in latestNotifications"
                v-else
                :key="notification.id"
                class="rounded-lg border border-default px-3 py-2"
              >
                <p class="line-clamp-2 text-sm font-medium text-highlighted" :title="notification.title">
                  {{ notification.title }}
                </p>
                <p class="mt-1 line-clamp-3 text-xs text-toned">
                  {{ notification.message }}
                </p>
              </div>
            </div>
          </div>
        </section>
      </div>
    </template>
  </UDashboardPanel>
</template>
