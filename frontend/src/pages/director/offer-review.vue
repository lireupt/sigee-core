<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useAuthStore } from '../../stores/auth'
import {
 approveDirectorOffer,
 applicationStatusLabel,
 directorApplicationStatusColor,
 directorAssignmentStatusColor,
 directorOfferStatusColor,
 assignmentStatusLabel,
 createDirectorAssignmentFromApplication,
 directorOfferStatusLabel,
 finalizeDirectorOfferPlanning,
 fetchDirectorOfferApplications,
 fetchDirectorOfferDetail,
 formatDirectorDateTime,
 rejectDirectorOffer,
 summarizeDirectorApplicationActionError,
 summarizeDirectorAssignmentCreateError,
 summarizeDirectorScopeError,
 summarizeSuperDirectorError,
 updateDirectorApplicationStatus,
 type DirectorApplication,
 type DirectorOffer
} from '../../utils/director'
import { fetchSuperDirectorProposalDetail } from '../../utils/superDirector'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { withLoading } = useLoading()

const loading = ref(false)
const actionLoading = ref(false)
const applicationsLoading = ref(false)
const applicationActionId = ref<string | number | null>(null)
const assignmentActionId = ref<string | number | null>(null)
const error = ref('')
const success = ref('')
const offerActionError = ref('')
const offerActionSuccess = ref('')
const planningError = ref('')
const planningSuccess = ref('')
const planningLoading = ref(false)
const finalPlanningEditOpen = ref(false)
const finalPlanningFormOpen = ref(false)
const finalPlanningEditReason = ref('')
const finalPlanningEditReasonError = ref('')
const retroactiveConfirmed = ref(false)
const retroactiveRegularizationUntil = ref('')
const applicationsError = ref('')
const applicationsSuccess = ref('')
const rejectionReason = ref('')
const lastCreatedAssignmentId = ref<string | number | null>(null)
const offer = ref<DirectorOffer | null>(null)
const applications = ref<DirectorApplication[]>([])
const supervisionTab = ref('overview')
const historySearch = ref('')
const historyTypeFilter = ref('all')
const historyPage = ref(1)
const historyPageSize = ref(10)
const finalPlan = ref({
 planned_start_date: '',
 required_total_hours: null as number | null,
 final_time_start: '',
 final_time_end: '',
 final_break_minutes: 0,
 weekdays: [] as string[]
})
const finalPlanErrors = ref<Record<string, string>>({})

const offerId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const supervisionReadOnly = computed(() => route.meta.readonly === true)
const returnPath = computed(() => {
 const companyId = typeof route.query.company === 'string' ? route.query.company : ''
 return companyId ? `/super-director/companies/${companyId}?tab=proposals` : '/super-director/companies'
})
const todayIso = new Date().toISOString().slice(0, 10)
const companyLabel = computed(() => {
 const company = offer.value?.company
 return offer.value?.company_name || (typeof company === 'object' ? company?.name : '') || '—'
})
const courseLabel = computed(() => offer.value?.course_name || offer.value?.course?.name || '—')
const canReviewOffer = computed(() => !supervisionReadOnly.value && offer.value?.status === 'submitted' && !offer.value?.archived_at)
const hasApplicationMutationInFlight = computed(() => Boolean(applicationActionId.value || assignmentActionId.value))
const offerActionInFlight = computed(() => actionLoading.value)
const canFinalizePlanning = computed(() => !supervisionReadOnly.value && !!offer.value && !offer.value?.archived_at && !['rejected', 'cancelled', 'completed'].includes(String(offer.value?.status || '').toLowerCase()))
const finalPlanningLocked = computed(() => Boolean(offer.value?.final_planning_locked))
const supervisionTabs = [
 { label: 'Visão geral', value: 'overview', icon: 'i-lucide-layout-dashboard' },
 { label: 'Planeamento', value: 'planning', icon: 'i-lucide-calendar-range' },
 { label: 'Histórico', value: 'history', icon: 'i-lucide-history' }
]
const supervisionTabsUi = {
 trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}
const fullWidthCardUi = {
 wrapper: 'w-full',
 body: 'w-full'
}
const historyTypeOptions = [
 { label: 'Todos os tipos', value: 'all' },
 { label: 'Ciclo da proposta', value: 'lifecycle' },
 { label: 'Planeamento', value: 'planning' }
]
const historyPageSizeOptions = [
 { label: '10', value: 10 },
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]
const weekdayOptions = [
 { label: 'Seg', value: 'mon' },
 { label: 'Ter', value: 'tue' },
 { label: 'Qua', value: 'wed' },
 { label: 'Qui', value: 'thu' },
 { label: 'Sex', value: 'fri' },
 { label: 'Sáb', value: 'sat' },
 { label: 'Dom', value: 'sun' }
]

const finalDailyMinutes = computed(() => {
 if (!finalPlan.value.final_time_start || !finalPlan.value.final_time_end) return 0
 const start = new Date(`1970-01-01T${finalPlan.value.final_time_start}`)
 const end = new Date(`1970-01-01T${finalPlan.value.final_time_end}`)
 if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return 0
 return Math.max(0, ((end.getTime() - start.getTime()) / 60000) - Number(finalPlan.value.final_break_minutes || 0))
})

const finalDailyHours = computed(() => Number((finalDailyMinutes.value / 60).toFixed(2)))
const requiredTotalMinutes = computed(() => Math.ceil(Number(finalPlan.value.required_total_hours || 0) * 60))
const requiredWorkdays = computed(() => {
 if (finalDailyMinutes.value <= 0 || requiredTotalMinutes.value <= 0) return 0
 return Math.ceil(requiredTotalMinutes.value / finalDailyMinutes.value)
})
const computedFinalStartDate = computed(() => finalPlan.value.planned_start_date || '')
const isRetroactiveStart = computed(() =>
 Boolean(finalPlan.value.planned_start_date && finalPlan.value.planned_start_date < todayIso)
)
const computedFinalEndDate = computed(() => {
 const startDate = finalPlan.value.planned_start_date
 const weekdays = finalPlan.value.weekdays
 const workdaysNeeded = requiredWorkdays.value
 if (!startDate || !weekdays.length || workdaysNeeded <= 0) return ''

 const current = new Date(`${startDate}T00:00:00`)
 if (Number.isNaN(current.getTime())) return ''

 const weekdayIndexes: Record<string, number> = {
 mon: 1,
 tue: 2,
 wed: 3,
 thu: 4,
 fri: 5,
 sat: 6,
 sun: 0
 }
 const allowed = new Set(weekdays.map(day => weekdayIndexes[day]).filter(value => Number.isInteger(value)))
 if (!allowed.size) return ''

 let counted = 0
 while (true) {
 if (allowed.has(current.getDay())) {
 counted += 1
 if (counted >= workdaysNeeded) {
 return current.toISOString().slice(0, 10)
 }
 }
 current.setDate(current.getDate() + 1)
 }
})

type ProposalHistoryRow = {
 id: string
 occurredAt: string
 type: 'lifecycle' | 'planning'
 typeLabel: string
 action: string
 status: string
 actor: string
 details: string
}

function historyRow(
 id: string,
 occurredAt: string | null | undefined,
 type: ProposalHistoryRow['type'],
 action: string,
 status: string,
 actor: string,
 details: string
): ProposalHistoryRow | null {
 if (!occurredAt) return null
 return { id, occurredAt, type, typeLabel: type === 'planning' ? 'Planeamento' : 'Ciclo da proposta', action, status, actor, details }
}

const proposalHistoryRows = computed<ProposalHistoryRow[]>(() => {
 const item = offer.value
 if (!item) return []
 const rows = [
 historyRow('created', item.created_at, 'lifecycle', 'Proposta criada', 'Criada', item.created_by_name || '—', item.title || 'Proposta'),
 historyRow('submitted', item.submitted_at, 'lifecycle', 'Proposta submetida', 'Submetida', item.created_by_name || '—', 'Submissão para análise da direção de curso'),
 historyRow(
 'reviewed',
 item.approved_at || item.rejected_at || item.reviewed_at,
 'lifecycle',
 item.rejected_at ? 'Proposta rejeitada' : 'Proposta aprovada',
 directorOfferStatusLabel(item.status),
 item.final_planning_approved_by_name || 'Direção de curso',
 item.rejection_reason || 'Decisão registada'
 ),
 historyRow(
 'planning-approved',
 item.final_planning_approved_at || item.finalized_at,
 'planning',
 'Planeamento final aprovado',
 planningStatusLabel(item.planning_readiness?.status),
 item.final_planning_approved_by_name || '—',
 `${item.final_start_date || '—'} a ${item.final_end_date || '—'}`
 ),
 ...(item.final_planning_revisions || []).map(revision => historyRow(
 `revision-${revision.id}`,
 revision.changed_at,
 'planning',
 `Revisão ${revision.revision_number} do planeamento`,
 'Alterado',
 revision.changed_by_name || '—',
 revision.reason || (revision.changed_fields || []).map(planningFieldLabel).join(', ') || 'Alteração registada'
 ))
 ].filter((row): row is ProposalHistoryRow => Boolean(row))
 return rows.sort((left, right) => new Date(right.occurredAt).getTime() - new Date(left.occurredAt).getTime())
})

const filteredProposalHistoryRows = computed(() => {
 const query = historySearch.value.trim().toLowerCase()
 return proposalHistoryRows.value.filter(row => {
 const matchesType = historyTypeFilter.value === 'all' || row.type === historyTypeFilter.value
 const matchesSearch = !query || [row.typeLabel, row.action, row.status, row.actor, row.details]
 .some(value => value.toLowerCase().includes(query))
 return matchesType && matchesSearch
 })
})
const historyTotalPages = computed(() => Math.max(1, Math.ceil(filteredProposalHistoryRows.value.length / historyPageSize.value)))
const paginatedProposalHistoryRows = computed(() => {
 const start = (historyPage.value - 1) * historyPageSize.value
 return filteredProposalHistoryRows.value.slice(start, start + historyPageSize.value)
})

function historyDate(value: string) {
 return new Intl.DateTimeFormat('pt-PT', { dateStyle: 'short' }).format(new Date(value))
}

function historyTime(value: string) {
 return new Intl.DateTimeFormat('pt-PT', { timeStyle: 'medium' }).format(new Date(value))
}

function extractFieldMessage(caught: unknown, field: string) {
 if (typeof caught !== 'object' || caught === null) return ''
 const data = 'data' in caught ? (caught as { data?: unknown }).data : undefined
 if (typeof data !== 'object' || data === null) return ''
 const value = (data as Record<string, unknown>)[field]
 if (Array.isArray(value)) {
 return value.filter(item => typeof item === 'string').join(' ')
 }
 return typeof value === 'string' ? value : ''
}

function resetPageMessages() {
 error.value = ''
 success.value = ''
}

function resetOfferMessages() {
 offerActionError.value = ''
 offerActionSuccess.value = ''
}

function resetApplicationMessages() {
 applicationsError.value = ''
 applicationsSuccess.value = ''
}

function resetPlanningMessages() {
 planningError.value = ''
 planningSuccess.value = ''
}

function planningStatusLabel(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'ready_for_daily_log') return 'Pronto para diário'
 if (normalized === 'validated') return 'Planeamento validado'
 return 'Planeamento final por fechar'
}

function planningStatusColor(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'ready_for_daily_log') return 'success'
 if (normalized === 'validated') return 'primary'
 return 'warning'
}

function weekdayLabel(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 const labels: Record<string, string> = {
 mon: 'Seg',
 tue: 'Ter',
 wed: 'Qua',
 thu: 'Qui',
 fri: 'Sex',
 sat: 'Sáb',
 sun: 'Dom'
 }
 return labels[normalized] || value || '—'
}

function formatWeekdayList(days?: Array<{ weekday?: string, is_active?: boolean }> | string[]) {
 if (!days || days.length === 0) return '—'
 if (typeof days[0] === 'string') {
 return (days as string[]).map(item => weekdayLabel(item)).join(', ')
 }
 const active = (days as Array<{ weekday?: string, is_active?: boolean }>).filter(item => item.is_active)
 return active.length ? active.map(item => weekdayLabel(item.weekday)).join(', ') : '—'
}

function formatMinutes(value?: number | null) {
 if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
 return `${Number(value)} min`
}

function formatHoursFromMinutes(value?: number | null) {
 if (!value) return '—'
 return `${Number((Number(value) / 60).toFixed(2))} h`
}

function planningFieldLabel(field: string) {
 const labels: Record<string, string> = {
 planned_start_date: 'Início planeado',
 required_total_minutes: 'Horas obrigatórias',
 final_start_date: 'Início final',
 final_end_date: 'Fim previsto',
 final_weekdays: 'Dias da semana',
 final_time_start: 'Hora de início',
 final_time_end: 'Hora de fim',
 final_break_minutes: 'Pausa',
 final_total_minutes: 'Total diário',
 final_days: 'Dias finais'
 }
 return labels[field] || field
}

function confirmFinalPlanningEdit() {
 const reason = finalPlanningEditReason.value.trim()
 if (!reason) {
 finalPlanningEditReasonError.value = 'O motivo da alteração é obrigatório.'
 return
 }
 finalPlanningEditReasonError.value = ''
 finalPlanningFormOpen.value = true
 finalPlanningEditOpen.value = false
}

function closeFinalPlanningUnlock() {
 finalPlanningEditOpen.value = false
 finalPlanningEditReason.value = ''
 finalPlanningEditReasonError.value = ''
}

function openFinalPlanningForm() {
 if (finalPlanningLocked.value) {
 finalPlanningEditOpen.value = true
 return
 }
 finalPlanningFormOpen.value = true
}

function closeFinalPlanningForm() {
 if (planningLoading.value) return
 finalPlanningFormOpen.value = false
 finalPlanningEditReason.value = ''
 finalPlanningEditReasonError.value = ''
 finalPlanErrors.value = {}
 planningError.value = ''
 retroactiveConfirmed.value = false
 retroactiveRegularizationUntil.value = ''
 void loadOffer()
}

function normalizePlanningErrors(caught: unknown) {
 if (typeof caught !== 'object' || caught === null || !('data' in caught)) {
 return { formError: 'Não foi possível guardar o planeamento final.', fieldErrors: {} as Record<string, string> }
 }
 const data = (caught as { data?: unknown }).data
 if (typeof data !== 'object' || data === null) {
 return { formError: 'Não foi possível guardar o planeamento final.', fieldErrors: {} as Record<string, string> }
 }
 const record = data as Record<string, unknown>
 const fieldErrors: Record<string, string> = {}
 for (const [key, value] of Object.entries(record)) {
 if (key === 'detail') continue
 const target = key === 'required_total_minutes' ? 'required_total_hours' : key
 if (Array.isArray(value)) {
 fieldErrors[target] = value.filter(item => typeof item === 'string').join(' ')
 } else if (typeof value === 'string') {
 fieldErrors[target] = value
 }
 }
 return {
 formError: typeof record.detail === 'string' ? record.detail : 'Não foi possível guardar o planeamento final.',
 fieldErrors
 }
}

function buildFinalDaysPayload() {
 return finalPlan.value.weekdays.map(weekday => ({
 weekday,
 expected_hours: finalDailyHours.value,
 is_active: true
 }))
}

function validateFinalPlanLocally() {
 const errors: Record<string, string> = {}
 if (!finalPlan.value.planned_start_date) errors.planned_start_date = 'Obrigatório.'
 else if (isRetroactiveStart.value) {
 if (!retroactiveConfirmed.value) {
 errors.planned_start_date = 'Confirme a correção retroativa para usar uma data anterior à data atual.'
 }
 if (!finalPlanningEditReason.value.trim()) {
 errors.reason = 'A justificação é obrigatória para a correção retroativa.'
 }
 if (!retroactiveRegularizationUntil.value) {
 errors.retroactive_regularization_until = 'Indique a data limite de regularização dos sumários retroativos.'
 } else if (retroactiveRegularizationUntil.value < todayIso) {
 errors.retroactive_regularization_until = 'A data limite de regularização não pode ser anterior à data atual.'
 }
 }
 if (!finalPlan.value.required_total_hours || finalPlan.value.required_total_hours <= 0) errors.required_total_hours = 'Obrigatório.'
 if (!finalPlan.value.weekdays.length) errors.final_days = 'Selecione pelo menos um dia.'
 if (!finalPlan.value.final_time_start) errors.final_time_start = 'Obrigatório.'
 if (!finalPlan.value.final_time_end) errors.final_time_end = 'Obrigatório.'
 if (finalPlan.value.final_time_start && finalPlan.value.final_time_end) {
 const start = new Date(`1970-01-01T${finalPlan.value.final_time_start}`)
 const end = new Date(`1970-01-01T${finalPlan.value.final_time_end}`)
 const spanMinutes = Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())
 ? 0
 : Math.max(0, (end.getTime() - start.getTime()) / 60000)
 if (spanMinutes <= 0) {
 errors.final_time_end = 'A hora de fim tem de ser posterior à hora de início.'
 } else if (Number(finalPlan.value.final_break_minutes || 0) >= spanMinutes) {
 errors.final_break_minutes = 'A pausa deve ser inferior ao período diário de trabalho.'
 }
 }
 if (finalDailyMinutes.value <= 0) errors.final_total_minutes = 'O horário final tem de resultar num total diário válido.'
 if (requiredWorkdays.value <= 0) errors.required_total_hours = errors.required_total_hours || 'Obrigatório.'
 if (!computedFinalEndDate.value && finalPlan.value.planned_start_date && finalPlan.value.weekdays.length) {
 errors.final_end_date = 'Não foi possível calcular a data final prevista.'
 }
 finalPlanErrors.value = errors
 return Object.keys(errors).length === 0
}

function openAssignmentDetail(assignmentId?: number | string | null) {
 if (!assignmentId) return
 void router.push(`/director/assignments/${assignmentId}`)
}

function canShortlist(application: DirectorApplication) {
 return application.status === 'applied' && !hasApplicationMutationInFlight.value
}

function canRejectApplication(application: DirectorApplication) {
 return ['applied', 'shortlisted'].includes(application.status || '') && !hasApplicationMutationInFlight.value
}

function canCreateAssignment(application: DirectorApplication) {
 return application.status === 'shortlisted' && !application.assignment_id && !hasApplicationMutationInFlight.value
}

function applicationAssignmentCaption(application: DirectorApplication) {
 if (application.assignment_status) {
 return 'Esta proposta já originou uma colocação. O próximo passo passa agora pela resposta do aluno.'
 }
 if (application.status !== 'shortlisted') {
 return 'Selecione primeiro o aluno para proposta antes de criar a colocação.'
 }
 return 'Proposta enviada e pronta para criar a colocação.'
}

function proposalStatusLabel(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'applied') return 'Proposta registado'
 if (normalized === 'shortlisted') return 'Proposta enviada'
 if (normalized === 'rejected') return 'Recusada pelo aluno'
 if (normalized === 'withdrawn') return 'Cancelada pelo diretor'
 return applicationStatusLabel(value)
}

function isApplicationBusy(application: DirectorApplication) {
 return applicationActionId.value === application.id || assignmentActionId.value === application.id
}

async function loadOffer() {
 if (!auth.state.accessToken || !offerId.value) return

 loading.value = true
 error.value = ''

 try {
 offer.value = supervisionReadOnly.value
 ? await fetchSuperDirectorProposalDetail(
 auth.state.accessToken,
 offerId.value,
 typeof route.query.school_year === 'string' ? route.query.school_year : undefined
 )
 : await fetchDirectorOfferDetail(auth.state.accessToken, offerId.value)
 finalPlan.value = {
 planned_start_date: offer.value?.planned_start_date || offer.value?.final_start_date || '',
 required_total_hours: offer.value?.required_total_minutes ? Number((Number(offer.value.required_total_minutes) / 60).toFixed(2)) : null,
 final_time_start: offer.value?.final_time_start || '',
 final_time_end: offer.value?.final_time_end || '',
 final_break_minutes: Number(offer.value?.final_break_minutes || 0),
 weekdays: ((offer.value?.final_days && offer.value.final_days.length)
 ? offer.value.final_days
 : (offer.value?.final_weekdays || []).map(weekday => ({ weekday, is_active: true })))
.filter(day => day.is_active)
.map(day => day.weekday)
 }
 } catch (caught) {
 offer.value = null
 applications.value = []
 error.value = summarizeDirectorScopeError(caught, 'Ocorreu um erro ao carregar os dados.')
 } finally {
 loading.value = false
 }
}

async function loadApplications() {
 if (supervisionReadOnly.value || !auth.state.accessToken || !offerId.value) return

 applicationsLoading.value = true
 applicationsError.value = ''

 try {
 const response = await fetchDirectorOfferApplications(auth.state.accessToken, offerId.value, {
 page: 1,
 page_size: 100
 })
 applications.value = response.items
 } catch (caught) {
 applicationsError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as propostas desta proposta.')
 } finally {
 applicationsLoading.value = false
 }
}

async function reloadReviewData() {
 if (supervisionReadOnly.value) {
 await loadOffer()
 return
 }
 await Promise.all([loadOffer(), loadApplications()])
}

async function approveOffer() {
 if (!auth.state.accessToken || !offer.value?.id || offerActionInFlight.value) return

 actionLoading.value = true
 resetPageMessages()
 resetOfferMessages()

 try {
 offer.value = await approveDirectorOffer(auth.state.accessToken, offer.value.id)
 offerActionSuccess.value = 'Proposta aprovada com sucesso.'
 await reloadReviewData()
 } catch (caught) {
 offerActionError.value = summarizeSuperDirectorError(caught, 'Não foi possível aprovar a proposta.')
 } finally {
 actionLoading.value = false
 }
}

async function rejectOffer() {
 if (!auth.state.accessToken || !offer.value?.id || offerActionInFlight.value) return
 const reason = rejectionReason.value.trim()
 if (!reason) {
 offerActionError.value = 'O motivo de rejeição é obrigatório.'
 return
 }

 actionLoading.value = true
 resetPageMessages()
 resetOfferMessages()

 try {
 await withLoading('A rejeitar proposta...', async () => {
 offer.value = await rejectDirectorOffer(auth.state.accessToken as string, offer.value!.id, reason)
 offerActionSuccess.value = 'Proposta rejeitada com sucesso.'
 rejectionReason.value = ''
 await reloadReviewData()
 })
 } catch (caught) {
 offerActionError.value = extractFieldMessage(caught, 'rejection_reason')
 || summarizeSuperDirectorError(caught, 'Não foi possível rejeitar a proposta.')
 } finally {
 actionLoading.value = false
 }
}

async function finalizePlanning() {
 if (!auth.state.accessToken || !offer.value?.id || planningLoading.value) return
 resetPageMessages()
 resetPlanningMessages()
 if (finalPlanningLocked.value && !finalPlanningEditReason.value.trim()) {
 planningError.value = 'Indique o motivo da alteração ao planeamento final aprovado.'
 return
 }
 if (!validateFinalPlanLocally()) {
 planningError.value = 'Existem campos por corrigir no planeamento final.'
 return
 }

 planningLoading.value = true
 try {
 const payload: Record<string, unknown> = {
 planned_start_date: finalPlan.value.planned_start_date,
 required_total_minutes: requiredTotalMinutes.value,
 final_start_date: computedFinalStartDate.value,
 final_end_date: computedFinalEndDate.value,
 final_time_start: finalPlan.value.final_time_start,
 final_time_end: finalPlan.value.final_time_end,
 final_break_minutes: Number(finalPlan.value.final_break_minutes || 0),
 final_total_minutes: finalDailyMinutes.value,
 final_days: buildFinalDaysPayload()
 }
 if (finalPlanningLocked.value) {
 payload.explicit_edit = true
 payload.reason = finalPlanningEditReason.value.trim()
 }
 if (isRetroactiveStart.value) {
 payload.retroactive_correction = true
 payload.retroactive_regularization_until = retroactiveRegularizationUntil.value
 payload.reason = finalPlanningEditReason.value.trim()
 payload.explicit_edit = true
 }
 offer.value = await finalizeDirectorOfferPlanning(auth.state.accessToken, offer.value.id, payload)
 planningSuccess.value = isRetroactiveStart.value
 ? `Planeamento final guardado. O aluno poderá preencher os sumários retroativos até ${retroactiveRegularizationUntil.value}.`
 : 'Planeamento final guardado com sucesso.'
 finalPlanningFormOpen.value = false
 finalPlanningEditReason.value = ''
 finalPlanningEditReasonError.value = ''
 retroactiveConfirmed.value = false
 retroactiveRegularizationUntil.value = ''
 finalPlanErrors.value = {}
 await reloadReviewData()
 } catch (caught) {
 const normalized = normalizePlanningErrors(caught)
 planningError.value = normalized.formError
 finalPlanErrors.value = normalized.fieldErrors
 } finally {
 planningLoading.value = false
 }
}

async function updateApplication(application: DirectorApplication, status: 'shortlisted' | 'rejected') {
 if (!auth.state.accessToken || !application.id || hasApplicationMutationInFlight.value) return

 applicationActionId.value = application.id
 resetPageMessages()
 resetApplicationMessages()
 lastCreatedAssignmentId.value = null

 try {
 await updateDirectorApplicationStatus(auth.state.accessToken, application.id, status)
 applicationsSuccess.value = status === 'shortlisted'
 ? 'Proposta enviada.'
 : 'Proposta recusada pelo aluno.'
 await reloadReviewData()
 } catch (caught) {
 applicationsError.value = summarizeDirectorApplicationActionError(caught, 'Não foi possível atualizar a proposta.')
 } finally {
 applicationActionId.value = null
 }
}

async function createAssignment(application: DirectorApplication) {
 if (!auth.state.accessToken || !application.id || hasApplicationMutationInFlight.value) return

 assignmentActionId.value = application.id
 resetPageMessages()
 resetApplicationMessages()
 lastCreatedAssignmentId.value = null

 try {
 await withLoading('A enviar proposta e email ao aluno...', async () => {
 const assignment = await createDirectorAssignmentFromApplication(auth.state.accessToken as string, application.id)
 lastCreatedAssignmentId.value = assignment.id
 applicationsSuccess.value = 'Proposta enviada com sucesso. Pode abrir já o detalhe do estágio.'
 await reloadReviewData()
 })
 } catch (caught) {
 applicationsError.value = summarizeDirectorAssignmentCreateError(caught, 'Não foi possível propor o estágio.')
 } finally {
 assignmentActionId.value = null
 }
}

watch([historySearch, historyTypeFilter, historyPageSize], () => {
 historyPage.value = 1
})

watch(historyTotalPages, total => {
 if (historyPage.value > total) historyPage.value = total
})

onMounted(async () => {
 await reloadReviewData()
})
</script>

<template>
 <UDashboardPanel id="director-offer-review">
 <template #header>
 <UDashboardNavbar :title="supervisionReadOnly ? 'Supervisão transversal' : 'Direção de curso'">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="max-h-[80dvh] space-y-6 overflow-y-auto">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">{{ supervisionReadOnly ? 'Detalhes da proposta' : 'Revisão da proposta' }}</h1>
 <p class="text-sm text-toned">
 {{ supervisionReadOnly ? 'Consulta integral em modo apenas de leitura.' : 'Selecionar alunos, analisar propostas registadas e propor estágios na área de responsabilidade do diretor.' }}
 </p>
 </div>

 <UButton
 :label="supervisionReadOnly ? 'Voltar à empresa' : 'Voltar às propostas de estágio'"
 color="neutral"
 variant="outline"
 icon="i-lucide-arrow-left"
 @click="router.push(supervisionReadOnly ? returnPath : '/director/offers')"
 />
 </div>

 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
 A carregar proposta...
 </div>

 <div v-else-if="error && !offer" class="rounded-xl border border-default px-4 py-6">
 <div class="space-y-4">
 <p class="text-sm text-toned">
 Não foi possível abrir esta revisão da proposta.
 </p>

 <div class="flex flex-wrap gap-2">
 <UButton label="Tentar novamente" color="neutral" variant="outline" @click="reloadReviewData" />
 <UButton
 :label="supervisionReadOnly ? 'Voltar à empresa' : 'Voltar às propostas de estágio'"
 color="neutral"
 @click="router.push(supervisionReadOnly ? returnPath : '/director/offers')"
 />
 </div>
 </div>
 </div>

 <template v-else-if="offer">
 <UTabs
 v-model="supervisionTab"
 :items="supervisionTabs"
 :content="false"
 :ui="supervisionTabsUi"
 class="w-full"
 />

 <section v-if="supervisionTab === 'overview'" class="space-y-4">
 <div class="rounded-xl border border-default bg-elevated/30 p-5">
 <div class="flex flex-wrap items-start justify-between gap-4">
 <div class="min-w-0">
 <div class="mb-2 flex flex-wrap items-center gap-2">
 <UBadge :color="directorOfferStatusColor(offer.status)" variant="subtle">
 {{ directorOfferStatusLabel(offer.status) }}
 </UBadge>
 <UBadge :color="planningStatusColor(offer.planning_readiness?.status)" variant="subtle">
 {{ planningStatusLabel(offer.planning_readiness?.status) }}
 </UBadge>
 </div>
 <h2 class="text-xl font-semibold text-highlighted">{{ offer.title || 'Proposta sem título' }}</h2>
 <p class="mt-1 text-sm text-toned">{{ companyLabel }} · {{ offer.location || 'Local não indicado' }}</p>
 </div>
 <div class="text-right text-sm text-toned">
 <p>{{ courseLabel }}</p>
 <p>{{ offer.school_year_code || 'Ano letivo não indicado' }}</p>
 </div>
 </div>

 <div class="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
 <div class="rounded-lg border border-default bg-default/50 p-4">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-users" class="size-5 shrink-0" />
 <p class="text-xs font-medium uppercase">Vagas totais</p>
 </div>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ offer.total_vagas ?? offer.slots ?? '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/50 p-4">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-user-plus" class="size-5 shrink-0" />
 <p class="text-xs font-medium uppercase">Vagas disponíveis</p>
 </div>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ offer.vagas_disponiveis ?? '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/50 p-4">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-clock" class="size-5 shrink-0" />
 <p class="text-xs font-medium uppercase">Horas obrigatórias</p>
 </div>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ formatHoursFromMinutes(offer.required_total_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/50 p-4">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-history" class="size-5 shrink-0" />
 <p class="text-xs font-medium uppercase">Última atualização</p>
 </div>
 <p class="mt-1 text-sm font-semibold text-highlighted">{{ formatDirectorDateTime(offer.updated_at) }}</p>
 </div>
 </div>
 </div>

 <div class="grid gap-4 xl:grid-cols-2">
 <UPageCard variant="subtle">
 <template #body>
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-briefcase-business" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Identificação da proposta</h2>
 </div>
 <div class="grid gap-3 text-sm">
 <p><span class="font-medium text-highlighted">Empresa:</span> {{ companyLabel }}</p>
 <p><span class="font-medium text-highlighted">Local:</span> {{ offer.location || '—' }}</p>
 <p><span class="font-medium text-highlighted">Curso:</span> {{ courseLabel }}</p>
 <p><span class="font-medium text-highlighted">Ano letivo:</span> {{ offer.school_year_code || '—' }}</p>
 <p><span class="font-medium text-highlighted">Criada em:</span> {{ formatDirectorDateTime(offer.created_at) }}</p>
 </div>
 </template>
 </UPageCard>

 <UPageCard variant="subtle">
 <template #body>
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-file-text" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Conteúdo da proposta</h2>
 </div>
 <div class="grid gap-5 sm:grid-cols-2">
 <div>
 <p class="mb-1 text-sm font-medium text-highlighted">Descrição</p>
 <p class="whitespace-pre-line text-sm text-toned">{{ offer.description || 'Sem descrição.' }}</p>
 </div>
 <div>
 <p class="mb-1 text-sm font-medium text-highlighted">Requisitos</p>
 <p class="whitespace-pre-line text-sm text-toned">{{ offer.required_skills || 'Sem requisitos indicados.' }}</p>
 </div>
 </div>
 <UAlert
 v-if="offer.rejection_reason"
 class="mt-4"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 title="Motivo da rejeição"
 :description="offer.rejection_reason"
 />
 </template>
 </UPageCard>
 </div>
 </section>

 <section v-if="supervisionReadOnly && supervisionTab === 'planning'" class="space-y-4">
 <div class="grid gap-4 xl:grid-cols-2">
 <UPageCard variant="subtle">
 <template #body>
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-calendar-clock" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Planeamento proposto</h2>
 </div>
 <div class="grid gap-4 sm:grid-cols-2">
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Período proposto</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ offer.suggested_start_date || '—' }} a {{ offer.suggested_end_date || '—' }}
 </p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Horário</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ offer.suggested_time_start || '—' }} - {{ offer.suggested_time_end || '—' }}
 </p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Dias da semana</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ formatWeekdayList(offer.suggested_days || offer.suggested_weekdays || []) }}
 </p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Carga diária</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ formatHoursFromMinutes(offer.suggested_total_minutes) }} · pausa {{ formatMinutes(offer.suggested_break_minutes) }}
 </p>
 </div>
 </div>
 <div class="mt-4 rounded-lg border border-default px-4 py-3">
 <p class="text-sm font-medium text-highlighted">Observações</p>
 <p class="mt-1 whitespace-pre-line text-sm text-toned">{{ offer.suggested_notes || 'Sem observações adicionais.' }}</p>
 </div>
 </template>
 </UPageCard>

 <UPageCard variant="subtle">
 <template #body>
 <div class="mb-4 flex items-center gap-2">
 <UIcon :name="finalPlanningLocked ? 'i-lucide-badge-check' : 'i-lucide-calendar-range'" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">
 {{ finalPlanningLocked ? 'Planeamento aprovado' : 'Planeamento final' }}
 </h2>
 </div>
 <div class="mb-4 flex flex-wrap items-start justify-between gap-3">
 <div>
 <UBadge :color="planningStatusColor(offer.planning_readiness?.status)" variant="subtle">
 {{ planningStatusLabel(offer.planning_readiness?.status) }}
 </UBadge>
 <p v-if="finalPlanningLocked" class="mt-2 text-sm text-toned">
 Aprovado por {{ offer.final_planning_approved_by_name || '—' }} em
 {{ formatDirectorDateTime(offer.final_planning_approved_at || offer.finalized_at) }}
 </p>
 </div>
 </div>
 <div class="grid gap-4 sm:grid-cols-2">
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Período final</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ offer.final_start_date || '—' }} a {{ offer.final_end_date || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Horário</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ offer.final_time_start || '—' }} - {{ offer.final_time_end || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Dias da semana</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatWeekdayList(offer.final_days || offer.final_weekdays || []) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Carga diária</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatHoursFromMinutes(offer.final_total_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Horas obrigatórias</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatHoursFromMinutes(offer.required_total_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Dias necessários</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ offer.final_total_minutes && offer.required_total_minutes ? Math.ceil(Number(offer.required_total_minutes) / Number(offer.final_total_minutes)) : '—' }}
 </p>
 </div>
 </div>
 <ul v-if="offer.planning_readiness?.reasons?.length" class="mt-4 list-disc rounded-lg border border-default px-8 py-3 text-sm text-toned">
 <li v-for="reason in offer.planning_readiness.reasons" :key="reason">{{ reason }}</li>
 </ul>
 </template>
 </UPageCard>
 </div>
 </section>

 <UPageCard
 v-if="!supervisionReadOnly && supervisionTab === 'planning'"
 variant="subtle"
 :ui="fullWidthCardUi"
 >
 <template #body>
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-calendar-clock" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Planeamento proposto</h2>
 </div>
 <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Período proposto</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ offer.suggested_start_date || '—' }} a {{ offer.suggested_end_date || '—' }}
 </p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Horário</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ offer.suggested_time_start || '—' }} - {{ offer.suggested_time_end || '—' }}
 </p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Dias da semana</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ formatWeekdayList(offer.suggested_days || offer.suggested_weekdays || []) }}
 </p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Carga diária</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ formatHoursFromMinutes(offer.suggested_total_minutes) }} · pausa {{ formatMinutes(offer.suggested_break_minutes) }}
 </p>
 </div>
 </div>
 <div class="mt-4 rounded-lg border border-default px-4 py-3">
 <p class="text-sm font-medium text-highlighted">Observações</p>
 <p class="mt-1 whitespace-pre-line text-sm text-toned">{{ offer.suggested_notes || 'Sem observações adicionais.' }}</p>
 </div>
 </template>
 </UPageCard>

 <section v-if="!supervisionReadOnly && supervisionTab === 'planning'" class="space-y-4">
 <div class="mb-4 flex items-center gap-2">
 <UIcon :name="finalPlanningLocked ? 'i-lucide-badge-check' : 'i-lucide-calendar-range'" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">
 {{ finalPlanningLocked ? 'Planeamento aprovado' : 'Planeamento final' }}
 </h2>
 </div>
 <div class="grid items-stretch gap-4 xl:grid-cols-[minmax(280px,0.7fr)_minmax(0,2.3fr)]">
 <UPageCard variant="subtle" class="h-full" :ui="{ wrapper: 'h-full w-full', body: 'h-full w-full' }">
 <template #body>
 <div class="flex h-full flex-col">
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-badge-check" class="size-5 text-primary" />
 <h3 class="font-semibold text-highlighted">Estado do planeamento</h3>
 </div>
 <div class="space-y-3 text-sm">
 <UBadge :color="planningStatusColor(offer.planning_readiness?.status)" variant="subtle">
 {{ planningStatusLabel(offer.planning_readiness?.status) }}
 </UBadge>
 <ul v-if="offer.planning_readiness?.reasons?.length" class="list-disc pl-5 text-toned">
 <li v-for="reason in offer.planning_readiness.reasons" :key="reason">{{ reason }}</li>
 </ul>
 <p v-else class="text-toned">
 O planeamento final já está fechado. O próximo passo é gerir propostas e avançar para colocações.
 </p>
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard variant="subtle" class="h-full" :ui="{ wrapper: 'h-full w-full', body: 'h-full w-full' }">
 <template #body>
 <div class="flex h-full flex-col">
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-pencil-ruler" class="size-5 text-primary" />
 <h3 class="font-semibold text-highlighted">Planeamento final do Diretor de Curso</h3>
 </div>
 <div class="space-y-4">
 <UAlert
 v-if="planningError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="planningError"
 />

 <UAlert
 v-if="planningSuccess"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="planningSuccess"
 />

 <div class="space-y-5">
 <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
 <div>
 <p class="font-medium text-highlighted">{{ finalPlanningLocked ? 'Planeamento final aprovado' : 'Planeamento final' }}</p>
 <p v-if="finalPlanningLocked" class="text-sm text-toned">
 Aprovado por {{ offer.final_planning_approved_by_name || '—' }} em {{ formatDirectorDateTime(offer.final_planning_approved_at || offer.finalized_at) }}
 </p>
 <p v-else class="text-sm text-toned">Ainda não existe um planeamento final aprovado.</p>
 </div>
 <UButton
 v-if="!supervisionReadOnly"
 :label="finalPlanningLocked ? 'Editar planeamento' : 'Definir planeamento'"
 icon="i-lucide-pencil"
 variant="outline"
 :disabled="!canFinalizePlanning || planningLoading"
 @click="openFinalPlanningForm"
 />
 </div>
 <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Período final</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ offer.final_start_date || '—' }} a {{ offer.final_end_date || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Horário</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ offer.final_time_start || '—' }} - {{ offer.final_time_end || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Dias da semana</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatWeekdayList(offer.final_days || offer.final_weekdays || []) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Carga diária</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatHoursFromMinutes(offer.final_total_minutes) }} · pausa {{ formatMinutes(offer.final_break_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Horas obrigatórias</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatHoursFromMinutes(offer.required_total_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <p class="text-xs font-medium uppercase text-muted">Dias necessários</p>
 <p class="mt-1 text-sm font-medium text-highlighted">
 {{ offer.final_total_minutes && offer.required_total_minutes ? Math.ceil(Number(offer.required_total_minutes) / Number(offer.final_total_minutes)) : '—' }}
 </p>
 </div>
 </div>
 <p class="text-xs text-toned">
 Última alteração:
 {{ offer.final_planning_last_changed_at ? `${formatDirectorDateTime(offer.final_planning_last_changed_at)} por ${offer.final_planning_last_changed_by_name || '—'}` : '—' }}
 </p>
 </div>
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
 </section>

 <UPageCard
 v-if="supervisionTab === 'history'"
 variant="subtle"
 >
 <template #body>
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-history" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Histórico da proposta</h2>
 </div>
 <div class="mb-4 grid gap-3 lg:grid-cols-[minmax(260px,1fr)_220px_180px]">
 <UFormField label="Pesquisar">
 <UInput
 v-model="historySearch"
 icon="i-lucide-search"
 placeholder="Ação, estado, responsável ou detalhe"
 />
 </UFormField>
 <UFormField label="Tipo">
 <USelect v-model="historyTypeFilter" :items="historyTypeOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="historyPageSize" :items="historyPageSizeOptions" />
 </UFormField>
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Data</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Hora</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Tipo</th>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Ação</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Responsável</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Detalhe</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!paginatedProposalHistoryRows.length">
 <td colspan="7" class="px-4 py-8 text-center text-toned">
 Não existem ações para os filtros selecionados.
 </td>
 </tr>
 <tr v-for="item in paginatedProposalHistoryRows" :key="item.id">
 <td class="px-4 py-3 text-toned">{{ historyDate(item.occurredAt) }}</td>
 <td class="px-4 py-3 text-toned">{{ historyTime(item.occurredAt) }}</td>
 <td class="px-4 py-3">
 <UBadge color="neutral" variant="subtle">{{ item.typeLabel }}</UBadge>
 </td>
 <td class="px-4 py-3 font-medium text-highlighted">{{ item.action }}</td>
 <td class="px-4 py-3 text-toned">{{ item.status }}</td>
 <td class="px-4 py-3 text-toned">{{ item.actor }}</td>
 <td class="px-4 py-3 text-toned">{{ item.details }}</td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">{{ filteredProposalHistoryRows.length }} ação(ões) encontrada(s).</p>
 <UPagination
 :page="historyPage"
 :items-per-page="historyPageSize"
 :total="filteredProposalHistoryRows.length"
 :sibling-count="1"
 show-edges
 @update:page="historyPage = Math.min($event, historyTotalPages)"
 />
 </div>
 </template>
 </UPageCard>

 <UPageCard
 v-if="canReviewOffer && supervisionTab === 'overview'"
 variant="subtle"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-check-check" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Ações de revisão</h2>
 </div>
 <p class="text-sm text-toned">
 A revisão da proposta e o fecho do planeamento final são decisões complementares. Primeiro confirme o planeamento; depois aprove ou devolva a proposta.
 </p>

 <UAlert
 v-if="offerActionError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="offerActionError"
 />

 <UAlert
 v-if="offerActionSuccess"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="offerActionSuccess"
 />

 <UFormField label="Motivo de rejeição">
 <UTextarea
 v-model="rejectionReason"
 :rows="4"
 placeholder="Obrigatório se rejeitar a proposta"
 :disabled="offerActionInFlight"
 />
 </UFormField>

 <div class="flex flex-wrap justify-end gap-3">
 <UButton
 label="Aprovar proposta"
 :loading="actionLoading"
 :disabled="offerActionInFlight"
 @click="approveOffer"
 />
 <UButton
 label="Rejeitar proposta"
 color="error"
 variant="outline"
 :loading="actionLoading"
 :disabled="offerActionInFlight || !rejectionReason.trim()"
 @click="rejectOffer"
 />
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="!supervisionReadOnly && supervisionTab === 'overview'" variant="subtle">
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-send" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Propostas relacionadas</h2>
 </div>
 <UAlert
 v-if="lastCreatedAssignmentId && applicationsSuccess"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="applicationsSuccess"
 >
 <template #description>
 <div class="mt-2 flex flex-wrap gap-2">
 <UButton
 label="Abrir estágio"
 size="sm"
 @click="openAssignmentDetail(lastCreatedAssignmentId)"
 />
 </div>
 </template>
 </UAlert>

 <UAlert
 v-if="applicationsError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="applicationsError"
 />

 <UAlert
 v-if="applicationsSuccess && !lastCreatedAssignmentId"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="applicationsSuccess"
 />

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[640px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Estudante</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Atribuição</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Registado em</th>
 <th class="w-[260px] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>

 <tbody class="divide-y divide-default">
 <tr v-if="applicationsLoading">
 <td colspan="5" class="px-4 py-6 text-center text-toned">
 A carregar propostas...
 </td>
 </tr>

 <tr v-else-if="applications.length === 0">
 <td colspan="5" class="px-4 py-6 text-center text-toned">
 Não existem propostas registados para esta proposta.
 </td>
 </tr>

 <tr v-for="application in applications" :key="application.id">
 <td class="px-4 py-3">
 <div class="grid gap-1">
 <strong class="min-w-0 text-highlighted">
 <TableText :value="application.student_name || application.student_email" />
 </strong>
 <span class="text-xs text-toned">Proc. {{ application.student_number || '—' }}</span>
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 <div class="flex flex-wrap items-center gap-2">
 <UBadge :color="directorApplicationStatusColor(application.status)" variant="subtle">
 {{ proposalStatusLabel(application.status) }}
 </UBadge>
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 <div class="grid gap-1">
 <UBadge
 v-if="application.assignment_status"
 :color="directorAssignmentStatusColor(application.assignment_status)"
 variant="subtle"
 >
 {{ assignmentStatusLabel(application.assignment_status) }}
 </UBadge>
 <span v-else class="text-xs text-toned">Sem estágio</span>
 <span class="text-xs text-toned">
 {{ applicationAssignmentCaption(application) }}
 </span>
 <button
 v-if="application.assignment_id"
 type="button"
 class="text-left text-xs text-primary hover:underline"
 @click="openAssignmentDetail(application.assignment_id)"
 >
 Abrir estágio
 </button>
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 {{ formatDirectorDateTime(application.created_at) }}
 </td>
 <td class="px-4 py-3">
 <div class="flex flex-nowrap items-center gap-2">
 <TableActionButton
 v-if="canShortlist(application)"
 label="Selecionar para proposta"
 icon="i-lucide-list-plus"
 color="neutral"
 variant="outline"
 :loading="applicationActionId === application.id"
 :disabled="!canShortlist(application) || isApplicationBusy(application)"
 @click="updateApplication(application, 'shortlisted')"
 />
 <TableActionButton
 v-if="canRejectApplication(application)"
 label="Rejeitar"
 icon="i-lucide-x"
 color="error"
 variant="outline"
 :loading="applicationActionId === application.id"
 :disabled="!canRejectApplication(application) || isApplicationBusy(application)"
 @click="updateApplication(application, 'rejected')"
 />
 <TableActionButton
 v-if="application.assignment_id"
 label="Ver estágio"
 icon="i-lucide-eye"
 color="neutral"
 variant="outline"
 @click="openAssignmentDetail(application.assignment_id)"
 />
 <TableActionButton
 v-if="canCreateAssignment(application)"
 label="Propor estágio"
 icon="i-lucide-send"
 :loading="assignmentActionId === application.id"
 :disabled="!canCreateAssignment(application) || isApplicationBusy(application)"
 @click="createAssignment(application)"
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 </div>
 </template>
 </UPageCard>
 </template>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-if="!supervisionReadOnly"
 v-model:open="finalPlanningEditOpen"
 title="Editar planeamento final"
 description="Indique o motivo antes de desbloquear o formulário."
 @update:open="value => { if (!value && !finalPlanningFormOpen) closeFinalPlanningUnlock() }"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <UFormField label="Motivo da alteração" :error="finalPlanningEditReasonError">
 <UTextarea
 v-model="finalPlanningEditReason"
 :rows="4"
 placeholder="Explique a razão da alteração ao planeamento final aprovado"
 />
 </UFormField>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-3">
 <UButton label="Cancelar" color="neutral" variant="outline" @click="closeFinalPlanningUnlock" />
 <UButton label="Continuar" icon="i-lucide-lock-open" @click="confirmFinalPlanningEdit" />
 </div>
 </template>
 </UModal>

 <UModal
 v-if="!supervisionReadOnly"
 v-model:open="finalPlanningFormOpen"
 :title="finalPlanningLocked ? 'Editar planeamento final' : 'Definir planeamento final'"
 description="Configure o calendário e a carga horária final da proposta."
 :ui="{ content: 'sm:max-w-5xl max-h-[90vh]', body: 'overflow-y-auto' }"
 @update:open="value => { if (!value) closeFinalPlanningForm() }"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-5 overflow-y-auto">
 <UAlert
 v-if="finalPlanningLocked"
 color="warning"
 variant="soft"
 icon="i-lucide-lock-keyhole"
 title="Edição explícita do planeamento final aprovado"
 :description="`A alteração ficará registada no histórico com o motivo: ${finalPlanningEditReason}`"
 />

 <UAlert
 v-if="planningError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="planningError"
 />

 <div class="grid gap-4 md:grid-cols-2">
 <UFormField label="Início planeado" required :error="finalPlanErrors.planned_start_date">
 <UInput v-model="finalPlan.planned_start_date" type="date" :disabled="!canFinalizePlanning || planningLoading" />
 </UFormField>
 <UFormField label="Total obrigatório (horas)" required :error="finalPlanErrors.required_total_hours">
 <UInput v-model="finalPlan.required_total_hours" type="number" min="0" step="0.5" :disabled="!canFinalizePlanning || planningLoading" />
 </UFormField>
 <UFormField label="Hora de início" required :error="finalPlanErrors.final_time_start">
 <UInput v-model="finalPlan.final_time_start" type="time" :disabled="!canFinalizePlanning || planningLoading" />
 </UFormField>
 <UFormField label="Hora de fim" required :error="finalPlanErrors.final_time_end">
 <UInput v-model="finalPlan.final_time_end" type="time" :disabled="!canFinalizePlanning || planningLoading" />
 </UFormField>
 <UFormField label="Pausa (minutos)" :error="finalPlanErrors.final_break_minutes">
 <UInput v-model="finalPlan.final_break_minutes" type="number" min="0" step="5" :disabled="!canFinalizePlanning || planningLoading" />
 </UFormField>
 <UFormField label="Total diário (minutos)" :error="finalPlanErrors.final_total_minutes">
 <UInput :model-value="finalDailyMinutes" type="number" readonly disabled />
 </UFormField>
 </div>

 <div v-if="isRetroactiveStart" class="space-y-3 rounded-xl border border-warning/40 bg-warning/10 px-4 py-4">
 <p class="text-sm font-medium text-warning">
 A nova data de início é anterior à data atual. Serão gerados dias esperados retroativos, sem serem tratados como faltas imediatas.
 </p>
 <UFormField label="Justificação da correção retroativa" required :error="finalPlanErrors.reason">
 <UTextarea
 v-model="finalPlanningEditReason"
 :rows="3"
 placeholder="Indique o motivo da correção retroativa."
 :disabled="!canFinalizePlanning || planningLoading"
 />
 </UFormField>
 <UFormField label="Data limite de regularização dos sumários" required :error="finalPlanErrors.retroactive_regularization_until">
 <UInput
 v-model="retroactiveRegularizationUntil"
 type="date"
 :min="todayIso"
 :disabled="!canFinalizePlanning || planningLoading"
 />
 </UFormField>
 <UCheckbox
 v-model="retroactiveConfirmed"
 :disabled="!canFinalizePlanning || planningLoading"
 label="Confirmo a correção retroativa da data de início."
 />
 <p v-if="retroactiveRegularizationUntil" class="text-xs text-toned">
 O aluno poderá preencher os sumários retroativos até {{ retroactiveRegularizationUntil }}.
 </p>
 </div>

 <UFormField label="Dias finais" required :error="finalPlanErrors.final_days">
 <div class="flex flex-wrap gap-2">
 <UButton
 v-for="day in weekdayOptions"
 :key="day.value"
 :label="day.label"
 size="sm"
 :color="finalPlan.weekdays.includes(day.value) ? 'primary' : 'neutral'"
 :variant="finalPlan.weekdays.includes(day.value) ? 'solid' : 'outline'"
 :disabled="!canFinalizePlanning || planningLoading"
 @click="finalPlan.weekdays = finalPlan.weekdays.includes(day.value) ? finalPlan.weekdays.filter(item => item !== day.value) : [...finalPlan.weekdays, day.value]"
 />
 </div>
 </UFormField>

 <div class="rounded-xl border border-default bg-elevated/30 px-4 py-4">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-calculator" class="size-5 text-primary" />
 <p class="font-medium text-highlighted">Resultado calculado</p>
 </div>
 <div class="mt-4 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
 <p><span class="font-medium text-highlighted">Início final:</span> {{ computedFinalStartDate || '—' }}</p>
 <p><span class="font-medium text-highlighted">Fim previsto:</span> {{ computedFinalEndDate || '—' }}</p>
 <p><span class="font-medium text-highlighted">Dias ativos:</span> {{ finalPlan.weekdays.length || '—' }}</p>
 <p><span class="font-medium text-highlighted">Minutos por dia:</span> {{ finalDailyMinutes || '—' }}</p>
 <p><span class="font-medium text-highlighted">Horas por dia:</span> {{ finalDailyMinutes > 0 ? `${finalDailyHours} h` : '—' }}</p>
 <p><span class="font-medium text-highlighted">Dias necessários:</span> {{ requiredWorkdays || '—' }}</p>
 </div>
 <p v-if="finalPlanErrors.final_end_date" class="mt-3 text-sm text-error">
 {{ finalPlanErrors.final_end_date }}
 </p>
 </div>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-3">
 <UButton
 label="Cancelar"
 color="neutral"
 variant="outline"
 :disabled="planningLoading"
 @click="closeFinalPlanningForm"
 />
 <UButton
 label="Guardar planeamento final"
 icon="i-lucide-save"
 :loading="planningLoading"
 :disabled="!canFinalizePlanning"
 @click="finalizePlanning"
 />
 </div>
 </template>
 </UModal>
</template>
