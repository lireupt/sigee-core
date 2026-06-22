<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import {
  fetchTutorAssignmentDetail,
  fetchTutorAssignments,
  fetchTutorPendingDailyLogs,
  fetchTutorPendingExceptions,
  type TutorAssignmentDetail,
  type TutorAssignmentListItem
} from '../../utils/tutorArea'

const auth = useAuthStore()
const router = useRouter()

type QuickAction = {
  label: string
  icon: string
  to?: string
  action?: 'create-proposal'
  color: 'primary' | 'neutral'
  variant: 'solid' | 'outline'
}

const loading = ref(true)
const error = ref('')
const assignments = ref<TutorAssignmentListItem[]>([])
const assignmentDetails = ref<TutorAssignmentDetail[]>([])
const pendingReviewsCount = ref(0)
const pendingExceptionsCount = ref(0)
const reviewsError = ref('')
const exceptionsError = ref('')
const proposalModalOpen = ref(false)

const activeInternships = computed(() =>
  assignments.value.filter(item => String(item.status || '').trim().toLowerCase() === 'accepted')
)

const proposedInternships = computed(() =>
  assignments.value.filter(item => String(item.status || '').trim().toLowerCase() === 'proposed')
)

const activeSchoolYearCode = computed(() => {
  const codes = assignments.value
    .map(item => item.school_year)
    .filter((code): code is string => Boolean(code))
  return codes.length ? codes[0] : ''
})

const completedInternships = computed(() =>
  assignments.value.filter(item => ['completed', 'closed_early'].includes(String(item.status || '').trim().toLowerCase()))
)

const assignmentStatusCards = computed(() => {
  const proposed = proposedInternships.value.length
  const accepted = activeInternships.value.length
  const completed = completedInternships.value.length
  const other = Math.max(assignments.value.length - proposed - accepted - completed, 0)

  return [
    { label: 'Por aceitar', value: proposed, color: '#93c5fd' },
    { label: 'Em curso', value: accepted, color: '#10b981' },
    { label: 'Concluídos', value: completed, color: '#d1d5db' },
    { label: 'Outros', value: other, color: '#a78bfa' }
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

const pendingSummaryValidationCount = computed(() =>
  assignmentDetails.value.reduce((total, item) => {
    const summary = item.daily_log_summary
    if (!summary) return total
    const submitted = Number(summary.submitted_expected_days_count || 0)
    const approved = Number(summary.approved_expected_days_count || 0)
    return total + Math.max(submitted - approved, 0)
  }, 0)
)

const pendingFinalEvaluationsCount = computed(() =>
  assignmentDetails.value.filter(item => {
    const status = String(item.assignment_status || '').trim().toLowerCase()
    if (!['completed', 'closed_early'].includes(status)) return false
    const evaluationStatus = String(item.final_evaluation_summary?.status || '').trim().toLowerCase()
    return !['submitted_by_company', 'reviewed_by_director', 'finalized'].includes(evaluationStatus)
  }).length
)

const kpiCards = computed(() => [
  {
    title: 'Estágios ativos',
    value: String(activeInternships.value.length),
    description: activeSchoolYearCode.value ? `Ano letivo ${activeSchoolYearCode.value}` : 'Ano letivo ativo',
    icon: 'i-lucide-briefcase-business'
  },
  {
    title: 'Propostas pendentes',
    value: String(proposedInternships.value.length),
    description: proposedInternships.value.length ? 'Aguardam resposta do aluno' : 'Sem propostas em aberto',
    icon: 'i-lucide-mail-question'
  },
  {
    title: 'Revisões pendentes',
    value: String(pendingReviewsCount.value),
    description: pendingReviewsCount.value ? 'Sumários submetidos por validar' : 'Sem revisões pendentes',
    icon: 'i-lucide-clipboard-check'
  },
  {
    title: 'Avaliações pendentes',
    value: String(pendingFinalEvaluationsCount.value),
    description: pendingFinalEvaluationsCount.value ? 'Estágios concluídos por avaliar' : 'Sem avaliações pendentes',
    icon: 'i-lucide-graduation-cap'
  }
])

const attentionCards = computed(() => [
  {
    title: 'Sumários pendentes de validação',
    value: pendingSummaryValidationCount.value,
    description: 'Registos submetidos ainda por fechar.',
    icon: 'i-lucide-file-text',
    to: '/tutor/review',
    label: 'Validar sumários'
  },
  {
    title: 'Exceções pendentes',
    value: pendingExceptionsCount.value,
    description: 'Justificações por analisar.',
    icon: 'i-lucide-triangle-alert',
    to: '/tutor/review',
    label: 'Analisar exceções'
  },
  {
    title: 'Avaliações finais pendentes',
    value: pendingFinalEvaluationsCount.value,
    description: 'Estágios concluídos sem avaliação submetida.',
    icon: 'i-lucide-clipboard-check',
    to: '/tutor/assignments',
    label: 'Concluir avaliação'
  }
])

const quickActions = computed<QuickAction[]>(() => [
  {
    label: 'Ver estágios',
    icon: 'i-lucide-book-user',
    to: '/tutor/assignments',
    color: 'primary',
    variant: 'solid'
  },
  {
    label: 'Revisões pendentes',
    icon: 'i-lucide-clipboard-check',
    to: '/tutor/review',
    color: 'neutral',
    variant: 'outline'
  },
  {
    label: 'Propostas de estágio',
    icon: 'i-lucide-briefcase-business',
    action: 'create-proposal',
    color: 'neutral',
    variant: 'outline'
  }
])

async function loadAssignmentDetails() {
  if (!auth.state.accessToken) return
  const detailTargets = assignments.value.filter(item =>
    ['accepted', 'completed', 'closed_early'].includes(String(item.status || '').trim().toLowerCase())
  )
  const detailResults = await Promise.allSettled(
    detailTargets.map(item => fetchTutorAssignmentDetail(auth.state.accessToken as string, item.id))
  )
  assignmentDetails.value = detailResults
    .filter((result): result is PromiseFulfilledResult<TutorAssignmentDetail> => result.status === 'fulfilled')
    .map(result => result.value)
}

async function loadPendingReviews() {
  if (!auth.state.accessToken) return
  reviewsError.value = ''
  try {
    const entries = await fetchTutorPendingDailyLogs(auth.state.accessToken)
    pendingReviewsCount.value = entries.length
  } catch (caught) {
    pendingReviewsCount.value = 0
    reviewsError.value = extractApiErrorMessage(caught, 'Não foi possível carregar revisões pendentes.')
  }
}

async function loadPendingExceptions() {
  if (!auth.state.accessToken) return
  exceptionsError.value = ''
  try {
    const items = await fetchTutorPendingExceptions(auth.state.accessToken)
    pendingExceptionsCount.value = items.length
  } catch (caught) {
    pendingExceptionsCount.value = 0
    exceptionsError.value = extractApiErrorMessage(caught, 'Não foi possível carregar exceções pendentes.')
  }
}

async function loadDashboard() {
  loading.value = true
  error.value = ''

  try {
    if (!auth.state.accessToken) {
      error.value = 'Sessão inválida.'
      return
    }

    assignments.value = await fetchTutorAssignments(auth.state.accessToken)
    await Promise.all([
      loadAssignmentDetails(),
      loadPendingReviews(),
      loadPendingExceptions()
    ])
  } catch (caught) {
    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar o painel do tutor.')
  } finally {
    loading.value = false
  }
}

function handleQuickAction(action: QuickAction) {
  if (action.action === 'create-proposal') {
    proposalModalOpen.value = true
  }
}

function handleProposalCreated(id: string | number) {
  proposalModalOpen.value = false
  void router.push(`/tutor/internships/${id}`)
}

onMounted(loadDashboard)
</script>

<template>
  <UDashboardPanel id="tutor-dashboard">
    <template #header>
      <UDashboardNavbar title="Área do tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-4">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="space-y-1">
            <h1 class="text-2xl font-semibold text-highlighted">Área do tutor</h1>
            <p class="text-sm text-toned">
              Acompanhe os estágios delegados, revisões e avaliações no ano letivo ativo.
            </p>
          </div>
          <UButton
            label="Atualizar"
            color="neutral"
            variant="outline"
            icon="i-lucide-rotate-ccw"
            :loading="loading"
            class="w-fit"
            @click="loadDashboard"
          />
        </div>

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-sm text-toned">
          A carregar painel...
        </div>

        <template v-else>
          <UAlert
            v-if="error"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="error"
          />

          <UAlert
            v-else
            color="info"
            variant="soft"
            icon="i-lucide-calendar-check-2"
            title="Tutor."
            :description="activeSchoolYearCode ? `Ano letivo em contexto: ${activeSchoolYearCode}` : 'Sem ano letivo ativo em contexto.'"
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
                  <p class="text-3xl font-semibold text-highlighted">{{ item.value }}</p>
                  <p class="text-xs text-toned">{{ item.description }}</p>
                </div>
              </div>
            </div>
          </section>

          <section class="space-y-3">
            <h2 class="text-base font-semibold text-highlighted">Atenção</h2>
            <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              <div
                v-for="item in attentionCards"
                :key="item.title"
                class="rounded-xl border border-default bg-white p-4 shadow-sm dark:bg-gray-950"
                :class="item.value > 0 ? 'border-warning/35 bg-warning/5 dark:bg-warning/5' : ''"
              >
                <div class="flex h-full flex-col gap-3">
                  <div class="flex items-start gap-3">
                    <UIcon :name="item.icon" class="mt-0.5 size-5" :class="item.value > 0 ? 'text-warning' : 'text-muted'" />
                    <h3 class="min-w-0 flex-1 text-sm font-medium text-highlighted">{{ item.title }}</h3>
                  </div>
                  <p class="text-2xl font-semibold text-highlighted">{{ item.value }}</p>
                  <p class="min-h-8 text-xs text-toned">{{ item.value > 0 ? item.description : 'Sem pendências' }}</p>
                  <UButton
                    v-if="item.value > 0"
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
              <h2 class="text-base font-semibold text-highlighted">Estágios em acompanhamento</h2>

              <UAlert
                v-if="reviewsError"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="reviewsError"
                class="mt-4"
              />
              <UAlert
                v-if="exceptionsError"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="exceptionsError"
                class="mt-4"
              />

              <div v-if="activeInternships.length" class="mt-5 w-full overflow-x-auto">
                <table class="w-full min-w-[520px] table-fixed text-sm">
                  <tbody class="divide-y divide-default">
                    <tr v-for="item in activeInternships.slice(0, 5)" :key="item.id">
                      <td class="w-[32%] py-3 pr-4 font-medium text-highlighted">
                        <TableText :value="item.student_name" fallback="Aluno" />
                      </td>
                      <td class="w-[36%] py-3 pr-4 text-toned">
                        <TableText :value="item.internship_title" fallback="Estágio" />
                      </td>
                      <td class="py-3 pr-4 text-toned">
                        <TableText :value="item.company_location_name || 'Sem unidade'" />
                      </td>
                      <td class="py-3 text-right">
                        <TableActionButton
                          :to="`/tutor/assignments/${item.id}`"
                          label="Abrir"
                          icon="i-lucide-arrow-up-right"
                          color="neutral"
                          variant="outline"
                        />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div v-else class="mt-5 rounded-lg border border-dashed border-default px-4 py-8 text-center text-sm text-toned">
                Sem estágios ativos neste momento.
              </div>

              <UButton
                to="/tutor/assignments"
                label="Ver todos os estágios"
                trailing-icon="i-lucide-arrow-right"
                color="primary"
                variant="link"
                class="mt-5 px-0"
              />
            </div>

            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <h2 class="text-base font-semibold text-highlighted">Estado dos estágios</h2>
              <div class="mt-5 flex flex-col items-center gap-5">
                <div class="relative size-36 shrink-0 rounded-full" :style="assignmentDonutStyle">
                  <div class="absolute inset-7 flex items-center justify-center rounded-full bg-white dark:bg-gray-950">
                    <span class="text-2xl font-semibold text-highlighted">{{ assignmentStatusTotal }}</span>
                  </div>
                </div>

                <div class="grid w-full gap-3">
                  <div
                    v-for="item in assignmentStatusCards"
                    :key="item.label"
                    class="flex items-center justify-between gap-4 text-sm"
                  >
                    <div class="flex min-w-0 items-center gap-3">
                      <span class="size-3 shrink-0 rounded-sm" :style="{ backgroundColor: item.color }" />
                      <span class="truncate text-toned">{{ item.label }}</span>
                    </div>
                    <span class="font-semibold text-highlighted">{{ item.value }}</span>
                  </div>
                </div>
              </div>

              <h2 class="mt-7 text-base font-semibold text-highlighted">Ações rápidas</h2>
              <div class="mt-5 grid gap-2">
                <UButton
                  v-for="action in quickActions"
                  :key="action.label"
                  :to="action.to"
                  :label="action.label"
                  :icon="action.icon"
                  :color="action.color"
                  :variant="action.variant"
                  block
                  @click="handleQuickAction(action)"
                />
              </div>
            </div>
          </section>

          <section class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <h2 class="text-base font-semibold text-highlighted">Contexto</h2>
            <div class="mt-5 grid gap-4 text-sm md:grid-cols-2 xl:grid-cols-4">
              <div class="flex items-center justify-between gap-4">
                <span class="text-toned">Empresa</span>
                <span class="font-medium text-highlighted">{{ auth.state.companyName || '—' }}</span>
              </div>
              <div class="flex items-center justify-between gap-4">
                <span class="text-toned">Ano letivo</span>
                <span class="font-medium text-highlighted">{{ activeSchoolYearCode || 'Sem ano ativo' }}</span>
              </div>
              <div class="flex items-center justify-between gap-4">
                <span class="text-toned">Estágios totais</span>
                <span class="font-medium text-highlighted">{{ assignments.length }}</span>
              </div>
              <div class="flex items-center justify-between gap-4">
                <span class="text-toned">Papel</span>
                <UBadge label="Tutor da Empresa" color="neutral" variant="subtle" />
              </div>
            </div>
          </section>
        </template>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="proposalModalOpen"
    title="Nova proposta de estágio"
    description="Defina o planeamento proposto. A empresa mantém a responsabilidade institucional."
    :ui="{ content: 'sm:max-w-4xl' }"
  >
    <template #body>
      <CompanyProposalModalForm
        v-if="proposalModalOpen"
        owner="tutor"
        @cancel="proposalModalOpen = false"
        @saved="handleProposalCreated"
      />
    </template>
  </UModal>
</template>
