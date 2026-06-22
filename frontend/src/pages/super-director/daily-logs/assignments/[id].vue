<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../../../stores/auth'
import {
  assignmentStatusLabel,
  fetchDirectorAssignmentOperationalDetail,
  directorDailyLogStatusColor,
  directorDailyLogStatusLabel,
  fetchDirectorExpectedDayExceptionDetail,
  directorExpectedDayExceptionReasonLabel,
  directorExpectedDayExceptionStatusColor,
  directorExpectedDayExceptionStatusLabel,
  directorExpectedDayExceptionTypeLabel,
  fetchDirectorDailyLogDetail,
  formatDirectorDate,
  formatDirectorDateTime,
  type DirectorAssignmentOperationalDetail,
  summarizeDirectorDailyLogError,
  summarizeDirectorExpectedDayExceptionError,
  summarizeDirectorScopeError,
  type DirectorDailyLogDetail,
  type DirectorExpectedDayExceptionListItem,
  type DirectorExpectedLogDay
} from '../../../../utils/director'
import {
  buildDirectorAssignmentOperationalRows,
  directorAssignmentOperationalStatusColor,
  directorAssignmentOperationalStatusLabel,
  filterDirectorAssignmentOperationalRows,
  type DirectorAssignmentOperationalFilter,
  type DirectorAssignmentOperationalRow
} from '../../../../utils/directorDailyLogAssignmentView'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const loading = ref(false)
const error = ref('')

const assignment = ref<DirectorAssignmentOperationalDetail | null>(null)
const expectedDays = ref<DirectorExpectedLogDay[]>([])

const filters = reactive({
  scope: (typeof route.query.scope === 'string' ? route.query.scope : 'all') as DirectorAssignmentOperationalFilter
})
const page = ref(1)
const pageSize = 10

const entryModalOpen = ref(false)
const entryModalLoading = ref(false)
const entryModalError = ref('')
const selectedEntryDetail = ref<DirectorDailyLogDetail | null>(null)

const exceptionModalOpen = ref(false)
const exceptionModalLoading = ref(false)
const exceptionModalError = ref('')
const selectedException = ref<DirectorExpectedDayExceptionListItem | null>(null)

const filterOptions: Array<{ label: string, value: DirectorAssignmentOperationalFilter }> = [
  { label: 'Todos', value: 'all' },
  { label: 'Pendentes validação', value: 'pending_validation' },
  { label: 'Aprovados', value: 'approved' },
  { label: 'Em falta', value: 'missing' },
  { label: 'Justificação pendente', value: 'pending_exception' },
  { label: 'Justificados', value: 'excused' },
  { label: 'Não aplicável', value: 'not_required' }
]

const assignmentId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const currentSchoolYearCode = computed(() => auth.state.contextScopeSummary?.school_year || '')
const studentName = computed(() => assignment.value?.student_full_name || assignment.value?.student_label || 'Aluno')
const companyName = computed(() => assignment.value?.company_name || assignment.value?.internship?.company_name || '—')
const internshipTitle = computed(() => assignment.value?.internship?.title || '—')
const dailyLogSummary = computed(() => assignment.value?.daily_log_summary || null)
const finalEvaluationSummary = computed(() => assignment.value?.final_evaluation_summary || null)
const finalEvaluationStatus = computed(() => String(finalEvaluationSummary.value?.status || '').trim().toLowerCase())
const isReadyForFinalEvaluation = computed(() => ['submitted_by_company', 'finalized'].includes(finalEvaluationStatus.value))

const filterTabsUi = {
  trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}

const operationalRows = computed(() => buildDirectorAssignmentOperationalRows({ expectedDays: expectedDays.value }))
const filteredRows = computed(() => filterDirectorAssignmentOperationalRows({ rows: operationalRows.value, scope: filters.scope }))
const total = computed(() => filteredRows.value.length)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const paginatedRows = computed(() => {
  const start = (page.value - 1) * pageSize
  return filteredRows.value.slice(start, start + pageSize)
})

const summaryCards = computed(() => {
  const rows = operationalRows.value
  return [
    { title: 'Pendentes validação', value: String(rows.filter(row => row.status === 'submitted').length), icon: 'i-lucide-file-clock' },
    { title: 'Dias em falta', value: String(rows.filter(row => row.status === 'missing').length), icon: 'i-lucide-calendar-x-2' },
    { title: 'Justificações pendentes', value: String(rows.filter(row => row.status === 'pending_exception').length), icon: 'i-lucide-file-warning' }
  ]
})
const hourSummaryCards = computed(() => {
  const summary = dailyLogSummary.value
  return [
    { title: 'Horas previstas', value: formatHours(summary?.total_required_hours), icon: 'i-lucide-clock' },
    { title: 'Horas submetidas', value: formatHours(summary?.submitted_hours), icon: 'i-lucide-file-clock' },
    { title: 'Horas aprovadas', value: formatHours(summary?.approved_hours), icon: 'i-lucide-circle-check-big' },
    { title: 'Horas pendentes', value: formatHours(summary?.pending_hours), icon: 'i-lucide-hourglass' },
    { title: 'Horas em falta', value: formatHours(summary?.remaining_hours), icon: 'i-lucide-calendar-x-2' },
    { title: 'Execução', value: `${Number(summary?.execution_percentage || 0)}%`, icon: 'i-lucide-gauge' }
  ]
})
const assignmentResolved = computed(() => operationalRows.value.length > 0 && summaryCards.value.every(card => card.value === '0'))
const operationalEmptyMessage = computed(() => {
  if (loading.value) return 'A carregar dias da plataforma...'
  if (filters.scope === 'pending_validation') return 'Não existem registos por validar neste acompanhamento.'
  if (filters.scope === 'approved') return 'Não existem registos aprovados para o filtro atual.'
  if (filters.scope === 'missing') return 'Não existem dias em falta neste acompanhamento.'
  if (filters.scope === 'pending_exception') return 'Não existem justificações pendentes neste acompanhamento.'
  if (filters.scope === 'excused') return 'Não existem faltas justificadas neste acompanhamento.'
  if (filters.scope === 'not_required') return 'Não existem dias marcados como não aplicáveis.'
  if (assignmentResolved.value) return 'Todos os dias deste acompanhamento estão resolvidos.'
  return 'Não existem linhas para o filtro selecionado.'
})

function formatHours(value?: number | string | null) {
  const hours = Number(value || 0)
  return `${Number.isInteger(hours) ? hours : hours.toFixed(1)} h`
}

function rowEntryStatusLabel(row: DirectorAssignmentOperationalRow) {
  return row.entry_status ? directorDailyLogStatusLabel(row.entry_status) : '—'
}

function rowEntryStatusColor(row: DirectorAssignmentOperationalRow) {
  return row.entry_status ? directorDailyLogStatusColor(row.entry_status) : 'neutral'
}

function rowClass(row: DirectorAssignmentOperationalRow) {
  if (row.status === 'pending_exception') return 'border-l-2 border-l-error bg-error/5 hover:bg-error/10'
  if (row.status === 'submitted' || row.status === 'missing') return 'border-l-2 border-l-warning bg-warning/5 hover:bg-warning/10'
  return 'border-l-2 border-l-transparent hover:bg-elevated/20'
}

function rowHasEvidence(row: DirectorAssignmentOperationalRow) {
  return Number(row.entry?.evidence_count || 0) > 0
}

function rowEvidenceIndicatorLabel(row: DirectorAssignmentOperationalRow) {
  const count = Number(row.entry?.evidence_count || 0)
  if (count <= 0) return ''
  if (count === 1) return '1 evidência'
  return `${count} evidências`
}

function rowHasExceptionAttachments(row: DirectorAssignmentOperationalRow) {
  return Boolean(row.exception?.has_attachments)
}

function rowExceptionDetailLabel(row: DirectorAssignmentOperationalRow) {
  if (!row.exception) return '—'
  const exceptionType = String(row.exception.exception_type || '').trim().toLowerCase()
  const reason = directorExpectedDayExceptionReasonLabel(row.exception.reason_code)
  if (exceptionType === 'non_required') return reason
  return `${directorExpectedDayExceptionTypeLabel(row.exception.exception_type)} · ${reason}`
}

function showExceptionBadge(row: DirectorAssignmentOperationalRow) {
  if (!row.exception) return false
  return String(row.exception.exception_type || '').trim().toLowerCase() !== 'non_required'
}

async function loadOperationalView() {
  if (!auth.state.accessToken || !assignmentId.value) return
  loading.value = true
  error.value = ''
  try {
    const detail = await fetchDirectorAssignmentOperationalDetail(auth.state.accessToken, assignmentId.value, {
      actingContext: 'super_director',
      schoolYear: currentSchoolYearCode.value || undefined
    })
    assignment.value = detail
    expectedDays.value = detail.expected_days || []
  } catch (caught) {
    assignment.value = null
    expectedDays.value = []
    error.value = summarizeDirectorScopeError(caught, 'Não foi possível carregar o acompanhamento.')
  } finally {
    loading.value = false
  }
}

async function openEntryDetail(entryId?: number | string | null) {
  if (!entryId || !auth.state.accessToken) return
  entryModalOpen.value = true
  entryModalLoading.value = true
  entryModalError.value = ''
  selectedEntryDetail.value = null
  try {
    selectedEntryDetail.value = await fetchDirectorDailyLogDetail(auth.state.accessToken, entryId, {
      actingContext: 'super_director',
      schoolYear: currentSchoolYearCode.value || undefined
    })
  } catch (caught) {
    entryModalError.value = summarizeDirectorDailyLogError(caught, 'Não foi possível carregar o registo diário.')
  } finally {
    entryModalLoading.value = false
  }
}

async function openExceptionDetail(exception?: DirectorExpectedDayExceptionListItem | null) {
  if (!exception || !auth.state.accessToken) return
  exceptionModalOpen.value = true
  exceptionModalLoading.value = true
  exceptionModalError.value = ''
  try {
    const detail = await fetchDirectorExpectedDayExceptionDetail(auth.state.accessToken, exception.id, {
      actingContext: 'super_director',
      schoolYear: currentSchoolYearCode.value || undefined
    })
    selectedException.value = detail
  } catch (caught) {
    selectedException.value = exception
    exceptionModalError.value = summarizeDirectorExpectedDayExceptionError(caught, 'Não foi possível carregar a justificação.')
  } finally {
    exceptionModalLoading.value = false
  }
}

watch(
  () => filters.scope,
  () => {
    page.value = 1
    router.replace({ query: { ...route.query, scope: filters.scope === 'all' ? undefined : filters.scope } })
  }
)

watch(totalPages, (value) => {
  if (page.value > value) page.value = value
})

onMounted(async () => {
  await loadOperationalView()
})
</script>

<template>
  <UDashboardPanel id="super-director-daily-log-assignment">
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
            <h1 class="text-xl font-semibold text-highlighted">Sumários do estágio</h1>
            <p class="text-sm text-toned">Consulta dos registos diários e avaliação final. Apenas leitura.</p>
          </div>
          <div class="flex flex-wrap gap-2">
            <UButton
              label="Voltar ao detalhe"
              color="neutral"
              variant="outline"
              icon="i-lucide-arrow-left"
              @click="router.push(`/super-director/assignments/${assignmentId}`)"
            />
            <UButton
              size="sm"
              color="neutral"
              variant="outline"
              icon="i-lucide-refresh-cw"
              @click="loadOperationalView"
            />
          </div>
        </div>

        <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
        <UAlert
          color="info"
          variant="soft"
          icon="i-lucide-eye"
          title="Modo de supervisão: consulta apenas. As validações pertencem ao Diretor de Curso."
        />

        <UPageCard title="Contexto do estágio" icon="i-lucide-briefcase-business" variant="subtle">
          <template #body>
            <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
              A carregar sumários...
            </div>

            <div v-else-if="assignment" class="space-y-4">
              <div class="grid gap-3 text-sm md:grid-cols-2 xl:grid-cols-4">
                <p><span class="font-medium text-highlighted">Aluno:</span> {{ studentName }}</p>
                <p><span class="font-medium text-highlighted">Empresa:</span> {{ companyName }}</p>
                <p><span class="font-medium text-highlighted">Estágio:</span> {{ internshipTitle }}</p>
                <p><span class="font-medium text-highlighted">Estado:</span> {{ assignmentStatusLabel(assignment.status) }}</p>
                <p><span class="font-medium text-highlighted">Início:</span> {{ formatDirectorDate(assignment.internship?.start_date) }}</p>
                <p><span class="font-medium text-highlighted">Fim:</span> {{ formatDirectorDate(assignment.internship?.end_date) }}</p>
                <p><span class="font-medium text-highlighted">Minutos aprovados:</span> {{ assignment.approved_minutes ?? 0 }}</p>
                <p><span class="font-medium text-highlighted">Minutos exigidos:</span> {{ assignment.required_minutes ?? 0 }}</p>
              </div>

              <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-6">
                <div
                  v-for="card in hourSummaryCards"
                  :key="card.title"
                  class="rounded-lg border border-default bg-elevated/30 px-4 py-3"
                >
                  <div class="flex items-start gap-3">
                    <UIcon :name="card.icon" class="mt-1 size-4 text-toned" />
                    <div class="space-y-2">
                      <p class="text-sm font-medium text-toned">{{ card.title }}</p>
                      <p class="text-2xl font-semibold text-highlighted">{{ card.value }}</p>
                    </div>
                  </div>
                </div>
              </div>

              <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
                <div
                  v-for="card in summaryCards"
                  :key="card.title"
                  class="rounded-lg border border-default bg-elevated/30 px-4 py-3"
                >
                  <div class="flex items-start gap-3">
                    <UIcon :name="card.icon" class="mt-1 size-4 text-toned" />
                    <div class="space-y-2">
                      <p class="text-sm font-medium text-toned">{{ card.title }}</p>
                      <p class="text-2xl font-semibold text-highlighted">{{ card.value }}</p>
                    </div>
                  </div>
                </div>

                <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
                  <div class="flex items-start gap-3">
                    <UIcon
                      name="i-lucide-clipboard-check"
                      class="mt-1 size-4 text-toned"
                    />
                    <div class="space-y-2">
                      <p class="text-sm font-medium text-toned">Pronto para avaliação</p>
                      <p
                        class="text-2xl font-semibold"
                        :class="isReadyForFinalEvaluation ? 'text-success' : 'text-error'"
                      >
                        {{ isReadyForFinalEvaluation ? 'Sim' : 'Não' }}
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </UPageCard>

        <UPageCard title="Dias esperados e registos" icon="i-lucide-calendar-range" variant="subtle">
          <template #body>
            <div class="space-y-4">
              <UTabs
                v-model="filters.scope"
                :items="filterOptions"
                :content="false"
                :ui="filterTabsUi"
                class="w-full"
              />

              <UAlert
                v-if="assignmentResolved && filters.scope === 'all' && !loading"
                color="success"
                variant="soft"
                icon="i-lucide-circle-check-big"
                title="Todos os dias deste estágio estão resolvidos."
              />

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[720px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Data</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Horas previstas</th>
                      <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Registo diário</th>
                      <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Justificação</th>
                      <th class="w-[160px] px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        A carregar dias da plataforma...
                      </td>
                    </tr>
                    <tr v-else-if="paginatedRows.length === 0">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        {{ operationalEmptyMessage }}
                      </td>
                    </tr>
                    <tr
                      v-for="row in paginatedRows"
                      :key="row.key"
                      :class="rowClass(row)"
                    >
                      <td class="px-4 py-3 text-toned">{{ formatDirectorDate(row.expected_date) }}</td>
                      <td class="px-4 py-3 text-toned">{{ row.expected_hours ?? '—' }}</td>
                      <td class="px-4 py-3">
                        <UBadge :color="directorAssignmentOperationalStatusColor(row.status)" variant="subtle">
                          {{ directorAssignmentOperationalStatusLabel(row.status) }}
                        </UBadge>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="space-y-1">
                          <UBadge :color="rowEntryStatusColor(row)" variant="subtle">
                            {{ rowEntryStatusLabel(row) }}
                          </UBadge>
                          <div
                            v-if="rowHasEvidence(row)"
                            class="inline-flex items-center gap-1 text-xs text-toned"
                          >
                            <UIcon name="i-lucide-paperclip" class="size-3.5" />
                            <span>{{ rowEvidenceIndicatorLabel(row) }}</span>
                          </div>
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div v-if="row.exception" class="space-y-1">
                          <UBadge
                            v-if="showExceptionBadge(row)"
                            :color="directorExpectedDayExceptionStatusColor(row.exception.status)"
                            variant="soft"
                          >
                            {{ directorExpectedDayExceptionStatusLabel(row.exception.status, row.exception.exception_type) }}
                          </UBadge>
                          <div class="text-xs">
                            <TableText :value="rowExceptionDetailLabel(row)" />
                          </div>
                          <div
                            v-if="rowHasExceptionAttachments(row)"
                            class="inline-flex items-center gap-1 text-xs text-toned"
                          >
                            <UIcon name="i-lucide-paperclip" class="size-3.5" />
                            <span>Com anexos</span>
                          </div>
                        </div>
                        <span v-else>—</span>
                      </td>
                      <td class="px-4 py-3">
                        <div class="flex flex-nowrap items-center gap-2">
                          <TableActionButton
                            v-if="row.entry_id"
                            label="Ver registo"
                            icon="i-lucide-eye"
                            @click="openEntryDetail(row.entry_id)"
                          />
                          <TableActionButton
                            v-if="row.exception"
                            label="Ver justificação"
                            icon="i-lucide-alert-triangle"
                            color="neutral"
                            variant="outline"
                            @click="openExceptionDetail(row.exception)"
                          />
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex items-center justify-between text-sm text-toned">
                <span>{{ total }} registo(s)</span>
                <UPagination
                  :page="page"
                  :items-per-page="pageSize"
                  :total="total"
                  :sibling-count="1"
                  show-edges
                  @update:page="page = Math.min($event, totalPages)"
                />
              </div>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="entryModalOpen"
    title="Ver registo diário"
    description="Consulta do registo diário submetido pelo aluno."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert v-if="entryModalError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="entryModalError" />

        <div v-if="entryModalLoading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
          A carregar registo...
        </div>

        <template v-else-if="selectedEntryDetail">
          <UPageCard title="Contexto" icon="i-lucide-briefcase-business" variant="outline">
            <template #body>
              <div class="grid gap-2 text-sm md:grid-cols-2">
                <p><span class="font-medium text-highlighted">Aluno:</span> {{ selectedEntryDetail.student?.full_name || '—' }}</p>
                <p><span class="font-medium text-highlighted">Empresa:</span> {{ selectedEntryDetail.assignment?.company_name || '—' }}</p>
                <p><span class="font-medium text-highlighted">Data:</span> {{ formatDirectorDate(selectedEntryDetail.entry_date) }}</p>
                <p><span class="font-medium text-highlighted">Horas:</span> {{ selectedEntryDetail.hours ?? 0 }} h</p>
                <p><span class="font-medium text-highlighted">Estado:</span> {{ directorDailyLogStatusLabel(selectedEntryDetail.status) }}</p>
                <p><span class="font-medium text-highlighted">Submetido:</span> {{ formatDirectorDateTime(selectedEntryDetail.submitted_at) }}</p>
              </div>
            </template>
          </UPageCard>

          <UPageCard title="Conteúdo do registo" icon="i-lucide-file-text" variant="outline">
            <template #body>
              <div class="space-y-3 text-sm text-toned">
                <div>
                  <p class="mb-1 font-medium text-highlighted">Atividades</p>
                  <p>{{ selectedEntryDetail.activities_summary || '—' }}</p>
                </div>
                <div>
                  <p class="mb-1 font-medium text-highlighted">Observações do aluno</p>
                  <p>{{ selectedEntryDetail.observations_by_student || '—' }}</p>
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard title="Evidências" icon="i-lucide-paperclip" variant="outline">
            <template #body>
              <div v-if="(selectedEntryDetail.evidences || []).length === 0" class="text-sm text-toned">
                Sem evidências associadas.
              </div>
              <div v-else class="space-y-3">
                <div
                  v-for="evidence in selectedEntryDetail.evidences"
                  :key="evidence.id"
                  class="flex items-center justify-between rounded-lg border border-default px-3 py-2 text-sm"
                >
                  <span class="text-toned">{{ evidence.file_name || `Evidência #${evidence.id}` }}</span>
                  <UButton
                    v-if="evidence.file_url"
                    label="Abrir"
                    size="xs"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-external-link"
                    :to="evidence.file_url"
                    target="_blank"
                  />
                </div>
              </div>
            </template>
          </UPageCard>
        </template>
      </div>
    </template>
    <template #footer>
      <div class="flex justify-end">
        <UButton label="Fechar" color="neutral" variant="outline" @click="entryModalOpen = false" />
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="exceptionModalOpen"
    title="Ver justificação"
    description="Consulta da justificação de ausência ou dia não aplicável."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert v-if="exceptionModalError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="exceptionModalError" />

        <div v-if="exceptionModalLoading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
          A carregar justificação...
        </div>

        <template v-else-if="selectedException">
          <div class="grid gap-2 text-sm md:grid-cols-2">
            <p><span class="font-medium text-highlighted">Data:</span> {{ formatDirectorDate(selectedException.expected_day?.date) }}</p>
            <p><span class="font-medium text-highlighted">Tipo:</span> {{ directorExpectedDayExceptionTypeLabel(selectedException.exception_type) }}</p>
            <p><span class="font-medium text-highlighted">Motivo:</span> {{ directorExpectedDayExceptionReasonLabel(selectedException.reason_code) }}</p>
            <p>
              <span class="font-medium text-highlighted">Estado:</span>
              <UBadge :color="directorExpectedDayExceptionStatusColor(selectedException.status)" variant="subtle">
                {{ directorExpectedDayExceptionStatusLabel(selectedException.status, selectedException.exception_type) }}
              </UBadge>
            </p>
            <p v-if="selectedException.student_note"><span class="font-medium text-highlighted">Nota do aluno:</span> {{ selectedException.student_note }}</p>
            <p v-if="selectedException.director_decision_note"><span class="font-medium text-highlighted">Nota do diretor:</span> {{ selectedException.director_decision_note }}</p>
          </div>
        </template>
      </div>
    </template>
    <template #footer>
      <div class="flex justify-end">
        <UButton label="Fechar" color="neutral" variant="outline" @click="exceptionModalOpen = false" />
      </div>
    </template>
  </UModal>
</template>
