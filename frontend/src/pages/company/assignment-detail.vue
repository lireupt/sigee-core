<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import { parseApiFormErrors } from '../../utils/apiForm'
import {
 downloadFinalDailyLogMapPdf,
 FINAL_DAILY_LOG_MAP_ACTION_LABEL,
 FINAL_DAILY_LOG_MAP_DESCRIPTION,
 FINAL_DAILY_LOG_MAP_TITLE,
 FINAL_DAILY_LOG_MAP_UNAVAILABLE_MESSAGE,
 summarizeFinalDailyLogMapError,
 triggerFinalDailyLogMapDownload
} from '../../utils/finalDailyLogMap'
import {
 fetchAssignmentFollowUpRecords,
 followUpContactTypeLabel,
 followUpParticipantLabel,
 followUpVisibilityLabel,
 type InternshipFollowUpRecord
} from '../../utils/followUpRecords'
import {
 assignmentOperationalStateColor,
 assignmentOperationalStateDescription,
 assignmentOperationalStateLabel,
 assignAssignmentLocation,
 assignAssignmentTutor,
 companyAssignmentStatusLabel,
 companyDailyLogStatusLabel,
 companyFinalEvaluationStatusLabel,
 fetchCompanyFinalEvaluation,
 fetchCompanyInternshipDetail,
 fetchCompanyLocationsList,
 fetchCompanySettings,
 fetchCompanyTutorsList,
 planningStatusColor,
 planningStatusLabel,
 removeAssignmentLocation,
 removeAssignmentTutor,
 saveCompanyFinalEvaluation,
 submitCompanyFinalEvaluation,
 summarizeCompanyResponseError,
 type CompanyFinalEvaluation,
 type CompanyFinalEvaluationPayload,
 type CompanyInternshipDetail,
 type CompanyLocationSummary,
 type CompanyTutorSummary
} from '../../utils/companyArea'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { confirmAction } = useSystemDialog()

const scoreFieldMeta = [
 { key: 'attendance_punctuality', label: 'Assiduidade e pontualidade' },
 { key: 'interpersonal_relationship', label: 'Relacionamento interpessoal' },
 { key: 'integration_company_culture', label: 'Integração na cultura da empresa' },
 { key: 'initiative', label: 'Capacidade de iniciativa' },
 { key: 'technical_domain', label: 'Domínio técnico' },
 { key: 'rigor_quality', label: 'Rigor, destreza e qualidade do trabalho' },
 { key: 'safety_rules', label: 'Aplicação das normas de segurança' },
 { key: 'technical_competences', label: 'Competências técnicas' },
 { key: 'report', label: 'Relatório' }
] as const

type FinalEvaluationFormState = {
 tutor_name: string
 tutor_phone: string
 orientador_name: string
 attendance_punctuality: string
 interpersonal_relationship: string
 integration_company_culture: string
 initiative: string
 technical_domain: string
 rigor_quality: string
 safety_rules: string
 technical_competences: string
 report: string
 observations: string
}

type HistoryDetailRow = {
 label: string
 value: string
}

type StageHistoryAction = {
 id: string
 occurredAt: string
 dateLabel: string
 timeLabel: string
 type: string
 title: string
 status: string
 actor: string
 details: HistoryDetailRow[]
}

const loading = ref(false)
const error = ref('')
const detail = ref<CompanyInternshipDetail | null>(null)
const detailTab = ref('overview')

const evaluation = ref<CompanyFinalEvaluation | null>(null)
const evaluationLoading = ref(false)
const evaluationAction = ref<'save' | 'submit' | ''>('')
const evaluationVisible = ref(false)
const evaluationError = ref('')
const evaluationSuccess = ref('')
const evaluationFieldErrors = ref<Record<string, string>>({})
const finalMapLoading = ref(false)
const finalMapError = ref('')
const followUpRecords = ref<InternshipFollowUpRecord[]>([])
const followUpLoading = ref(false)
const followUpError = ref('')
const historySearch = ref('')
const historyTypeFilter = ref('all')
const historyPage = ref(1)
const historyPageSize = ref(10)
const selectedHistoryAction = ref<StageHistoryAction | null>(null)
const historyDetailOpen = ref(false)

const assignmentId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const detailTabs = [
 { label: 'Visão geral', value: 'overview', icon: 'i-lucide-layout-dashboard' },
 { label: 'Tutoria', value: 'tutoring', icon: 'i-lucide-users' },
 { label: 'Diário', value: 'daily-log', icon: 'i-lucide-book-open-text' },
 { label: 'Avaliação', value: 'evaluation', icon: 'i-lucide-clipboard-check' },
 { label: 'Histórico', value: 'history', icon: 'i-lucide-history' }
]
const detailTabsUi = {
 trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}
const historyPageSizeOptions = [
 { label: '10', value: 10 },
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]
const planning = computed(() => detail.value?.planning_summary || null)
const internship = computed(() => detail.value?.internship || null)
const student = computed(() => detail.value?.student_profile || null)
const dailyLogSummary = computed(() => detail.value?.daily_log_summary || null)
const dailyLogEntries = computed(() => (detail.value?.daily_log_entries || []).slice(0, 10))
const hasMoreDailyLogEntries = computed(() => (detail.value?.daily_log_entries || []).length > 10)
const finalEvaluationSummary = computed(() => detail.value?.final_evaluation_summary || null)
const normalizedAssignmentStatus = computed(() => String(detail.value?.assignment_status || '').trim().toLowerCase())
const operationalState = computed(() => {
 const persisted = detail.value?.assignment_operational_state || 'institutional_company'
 if (
 usesTutors.value
 && !detail.value?.company_tutor_id
 && ['accepted', 'interruption_requested'].includes(normalizedAssignmentStatus.value)
 && persisted === 'institutional_company'
 ) {
 return 'needs_reassignment'
 }
 return persisted
})
const operationalStateLabel = computed(() => assignmentOperationalStateLabel(operationalState.value))
const operationalStateColor = computed(() => assignmentOperationalStateColor(operationalState.value))
const operationalStateDescription = computed(() => assignmentOperationalStateDescription(operationalState.value))
const needsTutorReassignment = computed(() => operationalState.value === 'needs_reassignment')
const hasOperationalInconsistency = computed(() => operationalState.value === 'orphaned')
const finalEvaluationStatus = computed(() => String(
 evaluation.value?.status || finalEvaluationSummary.value?.status || ''
).trim().toLowerCase())
const evaluationDelegatedToTutor = computed(() => Boolean(detail.value?.company_tutor_id))
const canStartFinalEvaluation = computed(() =>
 detail.value?.assignment_status === 'completed' && !evaluationDelegatedToTutor.value
)
const canOpenFinalDailyLogMap = computed(() => ['completed', 'closed_early'].includes(String(detail.value?.assignment_status || '').trim().toLowerCase()))
const finalEvaluationIsReadOnly = computed(() => ['submitted_by_company', 'reviewed_by_director', 'finalized'].includes(finalEvaluationStatus.value))
const displayedEvaluation = computed(() => evaluation.value)

const evaluationForm = reactive<FinalEvaluationFormState>(createEmptyEvaluationForm())

const tutorsList = ref<CompanyTutorSummary[]>([])
const locationsList = ref<CompanyLocationSummary[]>([])
const tutorSelection = ref<number | undefined>(undefined)
const locationSelection = ref<number | undefined>(undefined)
const tutorActionLoading = ref(false)
const locationActionLoading = ref(false)
const tutorError = ref('')
const locationError = ref('')
const usesTutors = ref(false)
const tutorChangeModalOpen = ref(false)
const tutorChangeMode = ref<'assign' | 'replace' | 'remove'>('assign')
const tutorChangeReason = ref('')
const tutorChangeNote = ref('')
const pendingTutorId = ref<number | undefined>(undefined)

const activeTutorOptions = computed(() =>
 (tutorsList.value || []).filter(t => t.is_active !== false)
)
const activeLocationOptions = computed(() =>
 (locationsList.value || []).filter(l => l.is_active !== false)
)
const selectedTutorForChange = computed(() =>
 activeTutorOptions.value.find(tutor => tutor.id === pendingTutorId.value)
)
const operationalHistory = computed(() => detail.value?.operational_responsibility_history || [])
const stageHistoryActions = computed<StageHistoryAction[]>(() => {
 const actions: StageHistoryAction[] = []

 if (detail.value?.proposed_at) {
 actions.push(makeHistoryAction({
 id: `assignment-proposed-${assignmentId.value}`,
 occurredAt: detail.value.proposed_at,
 type: 'Estágio',
 title: 'Proposta enviada ao aluno',
 status: companyAssignmentStatusLabel(detail.value.assignment_status),
 actor: 'Escola',
 details: [
 { label: 'Aluno', value: student.value?.full_name || '—' },
 { label: 'Curso', value: internship.value?.course_name || '—' },
 { label: 'Empresa', value: internship.value?.company_legal_name || internship.value?.company_name || '—' }
 ]
 }))
 }

 if (detail.value?.responded_at) {
 actions.push(makeHistoryAction({
 id: `assignment-response-${assignmentId.value}`,
 occurredAt: detail.value.responded_at,
 type: 'Estágio',
 title: 'Resposta do aluno',
 status: companyAssignmentStatusLabel(detail.value.assignment_status),
 actor: student.value?.full_name || 'Aluno',
 details: [
 { label: 'Estado', value: companyAssignmentStatusLabel(detail.value.assignment_status) },
 { label: 'Aluno', value: student.value?.full_name || '—' }
 ]
 }))
 }

 if (detail.value?.interruption_requested_at) {
 actions.push(makeHistoryAction({
 id: `assignment-interruption-request-${assignmentId.value}`,
 occurredAt: detail.value.interruption_requested_at,
 type: 'Interrupção',
 title: 'Pedido de interrupção',
 status: 'Pedido registado',
 actor: 'Empresa',
 details: [
 { label: 'Motivo', value: detail.value.interruption_reason || '—' }
 ]
 }))
 }

 if (detail.value?.interruption_decided_at) {
 actions.push(makeHistoryAction({
 id: `assignment-interruption-decision-${assignmentId.value}`,
 occurredAt: detail.value.interruption_decided_at,
 type: 'Interrupção',
 title: 'Decisão de interrupção',
 status: companyAssignmentStatusLabel(detail.value.assignment_status),
 actor: 'Escola',
 details: [
 { label: 'Nota da decisão', value: detail.value.interruption_decision_note || '—' }
 ]
 }))
 }

 for (const item of operationalHistory.value) {
 actions.push(makeHistoryAction({
 id: `responsibility-${item.id}`,
 occurredAt: item.effective_at || item.created_at || '',
 type: 'Responsabilidade',
 title: `${actorRoleLabel(item.previous_actor_role)} → ${actorRoleLabel(item.new_actor_role)}`,
 status: item.reason || 'Alteração registada',
 actor: item.changed_by_name || item.changed_by_email || 'Sistema',
 details: [
 { label: 'Responsável anterior', value: historyActorLabel(item.previous_actor_role, item.previous_company_tutor_name, item.previous_company_tutor_email) },
 { label: 'Novo responsável', value: historyActorLabel(item.new_actor_role, item.new_company_tutor_name, item.new_company_tutor_email) },
 { label: 'Motivo', value: item.reason || '—' },
 { label: 'Nota', value: item.note || '—' }
 ]
 }))
 }

 for (const item of followUpRecords.value) {
 actions.push(makeHistoryAction({
 id: `follow-up-${item.id}`,
 occurredAt: item.contact_date || item.created_at || '',
 type: 'Contacto',
 title: followUpContactTypeLabel(item.contact_type),
 status: followUpVisibilityLabel(item.visibility),
 actor: item.created_by_name || 'Escola',
 details: [
 { label: 'Resumo', value: item.summary || '—' },
 { label: 'Participantes', value: followUpParticipantLabel(item.participants) },
 { label: 'Próxima ação', value: item.next_steps || '—' },
 { label: 'Data prevista', value: item.follow_up_due_date || '—' }
 ]
 }))
 }

 for (const entry of dailyLogEntries.value) {
 actions.push(makeHistoryAction({
 id: `daily-log-${entry.id}`,
 occurredAt: entry.updated_at || entry.reviewed_at || entry.submitted_at || entry.entry_date || '',
 type: 'Diário',
 title: `Registo de ${formatDate(entry.entry_date)}`,
 status: companyDailyLogStatusLabel(entry.status),
 actor: student.value?.full_name || 'Aluno',
 details: [
 { label: 'Horas', value: `${entry.hours ?? 0} h` },
 { label: 'Atividades', value: entry.activities_summary || '—' },
 { label: 'Observações', value: entry.observations_by_student || '—' },
 { label: 'Evidências', value: String(entry.evidence_count ?? 0) }
 ]
 }))
 }

 if (finalEvaluationSummary.value?.status) {
 actions.push(makeHistoryAction({
 id: `final-evaluation-${assignmentId.value}`,
 occurredAt: finalEvaluationSummary.value.finalized_at || finalEvaluationSummary.value.company_submitted_at || '',
 type: 'Avaliação',
 title: 'Avaliação final',
 status: companyFinalEvaluationStatusLabel(finalEvaluationSummary.value.status),
 actor: detail.value?.company_tutor_name || 'Empresa',
 details: [
 { label: 'Estado', value: companyFinalEvaluationStatusLabel(finalEvaluationSummary.value.status) },
 { label: 'Classificação final', value: formatGrade(finalEvaluationSummary.value.final_grade) },
 { label: 'Submetida em', value: formatDate(finalEvaluationSummary.value.company_submitted_at, true) },
 { label: 'Finalizada em', value: formatDate(finalEvaluationSummary.value.finalized_at, true) }
 ]
 }))
 }

 return actions.sort((left, right) => comparableDate(right.occurredAt) - comparableDate(left.occurredAt))
})
const historyTypeOptions = computed(() => [
 { label: 'Todos os tipos', value: 'all' },
 ...Array.from(new Set(stageHistoryActions.value.map(item => item.type)))
 .sort((left, right) => left.localeCompare(right, 'pt'))
 .map(type => ({ label: type, value: type }))
])
const filteredHistoryActions = computed(() => {
 const query = historySearch.value.trim().toLowerCase()
 return stageHistoryActions.value.filter((item) => {
 if (historyTypeFilter.value !== 'all' && item.type !== historyTypeFilter.value) return false
 if (!query) return true
 const haystack = [
 item.dateLabel,
 item.timeLabel,
 item.type,
 item.title,
 item.status,
 item.actor,
 ...item.details.flatMap(row => [row.label, row.value])
 ].join(' ').toLowerCase()
 return haystack.includes(query)
 })
})
const historyTotalPages = computed(() => Math.max(1, Math.ceil(filteredHistoryActions.value.length / historyPageSize.value)))
const paginatedHistoryActions = computed(() => {
 const safePage = Math.min(historyPage.value, historyTotalPages.value)
 const start = (safePage - 1) * historyPageSize.value
 return filteredHistoryActions.value.slice(start, start + historyPageSize.value)
})
const tutorChangeTitle = computed(() => {
 if (tutorChangeMode.value === 'remove') return 'Remover tutor?'
 if (tutorChangeMode.value === 'replace') return 'Substituir tutor responsável?'
 return 'Atribuir tutor?'
})
const tutorChangeDescription = computed(() => {
 if (tutorChangeMode.value === 'remove') {
 return 'Ao remover o tutor, a empresa institucional volta a assumir a operação diária até ser atribuído novo tutor.'
 }
 if (tutorChangeMode.value === 'replace') {
 return 'Vai substituir o tutor responsável. O novo tutor passará a acompanhar este estágio.'
 }
 return 'Este estágio já se encontra em curso. Ao atribuir este tutor, as pendências da plataforma passam para ele. O histórico anterior mantém-se.'
})

function primeTutorSelection() {
 tutorSelection.value = detail.value?.company_tutor_id ?? tutorSelection.value
 if (!tutorSelection.value && activeTutorOptions.value.length === 1) {
 tutorSelection.value = activeTutorOptions.value[0].id
 }
}

function createEmptyEvaluationForm(): FinalEvaluationFormState {
 return {
 tutor_name: '',
 tutor_phone: '',
 orientador_name: '',
 attendance_punctuality: '',
 interpersonal_relationship: '',
 integration_company_culture: '',
 initiative: '',
 technical_domain: '',
 rigor_quality: '',
 safety_rules: '',
 technical_competences: '',
 report: '',
 observations: ''
 }
}

function formatDate(value?: string | null, withTime = false) {
 if (!value) return '—'
 const date = new Date(value)
 if (Number.isNaN(date.getTime())) return value
 return withTime ? date.toLocaleString('pt-PT') : date.toLocaleDateString('pt-PT')
}

function comparableDate(value?: string | null) {
 if (!value) return 0
 const date = new Date(value)
 return Number.isNaN(date.getTime()) ? 0 : date.getTime()
}

function makeHistoryAction(input: Omit<StageHistoryAction, 'dateLabel' | 'timeLabel'>): StageHistoryAction {
 const date = input.occurredAt ? new Date(input.occurredAt) : null
 const validDate = date && !Number.isNaN(date.getTime())
 return {
 ...input,
 dateLabel: validDate ? date.toLocaleDateString('pt-PT') : '—',
 timeLabel: validDate ? date.toLocaleTimeString('pt-PT', { hour: '2-digit', minute: '2-digit' }) : '—'
 }
}

function openHistoryDetail(action: StageHistoryAction) {
 selectedHistoryAction.value = action
 historyDetailOpen.value = true
}

function actorRoleLabel(value?: string | null) {
 return value === 'company_tutor' ? 'Tutor' : 'Empresa'
}

function historyActorLabel(role?: string | null, tutorName?: string | null, tutorEmail?: string | null) {
 if (role === 'company_tutor') {
 return tutorName || tutorEmail || 'Tutor'
 }
 return 'Empresa institucional'
}

function formatHours(value?: number | null) {
 const hours = Number(value || 0)
 return `${hours} h`
}

function formatMinutesAsHours(value?: number | null) {
 if (value == null) return '—'
 const minutes = Number(value)
 const hours = minutes / 60
 return `${Number.isInteger(hours) ? hours : hours.toFixed(2).replace(/\.00$/, '')} horas`
}

function formatGrade(value?: string | number | null) {
 if (value == null || value === '') return '—'
 const grade = Number(value)
 if (!Number.isFinite(grade)) return String(value)
 return grade.toFixed(2)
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

function finalEvaluationStatusColor(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'draft') return 'warning'
 if (normalized === 'submitted_by_company') return 'primary'
 if (normalized === 'reviewed_by_director') return 'neutral'
 if (normalized === 'finalized') return 'success'
 return 'neutral'
}

function resetEvaluationMessages() {
 evaluationError.value = ''
 evaluationSuccess.value = ''
 evaluationFieldErrors.value = {}
}

function resetFinalMapError() {
 finalMapError.value = ''
}

function fillEvaluationForm(data: CompanyFinalEvaluation) {
 evaluationForm.tutor_name = data.tutor_name || ''
 evaluationForm.tutor_phone = data.tutor_phone || ''
 evaluationForm.orientador_name = data.orientador_name || ''
 evaluationForm.attendance_punctuality = data.attendance_punctuality == null ? '' : String(data.attendance_punctuality)
 evaluationForm.interpersonal_relationship = data.interpersonal_relationship == null ? '' : String(data.interpersonal_relationship)
 evaluationForm.integration_company_culture = data.integration_company_culture == null ? '' : String(data.integration_company_culture)
 evaluationForm.initiative = data.initiative == null ? '' : String(data.initiative)
 evaluationForm.technical_domain = data.technical_domain == null ? '' : String(data.technical_domain)
 evaluationForm.rigor_quality = data.rigor_quality == null ? '' : String(data.rigor_quality)
 evaluationForm.safety_rules = data.safety_rules == null ? '' : String(data.safety_rules)
 evaluationForm.technical_competences = data.technical_competences == null ? '' : String(data.technical_competences)
 evaluationForm.report = data.report == null ? '' : String(data.report)
 evaluationForm.observations = data.observations || ''
}

function normalizeScoreValue(value: string) {
 const trimmed = String(value || '').trim()
 if (!trimmed) return null
 const numeric = Number(trimmed)
 if (!Number.isFinite(numeric)) return Number.NaN
 return numeric
}

function validateEvaluationForm(options: { requireOrientador?: boolean } = {}) {
 const errors: Record<string, string> = {}
 if (!evaluationForm.tutor_name.trim()) {
 errors.tutor_name = 'Indique o nome do tutor.'
 }
 if (options.requireOrientador && !evaluationForm.orientador_name.trim()) {
 errors.orientador_name = 'Indique o nome do orientador.'
 }

 for (const field of scoreFieldMeta) {
 const value = normalizeScoreValue(evaluationForm[field.key])
 if (value == null) {
 errors[field.key] = 'Indique uma classificação entre 0 e 20.'
 continue
 }
 if (!Number.isFinite(value) || value < 0 || value > 20) {
 errors[field.key] = 'A classificação tem de estar entre 0 e 20.'
 }
 }

 evaluationFieldErrors.value = errors
 return Object.keys(errors).length === 0
}

function buildEvaluationPayload(): CompanyFinalEvaluationPayload {
 return {
 tutor_name: evaluationForm.tutor_name.trim(),
 tutor_phone: evaluationForm.tutor_phone.trim(),
 orientador_name: evaluationForm.orientador_name.trim(),
 attendance_punctuality: Number(evaluationForm.attendance_punctuality),
 interpersonal_relationship: Number(evaluationForm.interpersonal_relationship),
 integration_company_culture: Number(evaluationForm.integration_company_culture),
 initiative: Number(evaluationForm.initiative),
 technical_domain: Number(evaluationForm.technical_domain),
 rigor_quality: Number(evaluationForm.rigor_quality),
 safety_rules: Number(evaluationForm.safety_rules),
 technical_competences: Number(evaluationForm.technical_competences),
 report: Number(evaluationForm.report),
 observations: evaluationForm.observations.trim()
 }
}

async function loadFinalEvaluation(forceVisible = false) {
 if (!auth.state.accessToken || !assignmentId.value || !finalEvaluationSummary.value) return
 evaluationLoading.value = true
 evaluationError.value = ''

 try {
 const data = await fetchCompanyFinalEvaluation(auth.state.accessToken, assignmentId.value)
 evaluation.value = data
 fillEvaluationForm(data)
 evaluationVisible.value = forceVisible || data.status === 'draft' || finalEvaluationIsReadOnly.value
 } catch (caught) {
 evaluation.value = null
 evaluationVisible.value = forceVisible
 evaluationError.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível carregar a avaliação final.'
 )
 } finally {
 evaluationLoading.value = false
 }
}

async function syncFinalEvaluation(forceVisible = false) {
 resetEvaluationMessages()

 if (!finalEvaluationSummary.value) {
 evaluation.value = null
 fillEvaluationForm(createEmptyEvaluationForm() as unknown as CompanyFinalEvaluation)
 evaluationVisible.value = forceVisible
 return
 }

 await loadFinalEvaluation(forceVisible)
}

async function loadDetail(options: { preserveEditor?: boolean } = {}) {
 if (!auth.state.accessToken || !assignmentId.value) return
 loading.value = true
 error.value = ''

 try {
 detail.value = await fetchCompanyInternshipDetail(auth.state.accessToken, assignmentId.value)
 await syncFinalEvaluation(options.preserveEditor && evaluationVisible.value)
 tutorSelection.value = detail.value?.company_tutor_id ?? undefined
 locationSelection.value = detail.value?.company_location_id ?? undefined
 primeTutorSelection()
 } catch (caught) {
 detail.value = null
 error.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível carregar o acompanhamento do estágio.'
 )
 } finally {
 loading.value = false
 }
}

async function loadTutorAndLocationOptions() {
 if (!auth.state.accessToken) return
 try {
 const [tutors, locations, settings] = await Promise.all([
 fetchCompanyTutorsList(auth.state.accessToken),
 fetchCompanyLocationsList(auth.state.accessToken),
 fetchCompanySettings(auth.state.accessToken)
 ])
 tutorsList.value = tutors
 locationsList.value = locations
 usesTutors.value = settings.uses_tutors === true
 primeTutorSelection()
 } catch {
 // Silent fallback — UI shows empty selectors.
 }
}

function openTutorChangeModal(mode: 'assign' | 'replace' | 'remove') {
 tutorError.value = ''
 tutorChangeReason.value = ''
 tutorChangeNote.value = ''
 tutorChangeMode.value = mode
 pendingTutorId.value = mode === 'remove' ? undefined : tutorSelection.value
 if (mode !== 'remove' && !pendingTutorId.value) {
 tutorError.value = 'Seleciona um tutor.'
 return
 }
 tutorChangeModalOpen.value = true
}

function closeTutorChangeModal() {
 if (tutorActionLoading.value) return
 tutorChangeModalOpen.value = false
 tutorChangeReason.value = ''
 tutorChangeNote.value = ''
 pendingTutorId.value = undefined
}

async function confirmTutorChange() {
 if (!auth.state.accessToken || !assignmentId.value || tutorActionLoading.value) return
 if (tutorChangeMode.value !== 'remove' && !pendingTutorId.value) {
 tutorError.value = 'Seleciona um tutor.'
 return
 }
 if (tutorChangeMode.value === 'remove' && !tutorChangeReason.value.trim()) {
 tutorError.value = 'Indica o motivo para remover o tutor.'
 return
 }
 tutorActionLoading.value = true
 tutorError.value = ''
 try {
 if (tutorChangeMode.value === 'remove') {
 detail.value = await removeAssignmentTutor(assignmentId.value, auth.state.accessToken, {
 reason: tutorChangeReason.value.trim(),
 note: tutorChangeNote.value.trim()
 })
 tutorSelection.value = undefined
 } else if (pendingTutorId.value) {
 detail.value = await assignAssignmentTutor(assignmentId.value, pendingTutorId.value, auth.state.accessToken, {
 reason: tutorChangeReason.value.trim(),
 note: tutorChangeNote.value.trim()
 })
 tutorSelection.value = detail.value?.company_tutor_id ?? undefined
 }
 tutorChangeModalOpen.value = false
 tutorChangeReason.value = ''
 tutorChangeNote.value = ''
 pendingTutorId.value = undefined
 } catch (caught) {
 tutorError.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 tutorChangeMode.value === 'remove' ? 'Não foi possível remover o tutor.' : 'Não foi possível atribuir o tutor.'
 )
 } finally {
 tutorActionLoading.value = false
 }
}

async function handleAssignLocation() {
 if (!auth.state.accessToken || !assignmentId.value || locationActionLoading.value) return
 if (!locationSelection.value) {
 locationError.value = 'Seleciona uma unidade.'
 return
 }
 locationActionLoading.value = true
 locationError.value = ''
 try {
 detail.value = await assignAssignmentLocation(assignmentId.value, locationSelection.value, auth.state.accessToken)
 locationSelection.value = detail.value?.company_location_id ?? undefined
 } catch (caught) {
 locationError.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível atribuir a unidade.'
 )
 } finally {
 locationActionLoading.value = false
 }
}

async function handleRemoveLocation() {
 if (!auth.state.accessToken || !assignmentId.value || locationActionLoading.value) return
 locationActionLoading.value = true
 locationError.value = ''
 try {
 detail.value = await removeAssignmentLocation(assignmentId.value, auth.state.accessToken)
 locationSelection.value = undefined
 } catch (caught) {
 locationError.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível remover a unidade.'
 )
 } finally {
 locationActionLoading.value = false
 }
}

function startFinalEvaluation() {
 resetEvaluationMessages()
 evaluation.value = null
 Object.assign(evaluationForm, createEmptyEvaluationForm())
 evaluationVisible.value = true
}

async function saveDraftFinalEvaluation() {
 if (!auth.state.accessToken || !assignmentId.value || evaluationAction.value) return
 resetEvaluationMessages()
 if (!validateEvaluationForm()) return

 evaluationAction.value = 'save'
 try {
 const saved = await saveCompanyFinalEvaluation(auth.state.accessToken, assignmentId.value, buildEvaluationPayload())
 evaluation.value = saved
 fillEvaluationForm(saved)
 evaluationVisible.value = true
 evaluationSuccess.value = 'Rascunho guardado com sucesso.'
 await loadDetail({ preserveEditor: true })
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível guardar a avaliação final.'
 )
 evaluationError.value = parsed.formError
 evaluationFieldErrors.value = parsed.fieldErrors
 } finally {
 evaluationAction.value = ''
 }
}

async function submitFinalEvaluationFlow() {
 if (!auth.state.accessToken || !assignmentId.value || evaluationAction.value) return
 resetEvaluationMessages()
 if (!validateEvaluationForm({ requireOrientador: true })) return
 const confirmed = await confirmAction({
 title: 'Submeter avaliação final?',
 description: 'Depois de submetida, deixa de poder editá-la.',
 confirmLabel: 'Submeter avaliação',
 color: 'success'
 })
 if (!confirmed) {
 return
 }

 evaluationAction.value = 'submit'
 try {
 let currentEvaluation = evaluation.value
 if (!currentEvaluation || currentEvaluation.status !== 'draft') {
 currentEvaluation = await saveCompanyFinalEvaluation(auth.state.accessToken, assignmentId.value, buildEvaluationPayload())
 evaluation.value = currentEvaluation
 fillEvaluationForm(currentEvaluation)
 } else {
 currentEvaluation = await saveCompanyFinalEvaluation(auth.state.accessToken, assignmentId.value, buildEvaluationPayload())
 evaluation.value = currentEvaluation
 fillEvaluationForm(currentEvaluation)
 }

 const submitted = await submitCompanyFinalEvaluation(auth.state.accessToken, assignmentId.value)
 evaluation.value = submitted
 evaluationVisible.value = true
 evaluationSuccess.value = 'Avaliação submetida com sucesso.'
 await loadDetail()
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível submeter a avaliação final.'
 )
 evaluationError.value = parsed.formError
 evaluationFieldErrors.value = parsed.fieldErrors
 } finally {
 evaluationAction.value = ''
 }
}

async function openFinalDailyLogMap() {
 if (!auth.state.accessToken || !assignmentId.value || finalMapLoading.value || !canOpenFinalDailyLogMap.value) return

 resetFinalMapError()
 finalMapLoading.value = true
 try {
 const file = await downloadFinalDailyLogMapPdf(auth.state.accessToken, assignmentId.value)
 triggerFinalDailyLogMapDownload(file, assignmentId.value)
 } catch (caught) {
 finalMapError.value = summarizeFinalDailyLogMapError(caught, 'Não foi possível abrir o PDF do mapa final dos sumários.')
 } finally {
 finalMapLoading.value = false
 }
}

async function loadFollowUpRecords() {
 if (!auth.state.accessToken || !assignmentId.value) return
 followUpLoading.value = true
 followUpError.value = ''
 try {
 followUpRecords.value = await fetchAssignmentFollowUpRecords(auth.state.accessToken, assignmentId.value)
 } catch (caught) {
 followUpRecords.value = []
 followUpError.value = summarizeCompanyResponseError(caught, 'Não foi possível carregar os registos de acompanhamento.')
 } finally {
 followUpLoading.value = false
 }
}

const finalDaysLabel = computed(() => {
 const days = (planning.value?.final_days || []).filter(day => day.is_active)
 return days.length ? days.map(day => weekdayLabel(day.weekday)).join(', ') : '—'
})

watch([historySearch, historyTypeFilter, historyPageSize], () => {
 historyPage.value = 1
})

watch(historyTotalPages, (total) => {
 if (historyPage.value > total) historyPage.value = total
})

onMounted(async () => {
 await Promise.all([loadDetail(), loadTutorAndLocationOptions(), loadFollowUpRecords()])
})
</script>

<template>
 <UDashboardPanel id="company-assignment-detail">
 <template #header>
 <UDashboardNavbar title="Área da empresa">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">Acompanhamento do estágio</h1>
 <p class="text-sm text-toned">Informação do estágio deste aluno na empresa.</p>
 </div>

 <UButton
 label="Voltar"
 color="neutral"
 variant="outline"
 icon="i-lucide-arrow-left"
 @click="router.push('/company/assignments')"
 />
 </div>

 <UAlert
 v-if="error"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="error"
 />

 <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
 A carregar estágio...
 </div>

 <template v-else-if="detail">
 <UPageCard variant="subtle">
 <template #body>
 <div class="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
 <div class="space-y-2">
 <div class="flex flex-wrap items-center gap-2">
 <h2 class="text-xl font-semibold text-highlighted">{{ student?.full_name || 'Aluno' }}</h2>
 <UBadge :color="operationalStateColor" variant="subtle">{{ operationalStateLabel }}</UBadge>
 <UBadge color="neutral" variant="subtle">{{ companyAssignmentStatusLabel(detail.assignment_status) }}</UBadge>
 </div>
 <p class="text-sm text-toned">
 {{ student?.email || '—' }} · {{ internship?.course_name || '—' }} · {{ student?.class_group || '—' }}
 </p>
 </div>
 <div class="grid gap-3 text-sm sm:grid-cols-3 lg:min-w-xl">
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
 <p class="text-toned">Tutor</p>
 <p class="mt-1 font-medium text-highlighted">{{ detail.company_tutor_name || 'Não atribuído' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
 <p class="text-toned">Unidade</p>
 <p class="mt-1 font-medium text-highlighted">{{ detail.company_location_name || 'Não definida' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3">
 <p class="text-toned">Diário</p>
 <p class="mt-1 font-medium text-highlighted">{{ companyDailyLogStatusLabel(dailyLogSummary?.status) }}</p>
 </div>
 </div>
 </div>
 </template>
 </UPageCard>

 <UTabs
 v-model="detailTab"
 :items="detailTabs"
 :content="false"
 :ui="detailTabsUi"
 class="w-full"
 />

 <div
 v-if="['overview', 'tutoring'].includes(detailTab)"
 class="grid gap-4 lg:grid-cols-2"
 >
 <UPageCard v-if="detailTab === 'overview'" title="Identificação" icon="i-lucide-id-card" variant="subtle">
 <template #body>
 <div class="grid gap-2 text-sm">
 <p><span class="font-medium text-highlighted">Nome do aluno:</span> {{ student?.full_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Correio eletrónico:</span> {{ student?.email || '—' }}</p>
 <p><span class="font-medium text-highlighted">Curso:</span> {{ internship?.course_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Turma:</span> {{ student?.class_group || '—' }}</p>
 <p><span class="font-medium text-highlighted">Ano de escolaridade:</span> {{ student?.curricular_year || '—' }}</p>
 <p><span class="font-medium text-highlighted">Empresa:</span> {{ internship?.company_legal_name || internship?.company_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Estado do estágio:</span> {{ companyAssignmentStatusLabel(detail.assignment_status) }}</p>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="detailTab === 'tutoring'" title="Responsabilidade" icon="i-lucide-users" variant="subtle">
 <template #body>
 <div class="space-y-4 text-sm">
 <UAlert
 v-if="!usesTutors"
 color="info"
 variant="soft"
 icon="i-lucide-info"
 title="A empresa acompanha diretamente este estágio."
 description="A tutoria não está ativa para esta empresa; não é necessária reatribuição de tutor."
 />

 <UAlert
 v-else-if="!activeTutorOptions.length"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 title="Ainda não tem tutores ativos."
 description="Convide ou ative tutores antes de delegar este estágio."
 >
 <template #actions>
 <UButton color="primary" label="Convidar tutor" @click="router.push('/company/tutor-invites')" />
 </template>
 </UAlert>

 <div class="rounded-xl border border-default bg-elevated/20 px-4 py-3">
 <div class="flex flex-wrap items-start justify-between gap-3">
 <div class="space-y-1">
 <p class="font-medium text-highlighted">Estado</p>
 <p class="text-toned">{{ operationalStateDescription }}</p>
 </div>
 <UBadge :color="operationalStateColor" variant="subtle">
 {{ operationalStateLabel }}
 </UBadge>
 </div>
 <div class="mt-3 grid gap-2 md:grid-cols-3">
 <p><span class="font-medium text-highlighted">Empresa:</span> {{ internship?.company_legal_name || internship?.company_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Tutor atual:</span> {{ detail.company_tutor_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Unidade:</span> {{ detail.company_location_name || '—' }}</p>
 </div>
 </div>

 <UAlert
 v-if="needsTutorReassignment"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 title="Este estágio está sem tutor."
 description="A empresa mantém a responsabilidade institucional. Atribua um tutor ativo para encaminhar as pendências da plataforma."
 />

 <UAlert
 v-if="hasOperationalInconsistency"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 title="Inconsistência"
 description="O tutor associado não é válido para este estágio. Reveja a estágio ou contacte a escola."
 />

 <div class="space-y-2">
 <p class="font-medium text-highlighted">Tutor da empresa</p>
 <p v-if="detail.company_tutor_name">
 <span class="font-medium">{{ detail.company_tutor_name }}</span>
 <span v-if="detail.company_tutor_email" class="text-muted"> · {{ detail.company_tutor_email }}</span>
 </p>
 <p v-else class="text-muted">Nenhum tutor atribuído.</p>
 <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
 <USelect
 v-model="tutorSelection"
 :items="activeTutorOptions.map((t) => ({ label: `${t.name || t.email || 'Tutor'}`, value: t.id }))"
 placeholder="Selecionar tutor"
 class="sm:flex-1"
 :disabled="!usesTutors || !activeTutorOptions.length"
 />
 <div class="flex gap-2">
 <UButton
 size="sm"
 color="primary"
 :loading="tutorActionLoading"
 :disabled="!usesTutors || !tutorSelection"
 @click="openTutorChangeModal(detail.company_tutor_id ? 'replace' : 'assign')"
 >
 {{ detail.company_tutor_id ? 'Substituir' : 'Atribuir' }}
 </UButton>
 <UButton
 size="sm"
 variant="ghost"
 color="error"
 :loading="tutorActionLoading"
 :disabled="!detail.company_tutor_id"
 @click="openTutorChangeModal('remove')"
 >
 Remover
 </UButton>
 </div>
 </div>
 <p v-if="tutorError" class="text-sm text-red-600">{{ tutorError }}</p>
 </div>

 <UDivider />

 <div class="space-y-2">
 <p class="font-medium text-highlighted">Unidade da empresa</p>
 <p v-if="detail.company_location_name">
 <span class="font-medium">{{ detail.company_location_name }}</span>
 </p>
 <p v-else class="text-muted">Nenhuma unidade atribuída.</p>
 <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
 <USelect
 v-model="locationSelection"
 :items="activeLocationOptions.map((l) => ({ label: l.name, value: l.id }))"
 placeholder="Selecionar unidade"
 class="sm:flex-1"
 :disabled="!usesTutors"
 />
 <div class="flex gap-2">
 <UButton
 size="sm"
 color="primary"
 :loading="locationActionLoading"
 :disabled="!usesTutors || !locationSelection"
 @click="handleAssignLocation"
 >
 Atribuir
 </UButton>
 <UButton
 size="sm"
 variant="ghost"
 color="error"
 :loading="locationActionLoading"
 :disabled="!detail.company_location_id"
 @click="handleRemoveLocation"
 >
 Remover
 </UButton>
 </div>
 </div>
 <p v-if="locationError" class="text-sm text-red-600">{{ locationError }}</p>
 </div>

 <UAlert
 v-if="detail.company_tutor_id"
 color="info"
 variant="soft"
 icon="i-lucide-info"
 title="A operação diária está delegada ao tutor."
 description="A empresa institucional mantém visibilidade e recebe notificações informativas. Diários e avaliação final são da responsabilidade do tutor."
 />
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="detailTab === 'overview'" title="Planeamento do estágio" icon="i-lucide-calendar-range" variant="subtle">
 <template #body>
 <div class="space-y-3 text-sm">
 <UBadge :color="planningStatusColor(planning?.planning_readiness?.status)" variant="subtle">
 {{ planningStatusLabel(planning?.planning_readiness?.status) }}
 </UBadge>
 <p><span class="font-medium text-highlighted">Função:</span> {{ planning?.role || internship?.title || '—' }}</p>
 <p><span class="font-medium text-highlighted">Início:</span> {{ formatDate(planning?.start_date) }}</p>
 <p><span class="font-medium text-highlighted">Fim:</span> {{ formatDate(planning?.end_date) }}</p>
 <p><span class="font-medium text-highlighted">Dias planeados:</span> {{ finalDaysLabel }}</p>
 <p><span class="font-medium text-highlighted">Horário final:</span> {{ planning?.final_time_start || '—' }} - {{ planning?.final_time_end || '—' }}</p>
 <p><span class="font-medium text-highlighted">Pausa:</span> {{ planning?.final_break_minutes ?? 0 }} min</p>
 <p><span class="font-medium text-highlighted">Carga diária prevista:</span> {{ formatMinutesAsHours(planning?.final_total_minutes) }}</p>
 <p><span class="font-medium text-highlighted">Carga horária obrigatória:</span> {{ formatMinutesAsHours(planning?.required_total_minutes) }}</p>
 </div>
 </template>
 </UPageCard>
 </div>

 <UPageCard v-if="detailTab === 'history'" title="Histórico do estágio" icon="i-lucide-history" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <UAlert v-if="followUpError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="followUpError" />
 <div v-if="followUpLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
 A carregar movimentos do estágio...
 </div>
 <template v-else>
 <div class="grid gap-3 lg:grid-cols-[minmax(260px,1fr)_220px_180px]">
 <UFormField label="Pesquisar">
 <UInput v-model="historySearch" icon="i-lucide-search" placeholder="Pesquisar no histórico" />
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
 <th class="w-[13%] px-4 py-3 text-left font-medium text-toned">Data</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Hora</th>
 <th class="w-[15%] px-4 py-3 text-left font-medium text-toned">Tipo</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Movimento</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Responsável</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!filteredHistoryActions.length">
 <td colspan="7" class="px-4 py-6 text-center text-toned">Não existem movimentos para os filtros selecionados.</td>
 </tr>
 <tr v-for="item in paginatedHistoryActions" :key="item.id">
 <td class="px-4 py-3 text-toned">{{ item.dateLabel }}</td>
 <td class="px-4 py-3 text-toned">{{ item.timeLabel }}</td>
 <td class="px-4 py-3 text-toned">{{ item.type }}</td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.title" /></td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.status" /></td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.actor" /></td>
 <td class="px-4 py-3">
 <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openHistoryDetail(item)" />
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">{{ filteredHistoryActions.length }} movimento(s) encontrado(s).</p>
 <UPagination
 :page="historyPage"
 :items-per-page="historyPageSize"
 :total="filteredHistoryActions.length"
 :sibling-count="1"
 show-edges
 @update:page="historyPage = Math.min($event, historyTotalPages)"
 />
 </div>
 </template>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="detailTab === 'daily-log'" title="Resumo de acompanhamento" icon="i-lucide-chart-column" variant="subtle">
 <template #body>
 <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Dias esperados</p>
 <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.expected_days_count ?? 0 }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Dias submetidos</p>
 <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.submitted_expected_days_count ?? 0 }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Dias aprovados</p>
 <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.approved_expected_days_count ?? 0 }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Dias em falta</p>
 <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.missing_expected_days_count ?? 0 }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Horas aprovadas</p>
 <p class="mt-2 text-2xl font-semibold text-highlighted">{{ formatHours(dailyLogSummary?.approved_hours) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Horas submetidas</p>
 <p class="mt-2 text-2xl font-semibold text-highlighted">{{ formatHours(dailyLogSummary?.submitted_hours) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Horas em falta</p>
 <p class="mt-2 text-2xl font-semibold text-highlighted">{{ formatHours(dailyLogSummary?.remaining_hours) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Estado do diário</p>
 <p class="mt-2 text-lg font-semibold text-highlighted">{{ companyDailyLogStatusLabel(dailyLogSummary?.status) }}</p>
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="detailTab === 'evaluation'" title="Avaliação Final" icon="i-lucide-clipboard-check" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="evaluationError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="evaluationError"
 />
 <UAlert
 v-if="evaluationSuccess"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="evaluationSuccess"
 />

 <div v-if="evaluationLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
 A carregar avaliação final...
 </div>

 <template v-else-if="!finalEvaluationSummary && !evaluationVisible">
 <div class="rounded-xl border border-dashed border-default px-5 py-6">
 <div class="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
 <div class="space-y-1">
 <p class="font-medium text-highlighted">Ainda não existe avaliação final.</p>
 <p v-if="evaluationDelegatedToTutor" class="text-sm text-toned">
 A submissão da avaliação final está delegada ao tutor
 <strong>{{ detail.company_tutor_name || 'da empresa' }}</strong>.
 A empresa institucional será notificada quando ele submeter.
 </p>
 <p v-else class="text-sm text-toned">
 Depois da conclusão do estágio, a empresa pode preencher e submeter a avaliação final do aluno.
 </p>
 </div>

 <UButton
 label="Preencher avaliação"
 icon="i-lucide-file-pen-line"
 :disabled="!canStartFinalEvaluation"
 @click="startFinalEvaluation"
 />
 </div>
 </div>
 </template>

 <template v-else-if="finalEvaluationIsReadOnly && displayedEvaluation">
 <div class="space-y-4">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div class="space-y-1">
 <p class="font-medium text-highlighted">
 {{ companyFinalEvaluationStatusLabel(displayedEvaluation.status) }}
 </p>
 <p class="text-sm text-toned">
 A avaliação está em modo de consulta e já não pode ser editada pela empresa.
 </p>
 </div>

 <UBadge :color="finalEvaluationStatusColor(displayedEvaluation.status)" variant="subtle">
 {{ companyFinalEvaluationStatusLabel(displayedEvaluation.status) }}
 </UBadge>
 </div>

 <div class="grid gap-4 lg:grid-cols-2">
 <div class="space-y-2 rounded-xl border border-default px-4 py-4 text-sm">
 <p><span class="font-medium text-highlighted">Tutor:</span> {{ displayedEvaluation.tutor_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Telefone do tutor:</span> {{ displayedEvaluation.tutor_phone || '—' }}</p>
 <p><span class="font-medium text-highlighted">Orientador:</span> {{ displayedEvaluation.orientador_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Submetida em:</span> {{ formatDate(displayedEvaluation.company_submitted_at, true) }}</p>
 <p><span class="font-medium text-highlighted">Finalizada em:</span> {{ formatDate(displayedEvaluation.finalized_at, true) }}</p>
 </div>

 <div class="grid gap-3 rounded-xl border border-default px-4 py-4 sm:grid-cols-3">
 <div class="rounded-lg bg-elevated/40 px-3 py-3 text-sm">
 <p class="font-medium text-highlighted">Média das atitudes</p>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatGrade(displayedEvaluation.attitudes_average) }}</p>
 </div>
 <div class="rounded-lg bg-elevated/40 px-3 py-3 text-sm">
 <p class="font-medium text-highlighted">Média dos conhecimentos e capacidades</p>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatGrade(displayedEvaluation.knowledge_capabilities_average) }}</p>
 </div>
 <div class="rounded-lg bg-elevated/40 px-3 py-3 text-sm">
 <p class="font-medium text-highlighted">Classificação final</p>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatGrade(displayedEvaluation.final_grade) }}</p>
 </div>
 </div>
 </div>

 <div class="grid gap-4 lg:grid-cols-2">
 <div class="space-y-3 rounded-xl border border-default px-4 py-4 text-sm">
 <p class="font-medium text-highlighted">Atitudes</p>
 <p><span class="font-medium text-highlighted">Assiduidade e pontualidade:</span> {{ displayedEvaluation.attendance_punctuality ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Relacionamento interpessoal:</span> {{ displayedEvaluation.interpersonal_relationship ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Integração na cultura da empresa:</span> {{ displayedEvaluation.integration_company_culture ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Capacidade de iniciativa:</span> {{ displayedEvaluation.initiative ?? '—' }}</p>
 </div>

 <div class="space-y-3 rounded-xl border border-default px-4 py-4 text-sm">
 <p class="font-medium text-highlighted">Conhecimentos e capacidades</p>
 <p><span class="font-medium text-highlighted">Domínio técnico:</span> {{ displayedEvaluation.technical_domain ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Rigor, destreza e qualidade do trabalho:</span> {{ displayedEvaluation.rigor_quality ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Aplicação das normas de segurança:</span> {{ displayedEvaluation.safety_rules ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Competências técnicas:</span> {{ displayedEvaluation.technical_competences ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Relatório:</span> {{ displayedEvaluation.report ?? '—' }}</p>
 </div>
 </div>

 <div class="rounded-xl border border-default px-4 py-4 text-sm">
 <p class="font-medium text-highlighted">Observações</p>
 <p class="mt-2 whitespace-pre-line text-toned">{{ displayedEvaluation.observations || 'Sem observações.' }}</p>
 </div>
 </div>
 </template>

 <template v-else-if="evaluationVisible">
 <div class="space-y-4">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div class="space-y-1">
 <p class="font-medium text-highlighted">Preenchimento da avaliação final</p>
 <p class="text-sm text-toned">
 Guarde em rascunho enquanto trabalha e submeta apenas quando todos os dados estiverem confirmados.
 </p>
 </div>

 <UBadge :color="finalEvaluationStatusColor(finalEvaluationStatus)" variant="subtle">
 {{ companyFinalEvaluationStatusLabel(finalEvaluationStatus || 'draft') }}
 </UBadge>
 </div>

 <div class="grid gap-4 md:grid-cols-3">
 <UFormField label="Nome do tutor" required :error="evaluationFieldErrors.tutor_name">
 <UInput v-model="evaluationForm.tutor_name" placeholder="Nome do tutor na empresa" />
 </UFormField>
 <UFormField label="Telefone do tutor" :error="evaluationFieldErrors.tutor_phone">
 <UInput v-model="evaluationForm.tutor_phone" placeholder="Opcional" />
 </UFormField>
 <UFormField label="Nome do orientador" :error="evaluationFieldErrors.orientador_name">
 <UInput v-model="evaluationForm.orientador_name" placeholder="Professor orientador" />
 </UFormField>
 </div>

 <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
 <UFormField
 v-for="field in scoreFieldMeta"
 :key="field.key"
 :label="field.label"
 required
 :error="evaluationFieldErrors[field.key]"
 >
 <UInput
 v-model="evaluationForm[field.key]"
 type="number"
 min="0"
 max="20"
 step="1"
 placeholder="0 a 20"
 />
 </UFormField>
 </div>

 <UFormField label="Observações" :error="evaluationFieldErrors.observations">
 <UTextarea
 v-model="evaluationForm.observations"
 :rows="4"
 placeholder="Observações finais sobre o desempenho do aluno."
 />
 </UFormField>

 <div v-if="displayedEvaluation" class="grid gap-3 md:grid-cols-3">
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Média das atitudes</p>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatGrade(displayedEvaluation.attitudes_average) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Média dos conhecimentos e capacidades</p>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatGrade(displayedEvaluation.knowledge_capabilities_average) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
 <p class="font-medium text-highlighted">Classificação final</p>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatGrade(displayedEvaluation.final_grade) }}</p>
 </div>
 </div>

 <div class="flex flex-wrap justify-end gap-2">
 <UButton
 label="Guardar rascunho"
 color="neutral"
 variant="outline"
 :loading="evaluationAction === 'save'"
 @click="saveDraftFinalEvaluation"
 />
 <UButton
 label="Submeter avaliação"
 icon="i-lucide-send"
 :loading="evaluationAction === 'submit'"
 @click="submitFinalEvaluationFlow"
 />
 </div>
 </div>
 </template>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="detailTab === 'daily-log'" title="Diário de estágio" icon="i-lucide-book-open-text" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <p class="text-sm text-toned">
 Mostramos aqui os 10 registos mais recentes para manter a consulta rápida. O histórico completo fica numa vista própria.
 </p>

 <UButton
 label="Ver histórico completo"
 color="neutral"
 variant="outline"
 :disabled="!hasMoreDailyLogEntries && !dailyLogEntries.length"
 @click="router.push(`/company/assignments/${assignmentId}/daily-log`)"
 />
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[480px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Horas</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Atividades</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Observações</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Evidências</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!dailyLogEntries.length">
 <td colspan="6" class="px-4 py-6 text-center text-toned">Ainda não existem registos de diário de estágio para apresentar.</td>
 </tr>
 <tr v-for="entry in dailyLogEntries" :key="entry.id">
 <td class="px-4 py-3 text-toned">{{ formatDate(entry.entry_date) }}</td>
 <td class="px-4 py-3 text-toned">{{ entry.hours ?? 0 }} h</td>
 <td class="px-4 py-3 text-toned">{{ entry.activities_summary || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ entry.observations_by_student || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ entry.evidence_count ?? 0 }}</td>
 <td class="px-4 py-3 text-toned">{{ companyDailyLogStatusLabel(entry.status) }}</td>
 </tr>
 </tbody>
 </table>
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="detailTab === 'evaluation'" :title="FINAL_DAILY_LOG_MAP_TITLE" icon="i-lucide-file-text" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <p class="text-sm text-toned">
 {{ FINAL_DAILY_LOG_MAP_DESCRIPTION }}
 </p>

 <UAlert
 v-if="finalMapError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="finalMapError"
 />

 <UAlert
 v-if="!canOpenFinalDailyLogMap"
 color="info"
 variant="soft"
 icon="i-lucide-info"
 :title="FINAL_DAILY_LOG_MAP_UNAVAILABLE_MESSAGE"
 />

 <div class="rounded-xl border border-default px-4 py-4 text-sm">
 <p>
 <span class="font-medium text-highlighted">Estado atual do estágio:</span>
 {{ companyAssignmentStatusLabel(detail.assignment_status) }}
 </p>
 </div>
 </div>
 </template>

 <template #footer>
 <UButton
 :label="FINAL_DAILY_LOG_MAP_ACTION_LABEL"
 icon="i-lucide-file-text"
 :loading="finalMapLoading"
 :disabled="!canOpenFinalDailyLogMap"
 block
 @click="openFinalDailyLogMap"
 />
 </template>
 </UPageCard>
 </template>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-model:open="historyDetailOpen"
 :title="selectedHistoryAction?.title || 'Detalhe do movimento'"
 :description="selectedHistoryAction ? `${selectedHistoryAction.type} · ${selectedHistoryAction.status}` : ''"
 >
 <template #body>
 <div v-if="selectedHistoryAction" class="space-y-4">
 <div class="grid gap-3 rounded-xl border border-default px-4 py-4 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Data:</span> {{ selectedHistoryAction.dateLabel }}</p>
 <p><span class="font-medium text-highlighted">Hora:</span> {{ selectedHistoryAction.timeLabel }}</p>
 <p><span class="font-medium text-highlighted">Tipo:</span> {{ selectedHistoryAction.type }}</p>
 <p><span class="font-medium text-highlighted">Responsável:</span> {{ selectedHistoryAction.actor }}</p>
 <p class="md:col-span-2"><span class="font-medium text-highlighted">Estado:</span> {{ selectedHistoryAction.status }}</p>
 </div>
 <div class="space-y-2">
 <div
 v-for="row in selectedHistoryAction.details"
 :key="`${row.label}-${row.value}`"
 class="rounded-lg border border-default px-4 py-3 text-sm"
 >
 <p class="font-medium text-highlighted">{{ row.label }}</p>
 <p class="mt-1 whitespace-pre-line text-toned">{{ row.value || '—' }}</p>
 </div>
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="tutorChangeModalOpen"
 :title="tutorChangeTitle"
 :description="tutorChangeDescription"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="tutorError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="tutorError"
 />

 <div class="rounded-xl border border-default bg-elevated/20 px-4 py-3 text-sm">
 <p>
 <span class="font-medium text-highlighted">Responsável atual:</span>
 {{ detail?.company_tutor_name || 'Empresa institucional' }}
 </p>
 <p v-if="tutorChangeMode !== 'remove'">
 <span class="font-medium text-highlighted">Novo tutor:</span>
 {{ selectedTutorForChange?.name || selectedTutorForChange?.email || 'Tutor' }}
 </p>
 </div>

 <UFormField
 label="Motivo"
 :required="tutorChangeMode === 'remove'"
 :help="tutorChangeMode === 'remove' ? 'Obrigatório para devolver a operação à empresa.' : 'Opcional, mas recomendado para auditoria.'"
 >
 <UInput
 v-model="tutorChangeReason"
 placeholder="Ex.: substituição, ausência prolongada..."
 :disabled="tutorActionLoading"
 />
 </UFormField>

 <UFormField label="Nota">
 <UTextarea
 v-model="tutorChangeNote"
 :rows="3"
 placeholder="Contexto adicional para histórico interno."
 :disabled="tutorActionLoading"
 />
 </UFormField>

 <div class="flex justify-end gap-2">
 <UButton
 label="Cancelar"
 color="neutral"
 variant="subtle"
 :disabled="tutorActionLoading"
 @click="closeTutorChangeModal"
 />
 <UButton
 :label="tutorChangeMode === 'remove' ? 'Remover tutor' : 'Confirmar alteração'"
 :color="tutorChangeMode === 'remove' ? 'error' : 'primary'"
 :loading="tutorActionLoading"
 @click="confirmTutorChange"
 />
 </div>
 </div>
 </template>
 </UModal>
</template>
