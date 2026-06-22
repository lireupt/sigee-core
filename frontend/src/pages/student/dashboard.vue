<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { HttpError } from '../../lib/http'
import { useAuthStore } from '../../stores/auth'
import {
  downloadStudentFinalEvaluationPdf,
  downloadStudentFinalPackage,
  fetchStudentAssignmentDocuments,
  fetchStudentAssignments,
  fetchStudentDailyLog,
  fetchStudentDailySummaryReport,
  fetchStudentFinalEvaluation,
  formatStudentDate,
  studentAssignmentStatusColor,
  studentAssignmentStatusLabel,
  summarizeStudentDailyLogError,
  summarizeStudentFinalEvaluationError,
  summarizeStudentFinalPackageError,
  triggerStudentFinalEvaluationDownload,
  triggerStudentFinalPackageDownload,
  type StudentAssignment,
  type StudentAssignmentDocument,
  type StudentDailyLog,
  type StudentFinalEvaluation,
  type StudentDailySummaryReport
} from '../../utils/student'

const auth = useAuthStore()

const loading = ref(false)
const error = ref('')
const documentsError = ref('')
const finalEvaluationError = ref('')
const finalEvaluationLoading = ref(false)
const finalPackageError = ref('')
const finalPackageLoading = ref(false)
const downloadsOpen = ref(false)
const dailyLog = ref<StudentDailyLog | null>(null)
const dailySummaryReport = ref<StudentDailySummaryReport | null>(null)
const finalEvaluation = ref<StudentFinalEvaluation | null>(null)
const assignmentDocuments = ref<StudentAssignmentDocument[]>([])
const assignments = ref<StudentAssignment[]>([])
const awaitingPlacement = ref(false)

type BadgeColor = 'primary' | 'secondary' | 'success' | 'info' | 'warning' | 'error' | 'neutral'

const assignmentStatus = computed(() => String(dailyLog.value?.assignment?.status || '').trim().toLowerCase())
const isCompletedAssignment = computed(() => ['completed', 'closed_early'].includes(assignmentStatus.value))
const allArchived = computed(() => assignments.value.length > 0 && assignments.value.every(item => item.archived_at !== null && item.archived_at !== undefined))
const finalPackageAssignmentId = computed(() => dailyLog.value?.assignment?.id || assignments.value.find(item => item.archived_at)?.id || null)
const validatedDocuments = computed(() => assignmentDocuments.value.filter(item => String(item.status || '').toLowerCase() === 'validated'))
const finalEvaluationAvailable = computed(() => String(finalEvaluation.value?.status || '').toLowerCase() === 'finalized')
const finalEvaluationStatus = computed(() => finalEvaluationAvailable.value ? 'Finalizada' : 'Pendente')
const approvedHours = computed(() => Number(dailyLog.value?.approved_hours || 0))
const totalRequiredHours = computed(() => Number(dailyLog.value?.total_required_hours || 0))
const progressPercent = computed(() => {
  if (totalRequiredHours.value <= 0) return 0
  return Math.min(Math.round((approvedHours.value / totalRequiredHours.value) * 100), 100)
})
const todayExpectedDaysCount = computed(() => (dailyLog.value?.expected_days || []).filter(item => item.is_today).length)
const missingExpectedDaysCount = computed(() => dailyLog.value?.missing_expected_days_count || 0)
const dailyLogStatusCards = computed(() => {
  const log = dailyLog.value
  const expected = Number(log?.expected_days_count || 0)
  const approved = Number(log?.approved_expected_days_count || 0)
  const submitted = Number(log?.submitted_expected_days_count || 0)
  const missing = Number(log?.missing_expected_days_count || 0)
  const remaining = Math.max(expected - approved - submitted - missing, 0)

  return [
    { label: 'Aprovados', value: approved, color: '#10b981' },
    { label: 'Submetidos', value: submitted, color: '#f59e0b' },
    { label: 'Em falta', value: missing, color: '#ef4444' },
    { label: 'Por preencher', value: remaining, color: '#d1d5db' }
  ]
})
const dailyLogStatusTotal = computed(() =>
  dailyLogStatusCards.value.reduce((total, item) => total + item.value, 0)
)
const dailyLogDonutStyle = computed(() => {
  const total = dailyLogStatusTotal.value
  if (!total) {
    return { background: 'conic-gradient(#e5e7eb 0deg 360deg)' }
  }

  let start = 0
  const segments = dailyLogStatusCards.value.map((item) => {
    const size = (item.value / total) * 360
    const segment = `${item.color} ${start}deg ${start + size}deg`
    start += size
    return segment
  })

  return {
    background: `conic-gradient(${segments.join(', ')})`
  }
})
const hasDownloadableDocuments = computed(() => (
  finalEvaluationAvailable.value
  || validatedDocuments.value.some(item => Boolean(item.file))
))

const dashboardMetrics = computed(() => {
  const log = dailyLog.value
  if (!log) return []

  return [
    {
      title: 'Sumários em falta',
      value: String(missingExpectedDaysCount.value),
      description: missingExpectedDaysCount.value > 0 ? 'Regulariza estes dias no diário.' : 'Sem atraso registado.',
      icon: 'i-lucide-triangle-alert',
      color: missingExpectedDaysCount.value > 0 ? 'error' : 'success'
    },
    {
      title: 'Para hoje',
      value: String(todayExpectedDaysCount.value),
      description: todayExpectedDaysCount.value > 0 ? 'Existe registo esperado hoje.' : 'Sem registo esperado hoje.',
      icon: 'i-lucide-calendar-days',
      color: todayExpectedDaysCount.value > 0 ? 'warning' : 'neutral'
    },
    {
      title: 'Dias aprovados',
      value: String(log.approved_expected_days_count ?? 0),
      description: `${log.expected_days_count ?? 0} dia(s) esperado(s) no total.`,
      icon: 'i-lucide-badge-check',
      color: 'success'
    },
    {
      title: 'Horas restantes',
      value: `${log.remaining_hours} h`,
      description: `${log.approved_hours} h aprovadas de ${log.total_required_hours} h.`,
      icon: 'i-lucide-clock-3',
      color: Number(log.remaining_hours || 0) > 0 ? 'warning' : 'success'
    }
  ]
})

const primaryStudentAction = computed(() => {
  if (isCompletedAssignment.value) {
    return {
      label: 'Descarregar pacote final',
      icon: 'i-lucide-download',
      disabled: !hasDownloadableDocuments.value,
      loading: finalPackageLoading.value,
      action: downloadFinalPackage
    }
  }
  return {
    label: missingExpectedDaysCount.value > 0 ? 'Regularizar diário' : 'Abrir diário',
    icon: 'i-lucide-clipboard-check',
    disabled: false,
    loading: false,
    action: () => {}
  }
})

const attentionMessage = computed(() => {
  const log = dailyLog.value
  if (!log) return ''
  const assignmentStatus = String(log.assignment?.status || '').trim().toLowerCase()
  if (assignmentStatus === 'completed' || assignmentStatus === 'closed_early') {
    return 'O estágio está concluído. Podes consultar o histórico e descarregar os documentos finais disponíveis.'
  }
  if (assignmentStatus === 'interrupted') {
    return 'O estágio anterior foi interrompido. O trabalho já validado mantém-se e a escola irá avançar com uma nova colocação.'
  }
  if (assignmentStatus === 'proposed') {
    return 'Existe uma proposta pendente para o seu percurso. Confirme a decisão na área de propostas e estágios.'
  }
  if (log.assignment?.internship?.planning_readiness?.final_planning_complete === false) {
    return 'Falta fechar o planeamento final antes de iniciar a fase de acompanhamento do diário.'
  }
  if ((log.missing_expected_days_count || 0) > 0) {
    return 'Existem dias em falta por regularizar. Comece pelo diário de estágio.'
  }
  if ((dailySummaryReport.value?.readiness?.is_ready ?? false) === true) {
    return 'O estágio está pronto para fechar o mapa final dos sumários.'
  }
  return 'O diário de estágio está atualizado. Continue normalmente o percurso e os registos do dia.'
})

const completionChecklist = computed<Array<{ label: string, value: string, color: BadgeColor, icon: string }>>(() => [
  {
    label: 'Avaliação Final',
    value: finalEvaluationStatus.value,
    color: finalEvaluationAvailable.value ? 'success' : 'warning',
    icon: 'i-lucide-clipboard-check'
  },
  {
    label: 'Documentos validados',
    value: documentsError.value
      ? 'Indisponível'
      : `${validatedDocuments.value.length} documento(s)`,
    color: validatedDocuments.value.length > 0 ? 'success' : 'neutral',
    icon: 'i-lucide-folder-check'
  }
])

function resetDownloadFeedback() {
  finalEvaluationError.value = ''
  finalPackageError.value = ''
}

async function downloadFinalPackage() {
  const assignmentId = finalPackageAssignmentId.value
  if (!auth.state.accessToken || !assignmentId || finalPackageLoading.value || (!isCompletedAssignment.value && !allArchived.value)) return

  resetDownloadFeedback()
  finalPackageLoading.value = true
  try {
    const file = await downloadStudentFinalPackage(auth.state.accessToken, assignmentId)
    triggerStudentFinalPackageDownload(file, assignmentId)
  } catch (caught) {
    finalPackageError.value = summarizeStudentFinalPackageError(caught)
  } finally {
    finalPackageLoading.value = false
  }
}

async function downloadFinalEvaluation() {
  const assignmentId = dailyLog.value?.assignment?.id
  if (!auth.state.accessToken || !assignmentId || finalEvaluationLoading.value || !finalEvaluationAvailable.value) return

  resetDownloadFeedback()
  finalEvaluationLoading.value = true
  try {
    const file = await downloadStudentFinalEvaluationPdf(auth.state.accessToken, assignmentId)
    triggerStudentFinalEvaluationDownload(file, assignmentId)
  } catch (caught) {
    finalEvaluationError.value = summarizeStudentFinalEvaluationError(caught, 'Não foi possível descarregar a avaliação final.')
  } finally {
    finalEvaluationLoading.value = false
  }
}

async function loadStudentOverview() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''
  documentsError.value = ''
  finalEvaluationError.value = ''
  finalPackageError.value = ''
  awaitingPlacement.value = false

  try {
    let log: StudentDailyLog | null = null
    try {
      const assignmentData = await fetchStudentAssignments(auth.state.accessToken, { page: 1, page_size: 100 })
      assignments.value = assignmentData.items
    } catch {
      assignments.value = []
    }

    try {
      const dailyLogData = await fetchStudentDailyLog(auth.state.accessToken)
      log = dailyLogData
      dailyLog.value = dailyLogData
      try {
        dailySummaryReport.value = await fetchStudentDailySummaryReport(auth.state.accessToken)
      } catch {
        dailySummaryReport.value = null
      }
    } catch (caught) {
      dailyLog.value = null
      dailySummaryReport.value = null
      if (caught instanceof HttpError && (caught.status === 404 || caught.status === 409 || caught.status === 400)) {
        awaitingPlacement.value = true
        assignmentDocuments.value = []
        finalEvaluation.value = null
        return
      }
      if (!allArchived.value) {
        throw caught
      }
    }

    const assignmentId = log?.assignment?.id
    if (assignmentId) {
      try {
        assignmentDocuments.value = await fetchStudentAssignmentDocuments(auth.state.accessToken, assignmentId)
      } catch (caught) {
        assignmentDocuments.value = []
        documentsError.value = summarizeStudentDailyLogError(caught, 'Não foi possível carregar os documentos validados.')
      }
      try {
        finalEvaluation.value = await fetchStudentFinalEvaluation(auth.state.accessToken, assignmentId)
      } catch {
        finalEvaluation.value = null
      }
    } else {
      assignmentDocuments.value = []
      finalEvaluation.value = null
    }
  } catch (caught) {
    dailyLog.value = null
    dailySummaryReport.value = null
    finalEvaluation.value = null
    assignmentDocuments.value = []
    assignments.value = []
    awaitingPlacement.value = false
    error.value = summarizeStudentDailyLogError(caught, 'Não foi possível carregar o painel do aluno.')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadStudentOverview()
})
</script>

<template>
  <UDashboardPanel id="student-dashboard">
    <template #header>
      <UDashboardNavbar title="Área do aluno">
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
            @click="loadStudentOverview"
          />
        </div>

        <UPageCard
          v-if="!allArchived || loading"
          title="Painel"
          description="Resumo simples do estado atual do estágio."
          icon="i-lucide-layout-dashboard"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="error && !awaitingPlacement"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="error"
              />

              <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
                A carregar painel...
              </div>

              <template v-else-if="dailyLog">
                <UPageCard
                  v-if="isCompletedAssignment"
                  title="Estágio concluído"
                  description="O teu estágio foi concluído com sucesso. Podes consultar os documentos finais e descarregar o teu processo."
                  icon="i-lucide-badge-check"
                  variant="subtle"
                  class="border-success/30 bg-success/5"
                >
                  <template #body>
                    <div class="space-y-4">
                      <div class="flex flex-wrap items-center gap-3">
                        <UBadge :color="studentAssignmentStatusColor(dailyLog.assignment.status)" variant="subtle">
                          {{ studentAssignmentStatusLabel(dailyLog.assignment.status) }}
                        </UBadge>
                        <span class="text-sm text-toned">
                          {{ dailyLog.assignment.company_name || 'Empresa' }} · {{ dailyLog.assignment.internship?.title || 'Estágio' }}
                        </span>
                      </div>

                      <UAlert
                        v-if="documentsError"
                        color="warning"
                        variant="soft"
                        icon="i-lucide-triangle-alert"
                        :title="documentsError"
                      />

                      <UAlert
                        v-if="finalPackageError || finalEvaluationError"
                        color="error"
                        variant="soft"
                        icon="i-lucide-circle-alert"
                        :title="finalPackageError || finalEvaluationError"
                      />

                      <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                        <div
                          v-for="item in completionChecklist"
                          :key="item.label"
                          class="rounded-lg border border-default bg-default/40 px-4 py-3"
                        >
                          <div class="flex items-start gap-3">
                            <UIcon :name="item.icon" class="mt-0.5 size-5 shrink-0 text-primary" />
                            <div class="min-w-0 space-y-2">
                              <p class="text-sm font-medium text-highlighted">{{ item.label }}</p>
                              <UBadge :color="item.color" variant="subtle">{{ item.value }}</UBadge>
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  </template>

                  <template #footer>
                    <div class="flex flex-wrap gap-3">
                      <UButton
                        :label="finalPackageLoading ? 'A preparar o pacote...' : 'Descarregar pacote final'"
                        icon="i-lucide-download"
                        :loading="finalPackageLoading"
                        :disabled="!hasDownloadableDocuments"
                        @click="downloadFinalPackage"
                      />
                      <UButton
                        label="Ver documentos individuais"
                        icon="i-lucide-list"
                        color="neutral"
                        variant="outline"
                        :disabled="!hasDownloadableDocuments"
                        @click="downloadsOpen = true"
                      />
                      <UButton
                        label="Ver mapa final"
                        icon="i-lucide-file-text"
                        color="neutral"
                        variant="outline"
                        to="/student/daily-summary-report"
                      />
                      <UButton
                        label="Ver avaliação final"
                        icon="i-lucide-clipboard-check"
                        color="neutral"
                        variant="outline"
                        :disabled="!finalEvaluationAvailable"
                        :loading="finalEvaluationLoading"
                        @click="downloadFinalEvaluation"
                      />
                    </div>
                  </template>
                </UPageCard>

                <UAlert
                  color="info"
                  variant="soft"
                  icon="i-lucide-info"
                  title="Como está o meu estágio?"
                  :description="attentionMessage"
                />

                <section class="rounded-xl border border-default bg-elevated/30 p-5">
                  <div class="grid gap-5 xl:grid-cols-[1.15fr,1fr]">
                    <div class="space-y-4">
                      <div class="flex flex-wrap items-start justify-between gap-3">
                        <div class="min-w-0 space-y-2">
                          <div class="flex flex-wrap items-center gap-2">
                            <UBadge :color="studentAssignmentStatusColor(dailyLog.assignment.status)" variant="subtle">
                              {{ studentAssignmentStatusLabel(dailyLog.assignment.status) }}
                            </UBadge>
                            <UBadge
                              v-if="missingExpectedDaysCount > 0"
                              color="error"
                              variant="soft"
                            >
                              {{ missingExpectedDaysCount }} em falta
                            </UBadge>
                          </div>
                          <div>
                            <h2 class="text-xl font-semibold text-highlighted">
                              {{ dailyLog.assignment.internship?.title || 'Estágio' }}
                            </h2>
                            <p class="text-sm text-toned">
                              {{ dailyLog.assignment.company_name || 'Empresa' }}
                            </p>
                          </div>
                        </div>
                      </div>

                      <div class="space-y-2">
                        <div class="flex items-center justify-between gap-3 text-sm">
                          <span class="font-medium text-highlighted">Progresso de horas aprovadas</span>
                          <span class="text-toned">{{ progressPercent }}%</span>
                        </div>
                        <div class="h-2 overflow-hidden rounded-full bg-muted">
                          <div
                            class="h-full rounded-full bg-primary transition-all"
                            :style="{ width: `${progressPercent}%` }"
                          />
                        </div>
                        <p class="text-sm text-toned">
                          {{ approvedHours }} h aprovadas de {{ totalRequiredHours }} h necessárias.
                        </p>
                      </div>

                      <div class="flex flex-wrap gap-3">
                        <UButton
                          v-if="isCompletedAssignment"
                          :label="primaryStudentAction.label"
                          :icon="primaryStudentAction.icon"
                          :loading="primaryStudentAction.loading"
                          :disabled="primaryStudentAction.disabled"
                          @click="primaryStudentAction.action"
                        />
                        <UButton
                          v-else
                          :label="primaryStudentAction.label"
                          :icon="primaryStudentAction.icon"
                          to="/student/daily-log"
                        />
                        <UButton
                          label="Abrir mapa final"
                          icon="i-lucide-file-text"
                          color="neutral"
                          variant="outline"
                          to="/student/daily-summary-report"
                        />
                        <UButton
                          label="Ver propostas"
                          icon="i-lucide-briefcase-business"
                          color="neutral"
                          variant="outline"
                          to="/student/assignments"
                        />
                      </div>
                    </div>

                    <div class="grid gap-3 sm:grid-cols-3">
                      <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                        <p class="text-xs font-medium uppercase text-toned">Início</p>
                        <p class="mt-1 font-semibold text-highlighted">
                          {{ formatStudentDate(dailyLog.assignment.internship?.start_date) }}
                        </p>
                      </div>
                      <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                        <p class="text-xs font-medium uppercase text-toned">Fim previsto</p>
                        <p class="mt-1 font-semibold text-highlighted">
                          {{ formatStudentDate(dailyLog.assignment.internship?.expected_end_date || dailyLog.assignment.internship?.end_date) }}
                        </p>
                      </div>
                      <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                        <p class="text-xs font-medium uppercase text-toned">Horas restantes</p>
                        <p class="mt-1 font-semibold text-highlighted">
                          {{ dailyLog.remaining_hours }} h
                        </p>
                      </div>
                    </div>
                  </div>
                </section>

                <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
                  <div
                    v-for="card in dashboardMetrics"
                    :key="card.title"
                    class="rounded-xl border border-default bg-default/40 px-4 py-4"
                  >
                    <div class="flex items-start justify-between gap-3">
                      <div class="min-w-0 space-y-2">
                        <p class="text-sm font-medium text-toned">{{ card.title }}</p>
                        <p class="text-2xl font-semibold text-highlighted">{{ card.value }}</p>
                      </div>
                      <div class="rounded-lg bg-elevated p-2">
                        <UIcon :name="card.icon" class="size-5 text-primary" />
                      </div>
                    </div>
                    <p class="mt-3 line-clamp-2 text-xs text-toned">
                      {{ card.description }}
                    </p>
                  </div>
                </div>

                <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
                    <h2 class="text-base font-semibold text-highlighted">Sumários por estado</h2>

                    <div class="mt-6 flex flex-col gap-6 sm:flex-row sm:items-center">
                      <div class="relative size-40 shrink-0 rounded-full" :style="dailyLogDonutStyle">
                        <div class="absolute inset-8 flex items-center justify-center rounded-full bg-white dark:bg-gray-950">
                          <span class="text-3xl font-semibold text-highlighted">{{ dailyLogStatusTotal }}</span>
                        </div>
                      </div>

                      <div class="grid flex-1 gap-3">
                        <div
                          v-for="item in dailyLogStatusCards"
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
                      to="/student/daily-log"
                      label="Ver diário de estágio"
                      trailing-icon="i-lucide-arrow-right"
                      color="primary"
                      variant="link"
                      class="mt-5 px-0"
                    />
                  </div>
              </template>

              <UPageCard
                v-else
                title="A aguardar colocação em estágio"
                description="O seu registo foi concluído com sucesso. Ainda não existe um estágio atribuído ao seu perfil. Aguarde a colocação pelo Diretor de Curso."
                icon="i-lucide-hourglass"
                variant="subtle"
                class="border-dashed"
              />
            </div>
          </template>
        </UPageCard>

        <UPageCard
          v-else
          title="Registo de estágio arquivado"
          description="O teu estágio foi concluído e encontra-se arquivado. Podes continuar a consultar o histórico e descarregar os teus documentos. Para obter documentação adicional, contacta a escola."
          icon="i-lucide-archive"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="finalPackageError"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="finalPackageError"
              />

              <div class="flex flex-wrap items-center gap-3">
                <UBadge color="neutral" variant="subtle">
                  Arquivado
                </UBadge>
                <span v-if="assignments.length > 0" class="text-sm text-toned">
                  {{ assignments.length }} estágio(s) arquivado(s)
                </span>
              </div>
            </div>
          </template>

          <template #footer>
            <UButton
              label="Descarregar pacote final"
              icon="i-lucide-download"
              :loading="finalPackageLoading"
              :disabled="!finalPackageAssignmentId"
              @click="downloadFinalPackage"
            />
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="downloadsOpen"
    title="Descarregar documentos"
    description="Documentos finais disponíveis individualmente."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="finalEvaluationError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="finalEvaluationError"
        />

        <div class="space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-default px-4 py-3">
            <div>
              <p class="font-medium text-highlighted">Avaliação Final</p>
              <p class="text-sm text-toned">
                {{ finalEvaluationAvailable ? `PDF disponível. Classificação final: ${finalEvaluation?.final_grade || '-'}` : 'Indisponível.' }}
              </p>
            </div>
            <UButton
              label="Descarregar"
              icon="i-lucide-download"
              size="sm"
              color="neutral"
              variant="outline"
              :disabled="!finalEvaluationAvailable"
              :loading="finalEvaluationLoading"
              @click="downloadFinalEvaluation"
            />
          </div>

          <div class="rounded-lg border border-default px-4 py-3">
            <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <p class="font-medium text-highlighted">Documentos validados</p>
                <p class="text-sm text-toned">{{ validatedDocuments.length }} documento(s) disponível(eis).</p>
              </div>
            </div>

            <div v-if="validatedDocuments.length === 0" class="rounded-lg border border-dashed border-default px-3 py-4 text-sm text-toned">
              Não existem documentos validados disponíveis para descarregar.
            </div>

            <div v-else class="divide-y divide-default rounded-lg border border-default">
              <div
                v-for="document in validatedDocuments"
                :key="document.id"
                class="flex flex-wrap items-center justify-between gap-3 px-3 py-3"
              >
                <div class="min-w-0">
                  <p class="font-medium text-highlighted">{{ document.name || 'Documento' }}</p>
                  <p class="text-sm text-toned">
                    {{ document.template_name || document.template_code || 'Sem modelo' }}
                  </p>
                </div>
                <UButton
                  label="Abrir"
                  icon="i-lucide-file-text"
                  size="sm"
                  color="neutral"
                  variant="outline"
                  :to="document.file || undefined"
                  target="_blank"
                  :disabled="!document.file"
                />
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>
  </UModal>
</template>
