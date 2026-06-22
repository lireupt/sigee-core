<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  assignmentOperationalStateColor,
  assignmentOperationalStateLabel
} from '../../utils/companyArea'
import {
  assignmentStatusLabel,
  fetchSuperDirectorAssignmentDetail,
  fetchSuperDirectorCompanyOperationalTutors,
  formatSuperDirectorDateTime,
  internshipStatusLabel as internshipStateLabel,
  summarizeSuperDirectorError,
  type SuperDirectorCompanyTutor,
  type SuperDirectorAssignmentDetail
} from '../../utils/superDirector'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const assignment = ref<SuperDirectorAssignmentDetail | null>(null)
const tutors = ref<SuperDirectorCompanyTutor[]>([])
const activeSection = ref('overview')

const assignmentId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const workspaceSections = [
  { label: 'Visão geral', value: 'overview', icon: 'i-lucide-layout-dashboard' },
  { label: 'Resumo operacional', value: 'operational', icon: 'i-lucide-clipboard-list' },
  { label: 'Estágio & Tutor', value: 'company', icon: 'i-lucide-building-2' }
]
const workspaceTabsUi = {
  trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}
const normalizedStatus = computed(() => String(assignment.value?.status || '').trim().toLowerCase())
const internshipStatusLabel = computed(() => {
  const internship = assignment.value?.internship as { status?: string } | undefined
  return internshipStateLabel(internship?.status) || 'Sem estado'
})
const activeTutorOptions = computed(() =>
  tutors.value.filter(tutor => tutor.is_active !== false).map(tutor => ({
    label: tutor.name || tutor.email || `Tutor ${tutor.id}`,
    value: tutor.id
  }))
)
const companyUsesTutors = computed(() => assignment.value?.company_uses_tutors === true || activeTutorOptions.value.length > 0)
const operationalState = computed(() => {
  const persisted = assignment.value?.assignment_operational_state || 'institutional_company'
  if (
    companyUsesTutors.value
    && !assignment.value?.company_tutor_id
    && ['accepted', 'interruption_requested'].includes(normalizedStatus.value)
    && persisted === 'institutional_company'
  ) {
    return 'needs_reassignment'
  }
  return persisted
})
const assignmentCompanyId = computed(() => {
  const internship = assignment.value?.internship as { company?: { id?: number | string }, company_id?: number | string } | undefined
  return assignment.value?.company_id || internship?.company_id || internship?.company?.id || ''
})
const statusSummary = computed(() => {
  if (normalizedStatus.value === 'proposed') return 'Proposta enviada ao aluno e a aguardar resposta.'
  if (normalizedStatus.value === 'accepted') return 'Atribuição aceite e em execução.'
  if (normalizedStatus.value === 'interruption_requested') return 'A empresa pediu a interrupção e a decisão está pendente no diretor de curso.'
  if (normalizedStatus.value === 'interrupted') return 'Estágio interrompido com histórico preservado para recolocação.'
  if (normalizedStatus.value === 'completed') return 'Estágio concluído.'
  if (normalizedStatus.value === 'declined') return 'Atribuição recusada.'
  if (normalizedStatus.value === 'cancelled') return 'Atribuição cancelada.'
  return 'Estado sem resumo específico.'
})
const hasInterruptionHistory = computed(() => Boolean(
  assignment.value?.interruption_reason
  || assignment.value?.interruption_requested_at
  || assignment.value?.interruption_decision_note
))

function assignmentStatusColor(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (['accepted', 'completed'].includes(normalized)) return 'success'
  if (['proposed', 'interruption_requested'].includes(normalized)) return 'warning'
  if (['interrupted', 'declined', 'cancelled', 'closed_early'].includes(normalized)) return 'error'
  return 'neutral'
}

function formatMinutes(value?: number | null) {
  const minutes = Number(value || 0)
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return `${hours}h ${rest}m`
}

async function loadAssignment() {
  if (!auth.state.accessToken || !assignmentId.value) return
  loading.value = true
  error.value = ''
  try {
    assignment.value = await fetchSuperDirectorAssignmentDetail(auth.state.accessToken, assignmentId.value)
  } catch (caught) {
    assignment.value = null
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o estágio.')
  } finally {
    loading.value = false
  }
}

async function loadTutors() {
  if (!auth.state.accessToken || !assignmentCompanyId.value) return
  try {
    tutors.value = await fetchSuperDirectorCompanyOperationalTutors(auth.state.accessToken, assignmentCompanyId.value)
  } catch {
    tutors.value = []
  }
}

function openStudentDetail(studentId?: number | string) {
  if (!studentId) return
  void router.push(`/super-director/students/${studentId}`)
}

function openCompanyDetail() {
  if (!assignmentCompanyId.value) return
  void router.push(`/super-director/companies/${assignmentCompanyId.value}`)
}

function openSummaries() {
  void router.push(`/super-director/daily-logs/assignments/${assignmentId.value}`)
}

onMounted(async () => {
  await loadAssignment()
  await loadTutors()
})
</script>

<template>
  <UDashboardPanel id="super-director-assignment-detail">
    <template #header>
      <UDashboardNavbar title="Supervisão transversal">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-xl font-semibold text-highlighted">Detalhe do estágio</h1>
            <p class="text-sm text-toned">Leitura transversal do contexto e estado do estágio.</p>
          </div>

          <UButton
            label="Voltar"
            color="neutral"
            variant="outline"
            icon="i-lucide-arrow-left"
            @click="router.push('/super-director/assignments')"
          />
        </div>

        <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
        <UAlert
          v-if="!loading && assignment && normalizedStatus === 'interruption_requested'"
          color="warning"
          variant="soft"
          icon="i-lucide-info"
          title="Interrupção pedida. A decisão pertence ao diretor de curso."
        />
        <UAlert
          v-if="!loading && assignment && normalizedStatus === 'interrupted'"
          color="error"
          variant="soft"
          icon="i-lucide-info"
          title="Estágio interrompido. O aluno voltou ao circuito de colocação."
        />

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
          A carregar detalhe do estágio...
        </div>

        <div v-else-if="error && !assignment" class="rounded-xl border border-default px-4 py-6">
          <div class="space-y-4">
            <p class="text-sm text-toned">
              Não foi possível abrir este detalhe de estágio.
            </p>
            <div class="flex flex-wrap gap-2">
              <UButton label="Tentar novamente" color="neutral" variant="outline" @click="loadAssignment" />
              <UButton label="Voltar aos estágios" color="neutral" @click="router.push('/super-director/assignments')" />
            </div>
          </div>
        </div>

        <template v-else-if="assignment">
          <UTabs
            v-model="activeSection"
            :items="workspaceSections"
            :content="false"
            :ui="workspaceTabsUi"
            class="w-full"
          />

          <div
            v-if="activeSection === 'overview'"
            class="grid items-start gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(320px,0.8fr)]"
          >
            <UPageCard variant="subtle">
              <template #body>
                <div class="space-y-5">
                  <div class="flex flex-wrap items-center justify-between gap-3">
                    <div class="flex items-center gap-2">
                      <UIcon name="i-lucide-briefcase-business" class="size-5 text-primary" />
                      <h2 class="text-base font-semibold text-highlighted">Resumo da atribuição</h2>
                    </div>
                    <UBadge :color="assignmentStatusColor(assignment.status)" variant="subtle">
                      {{ assignmentStatusLabel(assignment.status) }}
                    </UBadge>
                  </div>

                  <div class="grid gap-3 sm:grid-cols-3">
                    <div class="rounded-xl border border-default bg-default/40 p-4">
                      <div class="flex items-center gap-2 text-primary">
                        <UIcon name="i-lucide-clock-3" class="size-5" />
                        <p class="text-xs font-medium uppercase tracking-wide">Horas aprovadas</p>
                      </div>
                      <p class="mt-3 text-xl font-semibold text-highlighted">
                        {{ formatMinutes(assignment.approved_minutes) }}
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/40 p-4">
                      <div class="flex items-center gap-2 text-primary">
                        <UIcon name="i-lucide-timer" class="size-5" />
                        <p class="text-xs font-medium uppercase tracking-wide">Horas exigidas</p>
                      </div>
                      <p class="mt-3 text-xl font-semibold text-highlighted">
                        {{ formatMinutes(assignment.required_minutes) }}
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/40 p-4">
                      <div class="flex items-center gap-2 text-primary">
                        <UIcon name="i-lucide-hourglass" class="size-5" />
                        <p class="text-xs font-medium uppercase tracking-wide">Conclusão</p>
                      </div>
                      <p class="mt-3 font-semibold text-highlighted">
                        {{ assignment.completion_ready ? 'Disponível' : 'Ainda não disponível' }}
                      </p>
                    </div>
                  </div>

                  <div class="grid gap-3 sm:grid-cols-2">
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Ano letivo</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.academic_year || '—' }}</p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Proposta enviada</p>
                      <p class="mt-1 font-medium text-highlighted">
                        {{ formatSuperDirectorDateTime(assignment.proposed_at) }}
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Resposta do estudante</p>
                      <p class="mt-1 font-medium text-highlighted">
                        {{ formatSuperDirectorDateTime(assignment.responded_at) }}
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Situação atual</p>
                      <p class="mt-1 text-sm text-toned">{{ statusSummary }}</p>
                    </div>
                  </div>
                </div>
              </template>
            </UPageCard>

            <UPageCard variant="subtle">
              <template #body>
                <div class="space-y-5">
                  <div class="flex items-center gap-2">
                    <UIcon name="i-lucide-graduation-cap" class="size-5 text-primary" />
                    <h2 class="text-base font-semibold text-highlighted">Estudante</h2>
                  </div>

                  <div class="grid gap-3">
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Nome</p>
                      <p class="mt-1 font-medium text-highlighted">
                        {{ assignment.student_full_name || assignment.student_label || '—' }}
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Email</p>
                      <p class="mt-1 break-all font-medium text-highlighted">{{ assignment.student_email || '—' }}</p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Número</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.student_number || '—' }}</p>
                    </div>
                  </div>

                  <div v-if="assignment.student" class="border-t border-default pt-4">
                    <UButton
                      label="Abrir estudante"
                      color="neutral"
                      variant="outline"
                      icon="i-lucide-arrow-up-right"
                      block
                      @click="openStudentDetail(assignment.student)"
                    />
                  </div>
                </div>
              </template>
            </UPageCard>
          </div>

          <UPageCard
            v-if="hasInterruptionHistory && activeSection === 'overview'"
            variant="subtle"
          >
            <template #body>
              <div class="space-y-4">
                <div class="flex items-center gap-2">
                  <UIcon name="i-lucide-triangle-alert" class="size-5 text-warning" />
                  <h2 class="text-base font-semibold text-highlighted">Histórico da interrupção</h2>
                </div>
                <div class="grid gap-3 md:grid-cols-2">
                  <div v-if="assignment.interruption_reason" class="rounded-xl border border-default bg-default/30 px-4 py-3">
                    <p class="text-xs font-medium uppercase tracking-wide text-toned">Motivo do pedido</p>
                    <p class="mt-1 text-sm text-highlighted">{{ assignment.interruption_reason }}</p>
                  </div>
                  <div v-if="assignment.interruption_requested_at" class="rounded-xl border border-default bg-default/30 px-4 py-3">
                    <p class="text-xs font-medium uppercase tracking-wide text-toned">Pedido em</p>
                    <p class="mt-1 text-sm text-highlighted">{{ formatSuperDirectorDateTime(assignment.interruption_requested_at) }}</p>
                  </div>
                  <div v-if="assignment.interruption_decided_at" class="rounded-xl border border-default bg-default/30 px-4 py-3">
                    <p class="text-xs font-medium uppercase tracking-wide text-toned">Decisão em</p>
                    <p class="mt-1 text-sm text-highlighted">{{ formatSuperDirectorDateTime(assignment.interruption_decided_at) }}</p>
                  </div>
                  <div v-if="assignment.interruption_decision_note" class="rounded-xl border border-default bg-default/30 px-4 py-3">
                    <p class="text-xs font-medium uppercase tracking-wide text-toned">Nota da decisão</p>
                    <p class="mt-1 text-sm text-highlighted">{{ assignment.interruption_decision_note }}</p>
                  </div>
                  <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                    <p class="text-xs font-medium uppercase tracking-wide text-toned">Horas validadas</p>
                    <p class="mt-1 text-sm font-medium text-highlighted">{{ formatMinutes(assignment.approved_minutes) }}</p>
                  </div>
                  <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                    <p class="text-xs font-medium uppercase tracking-wide text-toned">Carga horária em falta</p>
                    <p class="mt-1 text-sm font-medium text-highlighted">
                      {{ formatMinutes(Math.max(0, Number(assignment.required_minutes || 0) - Number(assignment.approved_minutes || 0))) }}
                    </p>
                  </div>
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard v-if="activeSection === 'operational'" variant="subtle">
            <template #body>
              <div class="space-y-5">
                <div class="flex flex-wrap items-center justify-between gap-4 border-b border-default pb-5">
                  <div class="flex items-start gap-3">
                    <div class="rounded-lg bg-primary/10 p-2 text-primary">
                      <UIcon name="i-lucide-clipboard-list" class="size-5" />
                    </div>
                    <div>
                      <h2 class="text-base font-semibold text-highlighted">Resumo operacional</h2>
                      <p class="mt-1 max-w-3xl text-sm text-toned">
                        Indicadores de execução, carga horária e acesso direto aos sumários.
                      </p>
                    </div>
                  </div>
                  <UButton
                    label="Abrir diário de estágio"
                    icon="i-lucide-calendar-range"
                    variant="outline"
                    @click="openSummaries"
                  />
                </div>

                <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
                  <div class="rounded-xl border border-default bg-default/40 p-4">
                    <div class="flex items-center gap-2 text-primary">
                      <UIcon name="i-lucide-circle-check-big" class="size-5" />
                      <p class="text-xs font-medium uppercase tracking-wide">Horas aprovadas</p>
                    </div>
                    <p class="mt-3 text-2xl font-semibold text-highlighted">{{ formatMinutes(assignment.approved_minutes) }}</p>
                  </div>
                  <div class="rounded-xl border border-default bg-default/40 p-4">
                    <div class="flex items-center gap-2 text-primary">
                      <UIcon name="i-lucide-clock" class="size-5" />
                      <p class="text-xs font-medium uppercase tracking-wide">Horas exigidas</p>
                    </div>
                    <p class="mt-3 text-2xl font-semibold text-highlighted">{{ formatMinutes(assignment.required_minutes) }}</p>
                  </div>
                  <div class="rounded-xl border border-default bg-default/40 p-4">
                    <div class="flex items-center gap-2 text-primary">
                      <UIcon name="i-lucide-hourglass" class="size-5" />
                      <p class="text-xs font-medium uppercase tracking-wide">Horas em falta</p>
                    </div>
                    <p class="mt-3 text-2xl font-semibold text-highlighted">
                      {{ formatMinutes(Math.max(0, Number(assignment.required_minutes || 0) - Number(assignment.approved_minutes || 0))) }}
                    </p>
                  </div>
                  <div class="rounded-xl border border-default bg-default/40 p-4">
                    <div class="flex items-center gap-2 text-primary">
                      <UIcon name="i-lucide-clipboard-check" class="size-5" />
                      <p class="text-xs font-medium uppercase tracking-wide">Pronto para conclusão</p>
                    </div>
                    <p
                      class="mt-3 text-2xl font-semibold"
                      :class="assignment.completion_ready ? 'text-success' : 'text-error'"
                    >
                      {{ assignment.completion_ready ? 'Sim' : 'Não' }}
                    </p>
                  </div>
                </div>
              </div>
            </template>
          </UPageCard>

          <div
            v-if="activeSection === 'company'"
            class="grid items-stretch gap-4 xl:grid-cols-[minmax(320px,0.85fr)_minmax(0,1.45fr)]"
          >
            <UPageCard variant="subtle" class="h-full">
              <template #body>
                <div class="flex h-full flex-col gap-5">
                  <div class="flex flex-wrap items-center justify-between gap-3">
                    <div class="flex items-center gap-2">
                      <UIcon name="i-lucide-users" class="size-5 text-primary" />
                      <h2 class="text-base font-semibold text-highlighted">Tutor da empresa</h2>
                    </div>
                    <UBadge :color="assignmentOperationalStateColor(operationalState)" variant="subtle">
                      {{ assignmentOperationalStateLabel(operationalState) }}
                    </UBadge>
                  </div>

                  <div class="grid gap-3">
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Tutor atual</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.company_tutor_name || 'Sem tutor atribuído' }}</p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Contacto</p>
                      <p class="mt-1 break-all font-medium text-highlighted">
                        {{ assignment.company_tutor_email || '—' }}
                        <span v-if="assignment.company_tutor_phone"> · {{ assignment.company_tutor_phone }}</span>
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Função</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.company_tutor_position || '—' }}</p>
                    </div>
                  </div>

                  <div
                    v-if="operationalState === 'needs_reassignment' || operationalState === 'orphaned'"
                    class="mt-auto flex items-center gap-3 rounded-xl border px-4 py-3"
                    :class="operationalState === 'orphaned'
                      ? 'border-error/40 bg-error/5 text-error'
                      : 'border-warning/40 bg-warning/5 text-warning'"
                  >
                    <UIcon
                      :name="operationalState === 'orphaned' ? 'i-lucide-circle-alert' : 'i-lucide-user-round-x'"
                      class="size-5 shrink-0"
                    />
                    <p class="text-sm font-medium">
                      {{ operationalState === 'orphaned' ? 'Existe uma inconsistência neste estágio.' : 'Tutor por atribuir.' }}
                    </p>
                  </div>
                </div>
              </template>
            </UPageCard>

            <UPageCard variant="subtle" class="h-full">
              <template #body>
                <div class="flex h-full flex-col gap-5">
                  <div class="flex flex-wrap items-center justify-between gap-3">
                    <div class="flex items-center gap-2">
                      <UIcon name="i-lucide-building-2" class="size-5 text-primary" />
                      <h2 class="text-base font-semibold text-highlighted">Estágio e empresa</h2>
                    </div>
                    <UBadge color="neutral" variant="subtle">{{ internshipStatusLabel }}</UBadge>
                  </div>

                  <div class="grid gap-3 sm:grid-cols-2">
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3 sm:col-span-2">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Estágio</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.internship?.title || '—' }}</p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3 sm:col-span-2">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Empresa</p>
                      <p class="mt-1 font-medium text-highlighted">
                        {{ assignment.internship?.company_name || assignment.internship?.company?.name || '—' }}
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Unidade</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.company_location_name || '—' }}</p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Curso</p>
                      <p class="mt-1 font-medium text-highlighted">
                        {{ assignment.internship?.course_name || assignment.internship?.course?.name || '—' }}
                      </p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Início planeado</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.internship?.start_date || '—' }}</p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Fim planeado</p>
                      <p class="mt-1 font-medium text-highlighted">{{ assignment.internship?.end_date || '—' }}</p>
                    </div>
                    <div class="rounded-xl border border-default bg-default/30 px-4 py-3 sm:col-span-2">
                      <p class="text-xs font-medium uppercase tracking-wide text-toned">Nota da atribuição</p>
                      <p class="mt-1 text-sm text-toned">{{ assignment.note || 'Sem nota registada.' }}</p>
                    </div>
                  </div>

                  <div v-if="assignmentCompanyId" class="mt-auto border-t border-default pt-4">
                    <UButton
                      label="Abrir empresa"
                      color="neutral"
                      variant="outline"
                      icon="i-lucide-arrow-up-right"
                      block
                      @click="openCompanyDetail"
                    />
                  </div>
                </div>
              </template>
            </UPageCard>
          </div>
        </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
