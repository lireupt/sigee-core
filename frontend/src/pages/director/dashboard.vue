<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import { useDirectorOperationalState } from '../../composables/useDirectorOperationalState'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
  directorDailyLogStatusColor,
  directorDailyLogStatusLabel,
  fetchDirectorAssignmentOverview,
  fetchDirectorDailyLogs,
  fetchDirectorDailyLogSummary,
  fetchOperationsDashboardSummary,
  summarizeSuperDirectorError,
  type DirectorAssignmentOverview,
  type DirectorDailyLogQueueItem,
  type DirectorDailyLogSummary,
  type DirectorOperationsSummary
} from '../../utils/director'
import { formatSuperDirectorDateTime } from '../../utils/superDirector'

const auth = useAuthStore()
const directorState = useDirectorOperationalState()

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const summary = ref<DirectorOperationsSummary | null>(null)
const dailyLogSummary = ref<DirectorDailyLogSummary | null>(null)
const latestDailyLogs = ref<DirectorDailyLogQueueItem[]>([])
const assignmentOverview = ref<DirectorAssignmentOverview | null>(null)

const hasOperationalScope = computed(() => directorState.isOperational.value)
const operationalScopeTitle = computed(() => {
  if (directorState.waitingReason.value === 'no_class_scope') {
    return 'A aguardar estágio de turma'
  }
  if (directorState.waitingReason.value === 'director_inactive') {
    return 'Perfil de Diretor de Curso inativo'
  }
  return 'A aguardar colocação em curso'
})
const operationalScopeMessage = computed(() => {
  if (directorState.waitingMessage.value) return directorState.waitingMessage.value
  return summary.value?.message || 'Ainda não existe um área de responsabilidade atribuído ao seu perfil. Aguarde o estágio pelo Super Diretor.'
})

const assignmentsPendingClosureCount = computed(() => {
  const overview = assignmentOverview.value
  if (!overview) return 0

  const assignmentIds = new Set<string>()
  for (const item of [
    ...overview.ready_to_complete,
    ...overview.missing_documents,
    ...overview.pending_evaluation
  ]) {
    assignmentIds.add(String(item.id))
  }

  return assignmentIds.size
})

const kpiCards = computed(() => [
  {
    title: 'Alunos com sumários em falta',
    value: String(dailyLogSummary.value?.students_with_missing_days_count ?? 0),
    description: 'Estudantes com dias esperados por regularizar',
    icon: 'i-lucide-users',
    to: '/director/daily-logs',
    label: 'Ver acompanhamento'
  },
  {
    title: 'Alunos com 3+ faltas',
    value: String(dailyLogSummary.value?.students_with_3plus_missing_days_count ?? 0),
    description: 'Casos que exigem acompanhamento reforçado',
    icon: 'i-lucide-triangle-alert',
    to: '/director/daily-logs',
    label: 'Ver acompanhamento'
  },
  {
    title: 'Estágios por fechar',
    value: String(assignmentsPendingClosureCount.value),
    description: 'Estágios em curso com fechos pendentes',
    icon: 'i-lucide-clipboard-check',
    to: '/director/assignments?tab=closure',
    label: 'Ver acompanhamento'
  },
  {
    title: 'Registos por validar',
    value: String(dailyLogSummary.value?.submitted_count ?? 0),
    description: `${dailyLogSummary.value?.needs_changes_count ?? 0} com pedido de alterações`,
    icon: 'i-lucide-file-text',
    to: '/director/daily-logs?status=submitted',
    label: 'Ver diário de estágio'
  }
])

const attentionCards = computed(() => [
  {
    title: 'Sumários em falta',
    value: String(summary.value?.attention?.assignments_with_pending_progress_count ?? 0),
    description: 'Estágios em curso com progresso ou sumários em atraso',
    icon: 'i-lucide-triangle-alert',
    to: '/director/assignments?tab=attention',
    label: 'Abrir atenção'
  },
  {
    title: 'Justificações pendentes',
    value: String(assignmentOverview.value?.pending_exceptions?.length ?? 0),
    description: 'Exceções que ainda precisam de decisão',
    icon: 'i-lucide-triangle-alert',
    to: '/director/assignments?tab=closure',
    label: 'Abrir atenção'
  },
  {
    title: 'Documentos obrigatórios',
    value: String(assignmentOverview.value?.missing_documents?.length ?? 0),
    description: 'Estágios em curso com documentação obrigatória em falta',
    icon: 'i-lucide-file-warning',
    to: '/director/assignments?tab=closure',
    label: 'Abrir atenção'
  }
])

const assignmentStatusCards = computed(() => {
  const proposed = summary.value?.assignments?.proposed ?? 0
  const accepted = summary.value?.assignments?.accepted ?? 0
  const completed = summary.value?.assignments?.completed ?? 0
  const inProgress = Math.max(accepted - completed, 0)

  return [
    { label: 'Por aceitar', value: proposed, color: '#93c5fd' },
    { label: 'Aceites', value: accepted, color: '#10b981' },
    { label: 'Em curso', value: inProgress, color: '#fb923c' },
    { label: 'Concluídas', value: completed, color: '#d1d5db' }
  ]
})

const assignmentStatusTotal = computed(() =>
  assignmentStatusCards.value.reduce((total, item) => total + item.value, 0)
)

const assignmentDonutStyle = computed(() => {
  const total = assignmentStatusTotal.value
  if (!total) {
    return { background: 'conic-gradient(#e5e7eb 0deg 360deg)' }
  }

  let start = 0
  const segments = assignmentStatusCards.value.map((item) => {
    const size = (item.value / total) * 360
    const segment = `${item.color} ${start}deg ${start + size}deg`
    start += size
    return segment
  })

  return {
    background: `conic-gradient(${segments.join(', ')})`
  }
})

const latestDailyLogRows = computed(() => latestDailyLogs.value.slice(0, 5))

function dailyLogStudentLabel(item: DirectorDailyLogQueueItem) {
  return item.student?.full_name || 'Aluno'
}

function dailyLogCompanyLabel(item: DirectorDailyLogQueueItem) {
  return item.assignment?.company_name || 'Empresa'
}

function dailyLogDateLabel(item: DirectorDailyLogQueueItem) {
  return formatSuperDirectorDateTime(item.updated_at || item.entry_date)
}

async function loadDashboard() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const actingContext = auth.state.selectedContext || 'director'
    const context = await fetchPlatformContext(auth.state.accessToken)
    const resolvedYear = context.active_school_year?.code || ''
    const payload = await fetchOperationsDashboardSummary(auth.state.accessToken, {
      school_year: resolvedYear || undefined
    })
    activeYearCode.value = resolvedYear || payload.scope?.school_year || ''
    summary.value = payload

    if (payload.scope?.has_operational_scope === false) {
      dailyLogSummary.value = null
      latestDailyLogs.value = []
      assignmentOverview.value = null
      return
    }

    const [dailyLogs, recentLogs, assignmentQueues] = await Promise.all([
      fetchDirectorDailyLogSummary(auth.state.accessToken, {}, { actingContext }),
      fetchDirectorDailyLogs(auth.state.accessToken, {
        school_year: resolvedYear || undefined,
        page_size: 5
      }, { actingContext }),
      fetchDirectorAssignmentOverview(auth.state.accessToken)
    ])

    dailyLogSummary.value = dailyLogs
    latestDailyLogs.value = recentLogs.items
    assignmentOverview.value = assignmentQueues
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o painel do diretor.')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadDashboard()
})
</script>

<template>
  <UDashboardPanel id="director-dashboard">
    <template #header>
      <UDashboardNavbar title="Direção de curso">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-5">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="space-y-1">
            <h1 class="text-2xl font-semibold text-highlighted">Resumo</h1>
            <p class="text-sm text-toned">
              Indicadores prioritários do acompanhamento diário na área atual.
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
          v-else-if="activeYearCode && hasOperationalScope"
          color="info"
          variant="soft"
          icon="i-lucide-calendar-check-2"
          :title="`Ano letivo em contexto: ${activeYearCode}`"
          description="Os indicadores abaixo contam apenas dados do ano letivo ativo no contexto atual."
        />

        <section
          v-if="!hasOperationalScope"
          class="rounded-xl border border-default bg-white p-8 shadow-sm dark:bg-gray-950"
        >
          <div class="mx-auto flex max-w-2xl flex-col items-center gap-4 text-center">
            <div class="flex size-12 items-center justify-center rounded-full bg-primary/10">
              <UIcon name="i-lucide-hourglass" class="size-6 text-primary" />
            </div>
            <div class="space-y-2">
              <h2 class="text-xl font-semibold text-highlighted">{{ operationalScopeTitle }}</h2>
              <p class="text-sm text-toned">
                {{ operationalScopeMessage }}
              </p>
            </div>
            <UAlert
              color="info"
              variant="soft"
              icon="i-lucide-lock"
              title="Sem permissões atribuídas"
              description="Quando for associado a um curso, o menu e o painel passam a mostrar as opções de gestão correspondentes."
            />
          </div>
        </section>

        <template v-else>
          <section class="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <div
            v-for="item in kpiCards"
            :key="item.title"
            class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950"
          >
            <div class="space-y-4">
              <UIcon :name="item.icon" class="size-6 text-primary" />
              <div class="space-y-2">
                <h2 class="text-sm font-medium text-highlighted">{{ item.title }}</h2>
                <p class="text-3xl font-semibold text-highlighted">{{ loading ? '—' : item.value }}</p>
              </div>
              <UButton :to="item.to" color="neutral" variant="outline" :label="item.label" size="sm" />
            </div>
          </div>
          </section>

          <section class="space-y-3">
            <h2 class="text-base font-semibold text-highlighted">Atenção</h2>

          <div class="grid gap-3 md:grid-cols-3">
            <div
              v-for="item in attentionCards"
              :key="item.title"
              class="rounded-xl border border-default bg-white p-4 shadow-sm dark:bg-gray-950"
            >
              <div class="space-y-3">
                <div class="flex items-center gap-3">
                  <UIcon :name="item.icon" class="size-5 text-warning" />
                  <h3 class="text-sm font-medium text-highlighted">{{ item.title }}</h3>
                </div>
                <p class="text-2xl font-semibold text-highlighted">{{ loading ? '—' : item.value }}</p>
                <p class="min-h-10 text-xs text-toned">{{ item.description }}</p>
                <UButton :to="item.to" color="neutral" :label="item.label" size="sm" />
              </div>
            </div>
          </div>
          </section>

          <section class="grid gap-4 xl:grid-cols-2">
          <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <h2 class="text-base font-semibold text-highlighted">Estágios por estado</h2>

            <div class="mt-6 flex flex-col gap-6 sm:flex-row sm:items-center">
              <div class="relative size-40 shrink-0 rounded-full" :style="assignmentDonutStyle">
                <div class="absolute inset-8 flex items-center justify-center rounded-full bg-white dark:bg-gray-950">
                  <span class="text-3xl font-semibold text-highlighted">{{ assignmentStatusTotal }}</span>
                </div>
              </div>

              <div class="grid flex-1 gap-3">
                <div
                  v-for="item in assignmentStatusCards"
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

            <UButton
              to="/director/assignments"
              label="Ver todos os estágios"
              trailing-icon="i-lucide-arrow-right"
              color="primary"
              variant="link"
              class="mt-5 px-0"
            />
          </div>

          <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <h2 class="text-base font-semibold text-highlighted">Últimos diário de estágio</h2>

            <div v-if="latestDailyLogRows.length" class="mt-5 w-full overflow-x-auto">
              <table class="w-full min-w-[520px] table-fixed text-sm">
                <tbody class="divide-y divide-default">
                  <tr v-for="item in latestDailyLogRows" :key="item.id">
                    <td class="w-[30%] py-3 pr-4 font-medium text-highlighted">
                      <TableText :value="dailyLogStudentLabel(item)" />
                    </td>
                    <td class="w-[30%] py-3 pr-4 text-toned">
                      <TableText :value="dailyLogCompanyLabel(item)" />
                    </td>
                    <td class="py-3 pr-4 text-toned">{{ dailyLogDateLabel(item) }}</td>
                    <td class="py-3 text-right">
                      <UBadge
                        :label="directorDailyLogStatusLabel(item.status)"
                        :color="directorDailyLogStatusColor(item.status)"
                        variant="soft"
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div v-else class="mt-5 rounded-lg border border-dashed border-default px-4 py-8 text-center text-sm text-toned">
              Ainda não existem registos recentes.
            </div>

            <UButton
              to="/director/daily-logs"
              label="Ver todos os registos"
              trailing-icon="i-lucide-arrow-right"
              color="primary"
              variant="link"
              class="mt-5 px-0"
            />
          </div>
          </section>
        </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
