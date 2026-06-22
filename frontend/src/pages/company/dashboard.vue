<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import {
  companyStatusLabel,
  fetchCompanyInternshipDetail,
  fetchCompanyInternships,
  fetchCompanyLocationsList,
  fetchCompanySettings,
  fetchCompanyStatus,
  fetchCompanyTutorInvites,
  fetchCompanyTutorsList,
  type CompanyInternshipDetail,
  type CompanyInternshipListItem,
  type CompanyLocationSummary,
  type CompanyTutorInvite,
  type CompanyTutorSummary
} from '../../utils/companyArea'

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
const status = ref<string | null>(null)
const activeInActiveSchoolYear = ref(false)
const activeSchoolYearCode = ref('')
const profileCompleted = ref(false)
const canSubmitOffers = ref(false)
const authorizedCourseCount = ref(0)
const internshipsError = ref('')
const companyInternships = ref<CompanyInternshipListItem[]>([])
const companyInternshipDetails = ref<CompanyInternshipDetail[]>([])
const usesTutors = ref(false)
const tutorsCount = ref(0)
const activeTutorsCount = ref(0)
const locationsCount = ref(0)
const activeLocationsCount = ref(0)
const pendingInvitesCount = ref(0)
const tutorProgramError = ref('')
const proposalModalOpen = ref(false)
const activeInternships = computed(() =>
  companyInternships.value.filter(item => {
    return String(item.status || '').trim().toLowerCase() === 'accepted'
  })
)

const delegatedInternshipsCount = computed(() =>
  companyInternships.value.filter(item => Boolean(item.company_tutor_id)).length
)

const activeAssignmentsWithoutTutorCount = computed(() =>
  activeInternships.value.filter(item => {
    const status = String(item.status || '').trim().toLowerCase()
    if (status !== 'accepted') return false
    return !item.company_tutor_id
  }).length
)

const assignmentStatusCards = computed(() => {
  const proposed = companyInternships.value.filter(item => String(item.status || '').trim().toLowerCase() === 'proposed').length
  const accepted = activeInternships.value.length
  const completed = companyInternships.value.filter(item => ['completed', 'closed_early'].includes(String(item.status || '').trim().toLowerCase())).length
  const other = Math.max(companyInternships.value.length - proposed - accepted - completed, 0)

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

const submittedDailyLogEntriesForTrackingCount = computed(() =>
  companyInternshipDetails.value.reduce((total, item) => {
    const summary = item.daily_log_summary
    if (!summary) return total
    const submitted = Number(summary.submitted_expected_days_count || 0)
    const approved = Number(summary.approved_expected_days_count || 0)
    return total + Math.max(submitted - approved, 0)
  }, 0)
)

function hasOperationalTutor(item: CompanyInternshipDetail) {
  return item.company_uses_tutors === true && Boolean(item.company_tutor_id)
}

const pendingFinalEvaluationsCount = computed(() =>
  companyInternshipDetails.value.filter(item => {
    if (hasOperationalTutor(item)) return false
    const status = String(item.assignment_status || '').trim().toLowerCase()
    if (!['completed', 'closed_early'].includes(status)) return false
    const evaluationStatus = String(item.final_evaluation_summary?.status || '').trim().toLowerCase()
    return !['submitted_by_company', 'reviewed_by_director', 'finalized'].includes(evaluationStatus)
  }).length
)

const pendingExceptionsCount = computed(() => 0)

const showOnboardingAction = computed(() => !profileCompleted.value)

const readinessMessage = computed(() => {
  const normalizedStatus = String(status.value || '').trim().toLowerCase()

  if (!profileCompleted.value) {
    return 'Complete o registo para avançar para validação.'
  }

  if (normalizedStatus !== 'approved') {
    return 'Registo submetido. Aguarde validação e ativação pela escola.'
  }

  if (!activeInActiveSchoolYear.value) {
    return 'Conta aprovada. Falta ativação no ano letivo ativo.'
  }

  if (authorizedCourseCount.value <= 0) {
    return 'Conta ativa. Falta autorização em pelo menos um curso para operar.'
  }

  return 'Empresa.'
})

const kpiCards = computed(() => [
  {
    title: 'Estágios ativos',
    value: String(activeInternships.value.length),
    description: activeSchoolYearCode.value ? `Ano letivo ${activeSchoolYearCode.value}` : 'Ano letivo ativo',
    icon: 'i-lucide-briefcase-business'
  },
  {
    title: 'Tutores ativos',
    value: usesTutors.value ? String(activeTutorsCount.value) : '0',
    description: usesTutors.value ? `de ${tutorsCount.value} tutores` : 'Tutoria inativa',
    icon: 'i-lucide-user-round-cog'
  },
  {
    title: 'Unidades ativas',
    value: usesTutors.value ? String(activeLocationsCount.value) : '0',
    description: usesTutors.value ? `de ${locationsCount.value} unidades` : 'Tutoria inativa',
    icon: 'i-lucide-building-2'
  },
  {
    title: 'Convites pendentes',
    value: usesTutors.value ? String(pendingInvitesCount.value) : '0',
    description: usesTutors.value ? 'Aguardam aceitação' : 'Sem convites ativos',
    icon: 'i-lucide-mail-plus'
  }
])

const attentionCards = computed(() => [
  {
    title: 'Estágios sem tutor',
    value: activeAssignmentsWithoutTutorCount.value,
    description: 'Estágios ativos sem acompanhamento delegado.',
    icon: 'i-lucide-user-round-cog',
    to: '/company/assignments',
    label: 'Atribuir tutor'
  },
  {
    title: 'Convites pendentes',
    value: pendingInvitesCount.value,
    description: 'Convites de tutoria ainda por aceitar.',
    icon: 'i-lucide-mail-plus',
    to: '/company/tutor-invites',
    label: 'Ver convites'
  },
  {
    title: 'Avaliações finais pendentes',
    value: pendingFinalEvaluationsCount.value,
    description: 'Estágios concluídos sem avaliação submetida.',
    icon: 'i-lucide-clipboard-check',
    to: '/company/assignments',
    label: 'Concluir avaliação'
  }
])

const trackingCards = computed(() => [
  {
    title: 'Sumários em acompanhamento',
    value: submittedDailyLogEntriesForTrackingCount.value,
    description: 'Registos submetidos para acompanhamento operacional.',
    icon: 'i-lucide-file-text',
    to: '/company/assignments',
    label: 'Consultar'
  },
  {
    title: 'Exceções em acompanhamento',
    value: pendingExceptionsCount.value,
    description: 'Justificações comunicadas para acompanhamento.',
    icon: 'i-lucide-triangle-alert',
    to: '/company/assignments',
    label: 'Consultar'
  }
])

const tutorWarnings = computed(() => {
  if (!usesTutors.value) return []

  const warnings = []
  if (activeTutorsCount.value === 0) {
    warnings.push({
      title: 'Ainda não existem tutores ativos.',
      description: 'Convide tutores para delegar o acompanhamento diário.',
      icon: 'i-lucide-triangle-alert'
    })
  }
  if (activeLocationsCount.value === 0) {
    warnings.push({
      title: 'Ainda não existem unidades ativas.',
      description: 'Crie unidades para organizar estágios por local.',
      icon: 'i-lucide-building-2'
    })
  }
  if (activeAssignmentsWithoutTutorCount.value > 0) {
    warnings.push({
      title: 'Existem estágios ativos sem tutor.',
      description: 'Abra os estágios em curso para atribuir acompanhamento.',
      icon: 'i-lucide-user-round-cog'
    })
  }
  return warnings
})

const quickActions = computed<QuickAction[]>(() => {
  const actions: QuickAction[] = []
  if (canSubmitOffers.value) {
    actions.push({
      label: 'Nova proposta de estágio',
      icon: 'i-lucide-plus',
      action: 'create-proposal',
      color: 'primary',
      variant: 'solid'
    })
  }
  if (usesTutors.value) {
    actions.push({
      label: 'Convidar tutor',
      icon: 'i-lucide-mail-plus',
      to: '/company/tutor-invites',
      color: 'neutral',
      variant: 'outline'
    }, {
      label: 'Criar unidade',
      icon: 'i-lucide-building-2',
      to: '/company/locations',
      color: 'neutral',
      variant: 'outline'
    })
  }
  actions.push({
    label: 'Ver estágios',
    icon: 'i-lucide-book-user',
    to: '/company/assignments',
    color: 'neutral',
    variant: 'outline'
  })
  return actions
})

async function loadCompanyInternships() {
  if (!auth.state.accessToken) return

  const internships = await fetchCompanyInternships(auth.state.accessToken, {
    school_year: activeSchoolYearCode.value || undefined
  })
  companyInternships.value = internships.items

  const detailTargets = internships.items.filter(item =>
    ['accepted', 'completed'].includes(String(item.status || '').trim().toLowerCase())
  )
  const detailResults = await Promise.allSettled(
    detailTargets.map(item => fetchCompanyInternshipDetail(auth.state.accessToken as string, item.id))
  )
  companyInternshipDetails.value = detailResults
    .filter((result): result is PromiseFulfilledResult<CompanyInternshipDetail> => result.status === 'fulfilled')
    .map(result => result.value)
}

async function loadTutorProgramOverview() {
  if (!auth.state.accessToken) return

  tutorProgramError.value = ''
  try {
    const settings = await fetchCompanySettings(auth.state.accessToken)
    usesTutors.value = settings.uses_tutors === true
  } catch (caught) {
    usesTutors.value = false
    tutorProgramError.value = extractApiErrorMessage(caught, 'Não foi possível ler o estado da tutoria.')
    return
  }

  if (!usesTutors.value) {
    tutorsCount.value = 0
    activeTutorsCount.value = 0
    locationsCount.value = 0
    activeLocationsCount.value = 0
    pendingInvitesCount.value = 0
    return
  }

  try {
    const [tutors, locations, invites] = await Promise.all([
      fetchCompanyTutorsList(auth.state.accessToken),
      fetchCompanyLocationsList(auth.state.accessToken),
      fetchCompanyTutorInvites(auth.state.accessToken)
    ])
    tutorsCount.value = tutors.length
    activeTutorsCount.value = tutors.filter((t: CompanyTutorSummary) => t.is_active !== false).length
    locationsCount.value = locations.length
    activeLocationsCount.value = locations.filter((l: CompanyLocationSummary) => l.is_active !== false).length
    pendingInvitesCount.value = invites.filter((invite: CompanyTutorInvite) => (invite.status || '').toLowerCase() === 'pending').length
  } catch (caught) {
    tutorProgramError.value = extractApiErrorMessage(caught, 'Não foi possível carregar a tutoria.')
  }
}

async function loadDashboard() {
  loading.value = true
  error.value = ''
  internshipsError.value = ''

  try {
    if (!auth.state.accessToken) {
      error.value = 'Sessão inválida.'
      return
    }

    const statusData = await fetchCompanyStatus(auth.state.accessToken)
    status.value = statusData.status || null
    activeInActiveSchoolYear.value = statusData.active_in_active_school_year === true
    activeSchoolYearCode.value = statusData.active_school_year_code || ''
    profileCompleted.value = statusData.profile_completed === true
    authorizedCourseCount.value = Number(statusData.authorized_course_count || 0)
    canSubmitOffers.value = statusData.can_submit_offers === true

    try {
      await loadCompanyInternships()
    } catch (caught) {
      companyInternships.value = []
      companyInternshipDetails.value = []
      internshipsError.value = extractApiErrorMessage(caught, 'Não foi possível carregar os estágios da empresa.')
    }

    await loadTutorProgramOverview()
  } catch (caught) {
    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar o estado da empresa.')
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
  void router.push(`/company/internships/${id}`)
}

onMounted(loadDashboard)
</script>

<template>
  <UDashboardPanel id="company-dashboard">
    <template #header>
      <UDashboardNavbar title="Área da empresa">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-4">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="space-y-1">
            <h1 class="text-2xl font-semibold text-highlighted">Área da empresa</h1>
            <p class="text-sm text-toned">
              Acompanhe os estágios, tutores e operações da empresa no ano letivo ativo.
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
          A carregar estado...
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
            :title="readinessMessage"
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

          <section class="space-y-3">
            <h2 class="text-base font-semibold text-highlighted">Acompanhamento</h2>
            <div class="grid gap-3 md:grid-cols-2">
              <div
                v-for="item in trackingCards"
                :key="item.title"
                class="rounded-xl border border-default bg-white p-4 shadow-sm dark:bg-gray-950"
              >
                <div class="flex h-full flex-col gap-3">
                  <div class="flex items-start gap-3">
                    <UIcon :name="item.icon" class="mt-0.5 size-5 text-muted" />
                    <h3 class="min-w-0 flex-1 text-sm font-medium text-highlighted">{{ item.title }}</h3>
                  </div>
                  <p class="text-2xl font-semibold text-highlighted">{{ item.value }}</p>
                  <p class="min-h-8 text-xs text-toned">{{ item.value > 0 ? item.description : 'Sem registos em acompanhamento' }}</p>
                  <UButton
                    v-if="item.value > 0"
                    :to="item.to"
                    :label="item.label"
                    color="neutral"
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
              <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div class="space-y-1">
                  <h2 class="text-base font-semibold text-highlighted">Tutoria</h2>
                  <p class="text-sm text-toned">
                    {{ usesTutors ? 'Acompanhamento diário delegado a tutores da empresa.' : 'Delegue o acompanhamento diário dos estagiários a tutores da empresa.' }}
                  </p>
                </div>
                <UBadge :color="usesTutors ? 'success' : 'neutral'" variant="subtle" class="w-fit">
                  {{ usesTutors ? 'Ativa' : 'Inativa' }}
                </UBadge>
              </div>

              <div class="mt-5 space-y-4">
                <UAlert
                  v-if="tutorProgramError"
                  color="error"
                  variant="soft"
                  icon="i-lucide-circle-alert"
                  :title="tutorProgramError"
                />

                <template v-if="usesTutors">
                  <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                    <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
                      <p class="text-xs text-toned">Tutores ativos</p>
                      <p class="mt-2 text-2xl font-semibold text-highlighted">{{ activeTutorsCount }}</p>
                    </div>
                    <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
                      <p class="text-xs text-toned">Unidades</p>
                      <p class="mt-2 text-2xl font-semibold text-highlighted">{{ activeLocationsCount }}</p>
                    </div>
                    <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
                      <p class="text-xs text-toned">Delegados</p>
                      <p class="mt-2 text-2xl font-semibold text-highlighted">{{ delegatedInternshipsCount }}</p>
                    </div>
                    <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
                      <p class="text-xs text-toned">Pendências</p>
                      <p class="mt-2 text-2xl font-semibold text-highlighted">{{ activeAssignmentsWithoutTutorCount + pendingInvitesCount }}</p>
                    </div>
                    <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
                      <p class="text-xs text-toned">Convites</p>
                      <p class="mt-2 text-2xl font-semibold text-highlighted">{{ pendingInvitesCount }}</p>
                    </div>
                  </div>

                  <div v-if="tutorWarnings.length" class="grid gap-3 lg:grid-cols-3">
                    <UAlert
                      v-for="warning in tutorWarnings"
                      :key="warning.title"
                      color="warning"
                      variant="soft"
                      :icon="warning.icon"
                      :title="warning.title"
                      :description="warning.description"
                    />
                  </div>

                  <div class="flex flex-wrap gap-2">
                    <UButton to="/company/tutors" label="Gerir tutores" icon="i-lucide-user-round-cog" />
                    <UButton to="/company/locations" color="neutral" variant="outline" label="Gerir unidades" icon="i-lucide-building-2" />
                    <UButton to="/company/tutor-invites" color="neutral" variant="outline" label="Convites" icon="i-lucide-mail-plus" />
                  </div>
                </template>

                <template v-else>
                  <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm text-toned">
                    O modo tutor está inativo. A gestão desta opção está disponível no menu lateral, em Modo tutor.
                  </div>
                </template>
              </div>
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

          <section class="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <h2 class="text-base font-semibold text-highlighted">Estágios em acompanhamento</h2>
              <UAlert
                v-if="internshipsError"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="internshipsError"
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
                        <TableText :value="item.company_tutor_name || 'Sem tutor'" />
                      </td>
                      <td class="py-3 text-right">
                        <TableActionButton
                          :to="`/company/assignments/${item.id}`"
                          label="Abrir estágio"
                          icon="i-lucide-arrow-up-right"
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
                to="/company/assignments"
                label="Ver todos os estágios"
                trailing-icon="i-lucide-arrow-right"
                color="primary"
                variant="link"
                class="mt-5 px-0"
              />
            </div>

            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <h2 class="text-base font-semibold text-highlighted">Contexto</h2>
              <div class="mt-5 space-y-4 text-sm">
                <div class="flex items-center justify-between gap-4">
                  <span class="text-toned">Conta</span>
                  <UBadge :label="companyStatusLabel(status)" color="neutral" variant="subtle" />
                </div>
                <div class="flex items-center justify-between gap-4">
                  <span class="text-toned">Ano letivo</span>
                  <span class="font-medium text-highlighted">{{ activeSchoolYearCode || 'Sem ano ativo' }}</span>
                </div>
                <div class="flex items-center justify-between gap-4">
                  <span class="text-toned">Cursos autorizados</span>
                  <span class="font-medium text-highlighted">{{ authorizedCourseCount }}</span>
                </div>
                <div class="flex items-center justify-between gap-4">
                  <span class="text-toned">Operações</span>
                  <UBadge :label="canSubmitOffers ? 'Disponíveis' : 'Bloqueadas'" :color="canSubmitOffers ? 'success' : 'warning'" variant="subtle" />
                </div>
                <UButton
                  v-if="showOnboardingAction"
                  to="/company/onboarding"
                  label="Abrir registo"
                  color="neutral"
                  variant="outline"
                  block
                />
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
    description="Defina o planeamento proposto. A direção de curso irá rever e fechar o planeamento final."
    :ui="{ content: 'sm:max-w-4xl' }"
  >
    <template #body>
      <CompanyProposalModalForm
        v-if="proposalModalOpen"
        owner="company"
        @cancel="proposalModalOpen = false"
        @saved="handleProposalCreated"
      />
    </template>
  </UModal>
</template>
