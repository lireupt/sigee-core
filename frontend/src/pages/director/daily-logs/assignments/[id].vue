<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSystemDialog } from '../../../../composables/useSystemDialog'
import { useAuthStore } from '../../../../stores/auth'
import {
 assignmentStatusLabel,
 bulkReviewDirectorDailyLogEntries,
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
 reviewDirectorDailyLogEntry,
 reopenDirectorDailyLogEntry,
 reviewDirectorExpectedDayException,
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
const { confirmAction } = useSystemDialog()

const loading = ref(false)
const error = ref('')
const success = ref('')

const assignment = ref<DirectorAssignmentOperationalDetail | null>(null)
const expectedDays = ref<DirectorExpectedLogDay[]>([])

const filters = reactive({
 scope: (typeof route.query.scope === 'string' ? route.query.scope : 'all') as DirectorAssignmentOperationalFilter
})
const page = ref(1)
const pageSize = 10
const selectedEntryIds = ref<string[]>([])
const bulkActing = ref(false)

const entryModalOpen = ref(false)
const entryModalLoading = ref(false)
const entryModalSubmitting = ref(false)
const entryModalError = ref('')
const entryReviewFeedback = ref('')
const selectedEntryDetail = ref<DirectorDailyLogDetail | null>(null)
const entryReopenFormOpen = ref(false)
const entryReopenReason = ref('')

const exceptionModalOpen = ref(false)
const exceptionModalLoading = ref(false)
const exceptionModalSubmitting = ref(false)
const exceptionModalError = ref('')
const exceptionDecisionNote = ref('')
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
const actingContext = computed(() => auth.state.selectedContext || 'director')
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

const operationalRows = computed(() => buildDirectorAssignmentOperationalRows({
 expectedDays: expectedDays.value
}))

const filteredRows = computed(() => filterDirectorAssignmentOperationalRows({
 rows: operationalRows.value,
 scope: filters.scope
}))
const total = computed(() => filteredRows.value.length)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const paginatedRows = computed(() => {
 const start = (page.value - 1) * pageSize
 return filteredRows.value.slice(start, start + pageSize)
})
const selectableVisibleRows = computed(() => paginatedRows.value.filter(row => isBulkSelectable(row)))
const selectedVisibleCount = computed(() => selectableVisibleRows.value.filter(row => isRowSelected(row)).length)
const hasSelectedEntries = computed(() => selectedEntryIds.value.length > 0)
const allVisibleSelectableChecked = computed(() => {
 if (selectableVisibleRows.value.length === 0) return false
 return selectedVisibleCount.value === selectableVisibleRows.value.length
})

const summaryCards = computed(() => {
 const rows = operationalRows.value
 return [
 {
 title: 'Pendentes validação',
 value: String(rows.filter(row => row.status === 'submitted').length),
 icon: 'i-lucide-file-clock'
 },
 {
 title: 'Dias em falta',
 value: String(rows.filter(row => row.status === 'missing').length),
 icon: 'i-lucide-calendar-x-2'
 },
 {
 title: 'Justificações pendentes',
 value: String(rows.filter(row => row.status === 'pending_exception').length),
 icon: 'i-lucide-file-warning'
 }
 ]
})
const hourSummaryCards = computed(() => {
 const summary = dailyLogSummary.value
 return [
 {
 title: 'Horas previstas',
 value: formatHours(summary?.total_required_hours),
 icon: 'i-lucide-clock'
 },
 {
 title: 'Horas submetidas',
 value: formatHours(summary?.submitted_hours),
 icon: 'i-lucide-file-clock'
 },
 {
 title: 'Horas aprovadas',
 value: formatHours(summary?.approved_hours),
 icon: 'i-lucide-circle-check-big'
 },
 {
 title: 'Horas pendentes',
 value: formatHours(summary?.pending_hours),
 icon: 'i-lucide-hourglass'
 },
 {
 title: 'Horas em falta',
 value: formatHours(summary?.remaining_hours),
 icon: 'i-lucide-calendar-x-2'
 },
 {
 title: 'Execução',
 value: `${Number(summary?.execution_percentage || 0)}%`,
 icon: 'i-lucide-gauge'
 }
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

const canReviewSelectedEntry = computed(() => String(selectedEntryDetail.value?.status || '').trim().toLowerCase() === 'submitted')
const canReopenSelectedEntry = computed(() => String(selectedEntryDetail.value?.status || '').trim().toLowerCase() === 'approved')
const canReviewSelectedException = computed(() => String(selectedException.value?.status || '').trim().toLowerCase() === 'pending')

function openAssignmentAdminDetail() {
 if (!assignmentId.value) return
 void router.push(`/director/assignments/${assignmentId.value}`)
}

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

function normalizeEntryId(value?: number | string | null) {
 return value === null || value === undefined ? '' : String(value)
}

function isBulkSelectable(row: DirectorAssignmentOperationalRow) {
 return row.status === 'submitted' && Boolean(row.entry_id)
}

function isRowSelected(row: DirectorAssignmentOperationalRow) {
 const entryId = normalizeEntryId(row.entry_id)
 return entryId ? selectedEntryIds.value.includes(entryId) : false
}

function toggleRowSelection(row: DirectorAssignmentOperationalRow) {
 if (!isBulkSelectable(row)) return
 const entryId = normalizeEntryId(row.entry_id)
 if (!entryId) return
 if (selectedEntryIds.value.includes(entryId)) {
 selectedEntryIds.value = selectedEntryIds.value.filter(id => id !== entryId)
 return
 }
 selectedEntryIds.value = [...selectedEntryIds.value, entryId]
}

function toggleSelectAllVisible() {
 const visibleIds = selectableVisibleRows.value
.map(row => normalizeEntryId(row.entry_id))
.filter(Boolean)

 if (!visibleIds.length) return

 if (allVisibleSelectableChecked.value) {
 selectedEntryIds.value = selectedEntryIds.value.filter(id => !visibleIds.includes(id))
 return
 }

 selectedEntryIds.value = Array.from(new Set([...selectedEntryIds.value,...visibleIds]))
}

function clearSelection() {
 selectedEntryIds.value = []
}

function rowEntryActionLabel(row: DirectorAssignmentOperationalRow) {
 if (!row.entry_id) return ''
 return row.status === 'submitted' ? 'Rever registo' : 'Ver registo'
}

function rowHasEvidence(row: DirectorAssignmentOperationalRow) {
 return Number(row.entry?.evidence_count || 0) > 0
}

function rowEvidenceCount(row: DirectorAssignmentOperationalRow) {
 return Number(row.entry?.evidence_count || 0)
}

function rowEvidenceIndicatorLabel(row: DirectorAssignmentOperationalRow) {
 const count = rowEvidenceCount(row)
 if (count <= 0) return ''
 if (count === 1) return '1 evidência'
 return `${count} evidências`
}

function rowHasExceptionAttachments(row: DirectorAssignmentOperationalRow) {
 return Boolean(row.exception?.has_attachments)
}

function rowExceptionAttachmentIndicatorLabel(row: DirectorAssignmentOperationalRow) {
 if (!rowHasExceptionAttachments(row)) return ''
 return 'Com anexos'
}

function rowExceptionActionLabel(row: DirectorAssignmentOperationalRow) {
 if (!row.exception) return ''
 return row.status === 'pending_exception' ? 'Rever justificação' : 'Ver justificação'
}

function rowExceptionDetailLabel(row: DirectorAssignmentOperationalRow) {
 if (!row.exception) return '—'

 const exceptionType = String(row.exception.exception_type || '').trim().toLowerCase()
 const reason = directorExpectedDayExceptionReasonLabel(row.exception.reason_code)

 if (exceptionType === 'non_required') {
 return reason
 }

 return `${directorExpectedDayExceptionTypeLabel(row.exception.exception_type)} · ${reason}`
}

function showExceptionBadge(row: DirectorAssignmentOperationalRow) {
 if (!row.exception) return false
 const exceptionType = String(row.exception.exception_type || '').trim().toLowerCase()
 return exceptionType !== 'non_required'
}

async function loadOperationalView() {
 if (!auth.state.accessToken || !assignmentId.value) return

 loading.value = true
 error.value = ''

 try {
 const detail = await fetchDirectorAssignmentOperationalDetail(auth.state.accessToken, assignmentId.value, {
 actingContext: actingContext.value,
 schoolYear: currentSchoolYearCode.value || undefined
 })

 assignment.value = detail
 expectedDays.value = detail.expected_days || []
 const availableEntryIds = new Set(
 (detail.expected_days || [])
.map(day => normalizeEntryId(day.entry?.id ?? day.entry_id))
.filter(Boolean)
 )
 selectedEntryIds.value = selectedEntryIds.value.filter(id => availableEntryIds.has(id))
 } catch (caught) {
 assignment.value = null
 expectedDays.value = []
 error.value = summarizeDirectorScopeError(caught, 'Não foi possível carregar o acompanhamento.')
 } finally {
 loading.value = false
 }
}

async function openEntryReview(entryId?: number | string | null) {
 if (!entryId || !auth.state.accessToken) return

 entryModalOpen.value = true
 entryModalLoading.value = true
 entryModalError.value = ''
 selectedEntryDetail.value = null
 entryReviewFeedback.value = ''
 entryReopenFormOpen.value = false
 entryReopenReason.value = ''

 try {
 const detail = await fetchDirectorDailyLogDetail(auth.state.accessToken, entryId, {
 actingContext: actingContext.value,
 schoolYear: currentSchoolYearCode.value || undefined
 })
 selectedEntryDetail.value = detail
 entryReviewFeedback.value = detail.director_feedback || ''
 } catch (caught) {
 entryModalError.value = summarizeDirectorDailyLogError(caught, 'Não foi possível carregar o registo diário.')
 } finally {
 entryModalLoading.value = false
 }
}

async function submitEntryReview(decision: 'approved' | 'needs_changes') {
 if (!auth.state.accessToken || !selectedEntryDetail.value?.id) return

 entryModalSubmitting.value = true
 entryModalError.value = ''
 success.value = ''

 try {
 await reviewDirectorDailyLogEntry(auth.state.accessToken, selectedEntryDetail.value.id, {
 decision,
 director_feedback: entryReviewFeedback.value
 }, {
 actingContext: actingContext.value,
 schoolYear: currentSchoolYearCode.value || undefined
 })
 entryModalOpen.value = false
 success.value = decision === 'approved'
 ? 'Registo diário aprovado com sucesso.'
 : 'Pedido de alterações enviado com sucesso.'
 await loadOperationalView()
 } catch (caught) {
 entryModalError.value = summarizeDirectorDailyLogError(caught, 'Não foi possível rever o registo diário.')
 } finally {
 entryModalSubmitting.value = false
 }
}

async function submitEntryReopen() {
 if (!auth.state.accessToken || !selectedEntryDetail.value?.id) return

 const reason = entryReopenReason.value.trim()
 if (!reason) {
 entryModalError.value = 'O motivo da reabertura é obrigatório.'
 return
 }

 entryModalSubmitting.value = true
 entryModalError.value = ''
 success.value = ''

 try {
 await reopenDirectorDailyLogEntry(auth.state.accessToken, selectedEntryDetail.value.id, {
 reason
 }, {
 actingContext: actingContext.value,
 schoolYear: currentSchoolYearCode.value || undefined
 })
 entryModalOpen.value = false
 success.value = 'Registo reaberto com sucesso. O dia deixou de contar como cumprido e voltou a pendente de revisão.'
 await loadOperationalView()
 } catch (caught) {
 entryModalError.value = summarizeDirectorDailyLogError(caught, 'Não foi possível reabrir o registo diário.')
 } finally {
 entryModalSubmitting.value = false
 }
}

async function bulkApproveSelected() {
 if (!auth.state.accessToken || selectedEntryIds.value.length === 0) return

 const selectedCount = selectedEntryIds.value.length
 const confirmed = await confirmAction({
 title: 'Aprovar registos selecionados?',
 description: `Vai aprovar ${selectedCount} registo(s) diário(s) selecionado(s). Deseja continuar?`,
 confirmLabel: 'Aprovar selecionados',
 color: 'success',
 icon: 'i-lucide-circle-check'
 })
 if (!confirmed) return

 bulkActing.value = true
 error.value = ''
 success.value = ''

 try {
 await bulkReviewDirectorDailyLogEntries(auth.state.accessToken, {
 entry_ids: selectedEntryIds.value,
 decision: 'approved'
 }, {
 actingContext: actingContext.value,
 schoolYear: currentSchoolYearCode.value || undefined
 })
 clearSelection()
 success.value = 'Registos selecionados aprovados com sucesso.'
 await loadOperationalView()
 } catch (caught) {
 error.value = summarizeDirectorDailyLogError(caught, 'Não foi possível aprovar os registos selecionados.')
 } finally {
 bulkActing.value = false
 }
}

async function openExceptionReview(exception?: DirectorExpectedDayExceptionListItem | null) {
 if (!exception || !auth.state.accessToken) return
 exceptionModalOpen.value = true
 exceptionModalLoading.value = true
 exceptionModalError.value = ''

 try {
 const detail = await fetchDirectorExpectedDayExceptionDetail(auth.state.accessToken, exception.id, {
 actingContext: actingContext.value,
 schoolYear: currentSchoolYearCode.value || undefined
 })
 selectedException.value = detail
 exceptionDecisionNote.value = detail.director_decision_note || ''
 } catch (caught) {
 selectedException.value = exception
 exceptionDecisionNote.value = exception.director_decision_note || ''
 exceptionModalError.value = summarizeDirectorExpectedDayExceptionError(caught, 'Não foi possível carregar a justificação.')
 } finally {
 exceptionModalLoading.value = false
 }
}

async function submitExceptionReview(decision: 'approved' | 'rejected') {
 if (!auth.state.accessToken || !selectedException.value?.id) return

 exceptionModalSubmitting.value = true
 exceptionModalError.value = ''
 success.value = ''

 try {
 await reviewDirectorExpectedDayException(auth.state.accessToken, selectedException.value.id, {
 decision,
 director_decision_note: exceptionDecisionNote.value
 }, {
 actingContext: actingContext.value,
 schoolYear: currentSchoolYearCode.value || undefined
 })
 exceptionModalOpen.value = false
 success.value = decision === 'approved'
 ? 'Justificação aprovada com sucesso.'
 : 'Justificação rejeitada com sucesso.'
 await loadOperationalView()
 } catch (caught) {
 exceptionModalError.value = summarizeDirectorExpectedDayExceptionError(caught, 'Não foi possível rever a justificação.')
 } finally {
 exceptionModalSubmitting.value = false
 }
}

watch(
 () => filters.scope,
 () => {
 page.value = 1
 router.replace({
 query: {
...route.query,
 scope: filters.scope === 'all' ? undefined : filters.scope
 }
 })
 }
)

watch(totalPages, (value) => {
 if (page.value > value) {
 page.value = value
 }
})

onMounted(async () => {
 await loadOperationalView()
})
</script>

<template>
 <UDashboardPanel id="director-daily-log-assignment-operational">
 <template #header>
 <UDashboardNavbar title="Direção de curso">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">Acompanhamento </h1>
 <p class="text-sm text-toned">Vista diária por estágio para validar registos e decidir justificações.</p>
 </div>

 <div class="flex flex-wrap gap-2">
 <UButton
 label="Voltar à lista"
 color="neutral"
 variant="outline"
 icon="i-lucide-arrow-left"
 @click="router.push('/director/daily-logs')"
 />
 <UButton
 label="Abrir detalhe administrativo"
 color="neutral"
 variant="outline"
 @click="openAssignmentAdminDetail"
 />
 </div>
 </div>

 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <UPageCard title="Contexto do estágio" icon="i-lucide-briefcase-business" variant="subtle">
 <template #body>
 <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
 A carregar acompanhamento...
 </div>

 <div v-else-if="assignment" class="space-y-4">
 <div class="grid gap-3 text-sm md:grid-cols-2 xl:grid-cols-4">
 <p><span class="font-medium text-highlighted">Aluno:</span> {{ studentName }}</p>
 <p><span class="font-medium text-highlighted">Empresa:</span> {{ companyName }}</p>
 <p><span class="font-medium text-highlighted">Estágio:</span> {{ internshipTitle }}</p>
 <p><span class="font-medium text-highlighted">Estado do estágio:</span> {{ assignmentStatusLabel(assignment.status) }}</p>
 <p><span class="font-medium text-highlighted">Início real:</span> {{ formatDirectorDate(assignment.internship_summary?.start_date || assignment.internship?.start_date) }}</p>
 <p>
 <span class="font-medium text-highlighted">Fim previsto:</span>
 {{ formatDirectorDate(assignment.internship_summary?.expected_end_date || assignment.internship_summary?.end_date || assignment.internship?.end_date) }}
 </p>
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
 <div
 v-if="hasSelectedEntries"
 class="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/20 bg-primary/5 px-4 py-3"
 >
 <p class="text-sm text-toned">
 {{ selectedEntryIds.length }} registo(s) selecionado(s).
 </p>
 <div class="flex flex-wrap gap-2">
 <UButton
 label="Aprovar selecionados"
 size="sm"
 :loading="bulkActing"
 @click="bulkApproveSelected"
 />
 <UButton
 label="Limpar seleção"
 size="sm"
 color="neutral"
 variant="outline"
 :disabled="bulkActing"
 @click="clearSelection"
 />
 </div>
 </div>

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
 <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">
 <input
 type="checkbox"
 :checked="allVisibleSelectableChecked"
 :disabled="selectableVisibleRows.length === 0"
 @change="toggleSelectAllVisible"
 >
 </th>
 <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Data</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Horas previstas</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Registo diário</th>
 <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Justificação</th>
 <th class="w-[180px] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="7" class="px-4 py-6 text-center text-toned">
 A carregar dias da plataforma...
 </td>
 </tr>
 <tr v-else-if="paginatedRows.length === 0">
 <td colspan="7" class="px-4 py-6 text-center text-toned">
 {{ operationalEmptyMessage }}
 </td>
 </tr>
 <tr
 v-for="row in paginatedRows"
 :key="row.key"
 :class="rowClass(row)"
 >
 <td class="px-4 py-3 text-toned">
 <input
 type="checkbox"
 :checked="isRowSelected(row)"
 :disabled="!isBulkSelectable(row)"
 @change="toggleRowSelection(row)"
 >
 </td>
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
 <span>{{ rowExceptionAttachmentIndicatorLabel(row) }}</span>
 </div>
 </div>
 <span v-else>—</span>
 </td>
 <td class="px-4 py-3">
 <div class="flex flex-nowrap items-center gap-2">
 <TableActionButton
 v-if="row.entry_id"
 :label="rowEntryActionLabel(row)"
 icon="i-lucide-clipboard-check"
 @click="openEntryReview(row.entry_id)"
 />
 <TableActionButton
 v-if="row.exception"
 :label="rowExceptionActionLabel(row)"
 icon="i-lucide-alert-triangle"
 :color="row.status === 'pending_exception' ? 'warning' : 'neutral'"
 :variant="row.status === 'pending_exception' ? 'soft' : 'outline'"
 @click="openExceptionReview(row.exception)"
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
 :title="canReviewSelectedEntry ? 'Rever registo diário' : (canReopenSelectedEntry ? 'Registo diário validado' : 'Ver registo diário')"
 :description="canReviewSelectedEntry ? 'Validação do registo submetido pelo aluno.' : (canReopenSelectedEntry ? 'Pode reabrir este dia validado mediante motivo.' : 'Consulta do registo diário já decidido.')"
 :ui="{ content: 'sm:max-w-4xl' }"
 >
 <template #body>
 <div class="space-y-5">
 <UAlert v-if="entryModalError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="entryModalError" />

 <div v-if="entryModalLoading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
 A carregar registo...
 </div>

 <template v-else-if="selectedEntryDetail">
 <section class="rounded-xl border border-default p-4">
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-briefcase-business" class="size-5 text-primary" />
 <h3 class="text-base font-semibold text-highlighted">Contexto do registo</h3>
 </div>
 <div class="grid gap-3 text-sm md:grid-cols-2 lg:grid-cols-4">
 <div class="space-y-1">
 <p class="text-xs font-medium uppercase text-muted">Aluno</p>
 <p class="font-medium text-highlighted">{{ selectedEntryDetail.student?.full_name || '—' }}</p>
 </div>
 <div class="space-y-1">
 <p class="text-xs font-medium uppercase text-muted">Horas</p>
 <p class="font-medium text-highlighted">{{ selectedEntryDetail.hours ?? 0 }} h</p>
 </div>
 <div class="space-y-1">
 <p class="text-xs font-medium uppercase text-muted">Submetido</p>
 <p class="font-medium text-highlighted">{{ formatDirectorDateTime(selectedEntryDetail.submitted_at) }}</p>
 </div>
 <div class="space-y-1">
 <p class="text-xs font-medium uppercase text-muted">Estado</p>
 <p class="font-medium text-highlighted">{{ directorDailyLogStatusLabel(selectedEntryDetail.status) }}</p>
 </div>
 </div>
 </section>

 <section class="rounded-xl border border-default p-4">
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-file-text" class="size-5 text-primary" />
 <h3 class="text-base font-semibold text-highlighted">Conteúdo do registo</h3>
 </div>
 <div class="space-y-3 text-sm text-toned">
 <div>
 <p class="mb-1 font-medium text-highlighted">Atividades</p>
 <p class="whitespace-pre-wrap">{{ selectedEntryDetail.activities_summary || '—' }}</p>
 </div>
 <div>
 <p class="mb-1 font-medium text-highlighted">Observações do aluno</p>
 <p class="whitespace-pre-wrap">{{ selectedEntryDetail.observations_by_student || '—' }}</p>
 </div>
 </div>
 </section>

 <div class="grid gap-4 lg:grid-cols-2">
 <section class="rounded-xl border border-default p-4">
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-paperclip" class="size-5 text-primary" />
 <h3 class="text-base font-semibold text-highlighted">Evidências</h3>
 </div>
 <div v-if="(selectedEntryDetail.evidences || []).length === 0" class="text-sm text-toned">
 Sem evidências associadas.
 </div>
 <div v-else class="space-y-3">
 <div
 v-for="evidence in selectedEntryDetail.evidences || []"
 :key="evidence.id"
 class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-default px-3 py-2 text-sm"
 >
 <div class="space-y-1">
 <p class="font-medium text-highlighted">{{ evidence.file_name || 'Ficheiro' }}</p>
 <p class="text-toned">{{ evidence.created_at ? formatDirectorDateTime(evidence.created_at) : '—' }}</p>
 </div>
 <div class="flex gap-2">
 <UButton
 v-if="evidence.file_url"
 label="Abrir"
 size="sm"
 color="neutral"
 variant="outline"
 :to="evidence.file_url"
 target="_blank"
 />
 <UButton
 v-if="evidence.file_url"
 label="Transferir"
 size="sm"
 :to="evidence.file_url"
 target="_blank"
 />
 </div>
 </div>
 </div>
 </section>

 <section class="rounded-xl border border-default p-4">
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-user-check" class="size-5 text-primary" />
 <h3 class="text-base font-semibold text-highlighted">Presença confirmada pela empresa/tutor</h3>
 </div>
 <div class="space-y-1 text-sm">
 <p>
 <span class="font-medium text-highlighted">Estado:</span>
 <UBadge
 :color="selectedEntryDetail.attendance_status === 'present' ? 'success' : selectedEntryDetail.attendance_status === 'absent' ? 'error' : 'neutral'"
 variant="subtle"
 class="ml-1"
 >
 {{ selectedEntryDetail.attendance_status === 'present' ? 'Presente' : selectedEntryDetail.attendance_status === 'absent' ? 'Ausente' : 'Por confirmar' }}
 </UBadge>
 </p>
 <p v-if="selectedEntryDetail.attendance_confirmed_by">
 <span class="font-medium text-highlighted">Confirmado por:</span>
 {{ selectedEntryDetail.attendance_confirmed_by.full_name }}
 <span v-if="selectedEntryDetail.attendance_confirmed_at" class="text-muted">({{ formatDirectorDateTime(selectedEntryDetail.attendance_confirmed_at) }})</span>
 </p>
 <p v-if="selectedEntryDetail.attendance_note" class="text-toned">
 <span class="font-medium text-highlighted">Observação:</span> {{ selectedEntryDetail.attendance_note }}
 </p>
 </div>
 </section>
 </div>

 <section
 v-if="selectedEntryDetail.reopen_history && selectedEntryDetail.reopen_history.length"
 class="rounded-xl border border-default p-4"
 >
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-history" class="size-5 text-primary" />
 <h3 class="text-base font-semibold text-highlighted">Histórico de reaberturas</h3>
 </div>
 <ul class="space-y-2 text-sm">
 <li
 v-for="item in selectedEntryDetail.reopen_history"
 :key="item.id"
 class="rounded-lg border border-default px-3 py-2"
 >
 <p class="text-toned">
 <span class="font-medium text-highlighted">{{ item.reopened_by?.full_name || 'Diretor' }}</span>
 <span class="text-muted">· {{ formatDirectorDateTime(item.created_at) }}</span>
 </p>
 <p class="text-toned">{{ item.reason }}</p>
 <p v-if="item.divergence_origin" class="text-xs text-muted">Origem: {{ item.divergence_origin }}</p>
 </li>
 </ul>
 </section>

 <UFormField label="Feedback do diretor">
 <UTextarea
 v-model="entryReviewFeedback"
 :rows="4"
 placeholder="Indique observações para o aluno"
 :disabled="!canReviewSelectedEntry"
 :ui="!canReviewSelectedEntry ? {
 base: 'cursor-not-allowed opacity-75'
 } : undefined"
 />
 </UFormField>

 <p v-if="!canReviewSelectedEntry && !canReopenSelectedEntry" class="text-sm text-toned">
 Este registo já foi decidido e está disponível apenas para consulta.
 </p>

 <div v-if="canReviewSelectedEntry" class="flex flex-wrap justify-end gap-3">
 <UButton
 label="Pedir alterações"
 color="warning"
 variant="soft"
 :loading="entryModalSubmitting"
 @click="submitEntryReview('needs_changes')"
 />
 <UButton
 label="Aprovar registo"
 :loading="entryModalSubmitting"
 @click="submitEntryReview('approved')"
 />
 </div>

 <template v-else-if="canReopenSelectedEntry">
 <div v-if="!entryReopenFormOpen" class="flex flex-wrap justify-end gap-3">
 <UButton
 label="Reabrir registo"
 color="warning"
 icon="i-lucide-lock-open"
 :loading="entryModalSubmitting"
 @click="entryReopenFormOpen = true"
 />
 </div>
 <div v-else class="space-y-3 rounded-lg border border-warning/30 bg-warning/5 p-4">
 <UAlert
 color="warning"
 variant="soft"
 icon="i-lucide-lock-open"
 title="Reabrir registo diário?"
 :description="`O aluno será notificado e poderá corrigir o registo de ${formatDirectorDate(selectedEntryDetail.entry_date)}.`"
 />
 <UFormField label="Motivo da reabertura" required>
 <UTextarea
 v-model="entryReopenReason"
 :rows="3"
 placeholder="Indique o motivo da reabertura (ex.: o registo não está bem preenchido)"
 :disabled="entryModalSubmitting"
 />
 </UFormField>
 <div class="flex flex-wrap justify-end gap-3">
 <UButton
 label="Cancelar"
 color="neutral"
 variant="outline"
 :disabled="entryModalSubmitting"
 @click="entryReopenFormOpen = false; entryReopenReason = ''; entryModalError = ''"
 />
 <UButton
 label="Confirmar reabertura"
 color="warning"
 icon="i-lucide-lock-open"
 :loading="entryModalSubmitting"
 @click="submitEntryReopen"
 />
 </div>
 </div>
 </template>
 </template>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="exceptionModalOpen"
 :title="canReviewSelectedException ? 'Rever justificação' : 'Ver justificação'"
 :description="canReviewSelectedException ? 'Decisão sobre a exceção submetida para este dia esperado.' : 'Consulta da justificação já decidida.'"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert v-if="exceptionModalError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="exceptionModalError" />

 <div v-if="exceptionModalLoading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
 A carregar justificação...
 </div>

 <template v-if="selectedException">
 <UPageCard title="Contexto" icon="i-lucide-file-warning" variant="outline">
 <template #body>
 <div class="grid gap-2 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Data:</span> {{ formatDirectorDate(selectedException.expected_day?.date) }}</p>
 <p><span class="font-medium text-highlighted">Estado:</span> {{ directorExpectedDayExceptionStatusLabel(selectedException.status, selectedException.exception_type) }}</p>
 <p><span class="font-medium text-highlighted">Tipo:</span> {{ directorExpectedDayExceptionTypeLabel(selectedException.exception_type) }}</p>
 <p><span class="font-medium text-highlighted">Motivo:</span> {{ directorExpectedDayExceptionReasonLabel(selectedException.reason_code) }}</p>
 <p><span class="font-medium text-highlighted">Submetido:</span> {{ formatDirectorDateTime(selectedException.submitted_at) }}</p>
 <p><span class="font-medium text-highlighted">Anexos:</span> {{ selectedException.has_attachments ? 'Com anexo' : 'Sem anexos' }}</p>
 </div>
 </template>
 </UPageCard>

 <UPageCard title="Justificação do aluno" icon="i-lucide-message-square-text" variant="outline">
 <template #body>
 <p class="text-sm text-toned">{{ selectedException.student_note || '—' }}</p>
 </template>
 </UPageCard>

 <UPageCard title="Anexos" icon="i-lucide-paperclip" variant="outline">
 <template #body>
 <div v-if="(selectedException.attachments || []).length === 0" class="text-sm text-toned">
 Sem anexos associados.
 </div>
 <div v-else class="space-y-3">
 <div
 v-for="attachment in selectedException.attachments || []"
 :key="attachment.id"
 class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-default px-3 py-2 text-sm"
 >
 <div class="space-y-1">
 <p class="font-medium text-highlighted">{{ attachment.file_name || 'Ficheiro' }}</p>
 <p class="text-toned">{{ attachment.created_at ? formatDirectorDateTime(attachment.created_at) : '—' }}</p>
 </div>
 <div class="flex gap-2">
 <UButton
 v-if="attachment.file"
 label="Abrir"
 size="sm"
 color="neutral"
 variant="outline"
 :to="attachment.file"
 target="_blank"
 />
 <UButton
 v-if="attachment.file"
 label="Transferir"
 size="sm"
 :to="attachment.file"
 target="_blank"
 />
 </div>
 </div>
 </div>
 </template>
 </UPageCard>

 <UFormField label="Nota da decisão">
 <UTextarea
 v-model="exceptionDecisionNote"
 :rows="4"
 placeholder="Nota opcional para a decisão"
 :disabled="!canReviewSelectedException"
 :ui="!canReviewSelectedException ? {
 base: 'cursor-not-allowed opacity-75'
 } : undefined"
 />
 </UFormField>

 <p v-if="!canReviewSelectedException" class="text-sm text-toned">
 Esta justificação já foi decidida e está disponível apenas para consulta.
 </p>

 <div v-if="canReviewSelectedException" class="flex flex-wrap justify-end gap-3">
 <UButton
 label="Rejeitar justificação"
 color="warning"
 variant="soft"
 :loading="exceptionModalSubmitting"
 @click="submitExceptionReview('rejected')"
 />
 <UButton
 label="Aprovar justificação"
 :loading="exceptionModalSubmitting"
 @click="submitExceptionReview('approved')"
 />
 </div>
 </template>
 </div>
 </template>
 </UModal>
</template>
