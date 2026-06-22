<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useAuthStore } from '../../stores/auth'
import StudentResearchConsentSection from '../../components/consents/StudentResearchConsentSection.vue'
import {
 assignmentStatusLabel,
 companyInviteStatusLabel,
 createDirectorAssignmentDirect,
 directorAssignmentStatusColor,
 directorOperationalStatusColor,
 directorOperationalStatusLabel,
 enrollmentStatusLabel,
 enrollmentStatusSeverity,
 fetchAllDirectorOffers,
 fetchDirectorCompanyOperationalTutors,
 fetchDirectorStudentAssignments,
 fetchDirectorStudentDetail,
 fetchDirectorStudentTimesheetProgress,
 formatDirectorDateTime,
 summarizeDirectorAssignmentCreateError,
 summarizeDirectorScopeError,
 summarizeSuperDirectorError,
 updateDirectorStudentAdministrativeData,
 type DirectorAssignmentListItem,
 type DirectorCompanyTutor,
 type DirectorOffer,
 type DirectorOperationalStatus,
 type DirectorStudentDetail,
 type DirectorTimesheetProgress
} from '../../utils/director'
import {
 buildProposalVacancyLabel,
 isProposalOfferCompatible,
 offerAvailableSlots,
 offerTotalSlots
} from '../../utils/proposalOffers'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { withLoading } = useLoading()

const loading = ref(false)
const error = ref('')
const student = ref<DirectorStudentDetail | null>(null)
const assignments = ref<DirectorAssignmentListItem[]>([])
const timesheetProgress = ref<DirectorTimesheetProgress[]>([])
const timesheetProgressLoading = ref(false)
const timesheetProgressError = ref('')
const proposalOpen = ref(false)
const proposalLoading = ref(false)
const proposalSaving = ref(false)
const proposalError = ref('')
const proposalOffers = ref<DirectorOffer[]>([])
const proposalTutors = ref<DirectorCompanyTutor[]>([])
const proposalTutorsLoading = ref(false)
const selectedOfferId = ref<number | string | ''>('')
const selectedProposalTutorId = ref<number | undefined>(undefined)
const proposalNote = ref('')
const studentEditOpen = ref(false)
const studentEditSaving = ref(false)
const studentEditError = ref('')
const selectedHistoryAction = ref<StudentHistoryAction | null>(null)
const historyDetailOpen = ref(false)
const historySearch = ref('')
const historyTypeFilter = ref('all')
const historyPage = ref(1)
const historyPageSize = ref(10)
const studentForm = reactive({
 full_name: '',
 student_number: '',
 nif: ''
})

type DetailRow = {
 label: string
 value: string
}

type StudentHistoryAction = {
 id: string
 occurredAt: string
 dateLabel: string
 timeLabel: string
 type: string
 title: string
 status: string
 actor: string
 details: DetailRow[]
}

const studentId = computed(() => String((route.params as Record<string, string | undefined>).studentId || ''))
const workspaceSections = [
 { key: 'overview', label: 'Visão geral', icon: 'i-lucide-layout-dashboard' },
 { key: 'enrollment', label: 'Matrícula', icon: 'i-lucide-book-user' },
 { key: 'internship', label: 'Estágio', icon: 'i-lucide-briefcase-business' },
 { key: 'execution', label: 'Execução', icon: 'i-lucide-gauge' },
 { key: 'consent', label: 'Consentimento', icon: 'i-lucide-shield-check' },
 { key: 'history', label: 'Histórico', icon: 'i-lucide-history' }
]
const workspaceTabs = workspaceSections.map(item => ({
 label: item.label,
 value: item.key,
 icon: item.icon
}))
const workspaceTabsUi = {
 trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}
const historyPageSizeOptions = [
 { label: '10', value: 10 },
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]
const activeSection = computed(() => {
 const section = String((route.params as Record<string, string | undefined>).section || 'overview')
 return workspaceSections.some(item => item.key === section) ? section : 'overview'
})
const currentEnrollment = computed(() => student.value?.current_enrollment || null)
const selectedSchoolYear = computed(() => currentEnrollment.value?.school_year || '')
const currentCourseName = computed(() => String(currentEnrollment.value?.course_name || '').trim().toLowerCase())
const currentEnrollmentStatus = computed(() => String(currentEnrollment.value?.status || '').trim().toLowerCase())

const primaryAssignment = computed(() => {
 const priority = (value?: string | null) => {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'accepted') return 5
 if (normalized === 'completed') return 4
 if (normalized === 'proposed') return 3
 if (normalized === 'declined') return 2
 if (normalized === 'cancelled') return 1
 return 0
 }

 return [...assignments.value].sort((left, right) => {
 const priorityDiff = priority(right.status) - priority(left.status)
 if (priorityDiff !== 0) return priorityDiff
 const rightDate = String(right.responded_at || right.proposed_at || '')
 const leftDate = String(left.responded_at || left.proposed_at || '')
 return rightDate.localeCompare(leftDate)
 })[0] || null
})

const currentYearProgress = computed(() => {
 if (!selectedSchoolYear.value) return null
 return timesheetProgress.value.find(item => item.academic_year === selectedSchoolYear.value) || null
})
const reassignmentContext = computed(() => student.value?.reassignment_context || null)
const isReassignmentCase = computed(() => student.value?.placement_context === 'reassignment' && Boolean(reassignmentContext.value))

const blockingAssignment = computed(() =>
 assignments.value.find(item => ['proposed', 'accepted'].includes(String(item.status || '').trim().toLowerCase())) || null
)

// Quando o aluno já tem colocação (proposta/aceite/concluída) mostramos uma badge
// informativa em vez do botão "Propor estágio". Casos de recolocação voltam a poder propor.
const placementBadge = computed<{ label: string, color: 'success' | 'warning' | 'neutral' } | null>(() => {
 if (isReassignmentCase.value) return null
 const status = String(primaryAssignment.value?.status || '').trim().toLowerCase()
 if (status === 'accepted') return { label: 'Estágio ativo', color: 'success' }
 if (status === 'proposed') return { label: 'Proposta pendente', color: 'warning' }
 if (status === 'completed') return { label: 'Estágio concluído', color: 'neutral' }
 return null
})
const canPropose = computed(() => !placementBadge.value)

const timesheetOperationalSummary = computed(() => {
 const assignment = primaryAssignment.value
 if (!assignment) {
 return {
 approvedMinutes: 0,
 requiredMinutes: 0,
 progressRatio: 0,
 status: 'without_assignment' as DirectorOperationalStatus
 }
 }

 const approvedMinutes = Number(assignment.approved_minutes || 0)
 const requiredMinutes = Number(assignment.required_minutes || 0)
 const progressRatio = requiredMinutes > 0 ? Math.min(approvedMinutes / requiredMinutes, 1) : 0
 const loggedMinutes = Number(currentYearProgress.value?.total_minutes || 0)
 const assignmentStatus = String(assignment.status || '').trim().toLowerCase()

 if (assignmentStatus === 'completed' || (requiredMinutes > 0 && approvedMinutes >= requiredMinutes)) {
 return { approvedMinutes, requiredMinutes, progressRatio, status: 'completed' as DirectorOperationalStatus }
 }
 if (requiredMinutes > 0 && (approvedMinutes / requiredMinutes) >= 0.8) {
 return { approvedMinutes, requiredMinutes, progressRatio, status: 'near_complete' as DirectorOperationalStatus }
 }
 if (loggedMinutes <= 0) {
 return { approvedMinutes, requiredMinutes, progressRatio, status: 'no_records' as DirectorOperationalStatus }
 }
 return { approvedMinutes, requiredMinutes, progressRatio, status: 'in_progress' as DirectorOperationalStatus }
})

const enrollmentRows = computed(() => student.value?.enrollment_history || (currentEnrollment.value ? [currentEnrollment.value] : []))

const studentHistoryActions = computed<StudentHistoryAction[]>(() => {
 const actions: StudentHistoryAction[] = []

 for (const item of student.value?.invite_history || []) {
 const record = toRecord(item)
 const occurredAt = stringValue(record.created_at)
 actions.push(makeHistoryAction({
 id: `invite-${String(item.id || occurredAt || actions.length)}`,
 occurredAt,
 type: 'Convite',
 title: 'Convite de estudante',
 status: companyInviteStatusLabel(item.status),
 actor: actorLabel(record),
 details: [
 { label: 'Ano letivo', value: item.scope_school_year || '—' },
 { label: 'Curso', value: item.course_name || '—' },
 { label: 'Estado', value: companyInviteStatusLabel(item.status) }
 ]
 }))
 }

 for (const item of enrollmentRows.value) {
 const record = toRecord(item)
 const occurredAt = firstString(record.created_at, record.updated_at, item.school_year)
 actions.push(makeHistoryAction({
 id: `enrollment-${String(item.id || item.school_year || actions.length)}`,
 occurredAt,
 type: 'Matrícula',
 title: `Matrícula ${item.school_year || ''}`.trim(),
 status: enrollmentStatusLabel(item.status),
 actor: actorLabel(record),
 details: enrollmentDetailRows(item)
 }))
 }

 for (const item of assignments.value) {
 const record = toRecord(item)
 const proposedAt = firstString(record.proposed_at, record.created_at)
 if (proposedAt || item.id) {
 actions.push(makeHistoryAction({
 id: `assignment-proposed-${String(item.id)}`,
 occurredAt: proposedAt,
 type: 'Proposta',
 title: item.internship?.title || 'Proposta de estágio',
 status: assignmentStatusLabel(item.status),
 actor: actorLabel(record, 'proposed_by_name'),
 details: assignmentDetailRows(item)
 }))
 }

 const respondedAt = firstString(record.responded_at, record.decision_at)
 if (respondedAt) {
 actions.push(makeHistoryAction({
 id: `assignment-response-${String(item.id)}`,
 occurredAt: respondedAt,
 type: 'Resposta',
 title: item.internship?.title || 'Resposta à proposta',
 status: assignmentStatusLabel(item.status),
 actor: actorLabel(record, 'responded_by_name'),
 details: assignmentDetailRows(item)
 }))
 }
 }

 if (reassignmentContext.value) {
 const record = toRecord(reassignmentContext.value)
 const occurredAt = firstString(record.interruption_decided_at, record.interruption_requested_at)
 actions.push(makeHistoryAction({
 id: `reassignment-${String(reassignmentContext.value.assignment_id || occurredAt || 'context')}`,
 occurredAt,
 type: 'Recolocação',
 title: reassignmentContext.value.internship_title || 'Contexto de recolocação',
 status: 'Interrupção registada',
 actor: actorLabel(record),
 details: [
 { label: 'Empresa anterior', value: reassignmentContext.value.company_name || '—' },
 { label: 'Motivo', value: reassignmentContext.value.interruption_reason || '—' },
 { label: 'Nota da decisão', value: reassignmentContext.value.interruption_decision_note || '—' },
 { label: 'Carga horária cumprida', value: formatMinutes(reassignmentContext.value.approved_minutes) },
 { label: 'Carga horária em falta', value: formatMinutes(reassignmentContext.value.remaining_minutes) }
 ]
 }))
 }

 return actions.sort((left, right) => comparableDate(right.occurredAt) - comparableDate(left.occurredAt))
})

const historyTypeOptions = computed(() => [
 { label: 'Todos os tipos', value: 'all' },
 ...Array.from(new Set(studentHistoryActions.value.map(item => item.type)))
 .sort((left, right) => left.localeCompare(right, 'pt'))
 .map(type => ({ label: type, value: type }))
])

const filteredHistoryActions = computed(() => {
 const query = historySearch.value.trim().toLowerCase()
 return studentHistoryActions.value.filter((item) => {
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

const activeAssignment = computed(() => primaryAssignment.value)
const assignmentCompanyName = computed(() =>
 activeAssignment.value?.internship?.company_name
 || activeAssignment.value?.internship?.company?.name
 || activeAssignment.value?.company_name
 || '—'
)
const approvedHoursLabel = computed(() => formatMinutes(timesheetOperationalSummary.value.approvedMinutes))
const requiredHoursLabel = computed(() => timesheetOperationalSummary.value.requiredMinutes ? formatMinutes(timesheetOperationalSummary.value.requiredMinutes) : '—')
const remainingHoursLabel = computed(() => {
 const remaining = Math.max(Number(timesheetOperationalSummary.value.requiredMinutes || 0) - Number(timesheetOperationalSummary.value.approvedMinutes || 0), 0)
 return timesheetOperationalSummary.value.requiredMinutes ? formatMinutes(remaining) : '—'
})
const executionProgressPercent = computed(() => Math.round(timesheetOperationalSummary.value.progressRatio * 100))
const executionPercentage = computed(() => `${executionProgressPercent.value}%`)

function formatMinutes(value?: number | null) {
 const minutes = Number(value || 0)
 const hours = Math.floor(minutes / 60)
 const rest = minutes % 60
 return `${hours}h ${rest}m`
}

function toRecord(value: unknown) {
 return (value && typeof value === 'object') ? value as Record<string, unknown> : {}
}

function stringValue(value: unknown) {
 return typeof value === 'string' ? value : ''
}

function firstString(...values: unknown[]) {
 return values.map(stringValue).find(Boolean) || ''
}

function comparableDate(value?: string) {
 if (!value) return 0
 const timestamp = new Date(value).getTime()
 return Number.isNaN(timestamp) ? 0 : timestamp
}

function splitDateTime(value?: string) {
 if (!value) return { date: '—', time: '—' }
 const formatted = formatDirectorDateTime(value)
 if (!formatted || formatted === '—') return { date: value, time: '—' }
 const [date, time] = formatted.split(',').map(part => part.trim())
 return { date: date || formatted, time: time || '—' }
}

function actorLabel(record: Record<string, unknown>, preferredKey?: string) {
 const keys = [
 preferredKey,
 'actor_name',
 'created_by_name',
 'updated_by_name',
 'decided_by_name',
 'performed_by_name',
 'user_name',
 'created_by',
 'updated_by'
 ].filter(Boolean) as string[]
 for (const key of keys) {
 const value = record[key]
 if (typeof value === 'string' && value.trim()) return value.trim()
 }
 return 'Não registado'
}

function makeHistoryAction(input: Omit<StudentHistoryAction, 'dateLabel' | 'timeLabel'>): StudentHistoryAction {
 const { date, time } = splitDateTime(input.occurredAt)
 return {
 ...input,
 dateLabel: date,
 timeLabel: time
 }
}

function enrollmentDetailRows(item: NonNullable<DirectorStudentDetail['enrollment_history']>[number]) {
 return [
 { label: 'Processo', value: item.student_number || student.value?.student_number || '—' },
 { label: 'Ano letivo', value: item.school_year || '—' },
 { label: 'Curso', value: item.course_name || '—' },
 { label: 'Turma', value: item.class_group || item.class_group_label || '—' },
 { label: 'Ano de escolaridade', value: item.curricular_year != null ? String(item.curricular_year) : '—' },
 { label: 'Estado', value: enrollmentStatusLabel(item.status) }
 ]
}

function assignmentDetailRows(item: DirectorAssignmentListItem) {
 return [
 { label: 'Estágio', value: item.internship?.title || '—' },
 { label: 'Empresa', value: item.internship?.company_name || item.internship?.company?.name || item.company_name || '—' },
 { label: 'Curso', value: item.internship?.course_name || item.internship?.course?.name || '—' },
 { label: 'Estado', value: assignmentStatusLabel(item.status) },
 { label: 'Horas aprovadas', value: formatMinutes(item.approved_minutes) },
 { label: 'Horas obrigatórias', value: item.required_minutes ? formatMinutes(item.required_minutes) : '—' }
 ]
}

function openHistoryDetail(action: StudentHistoryAction) {
 selectedHistoryAction.value = action
 historyDetailOpen.value = true
}

function csvCell(value: unknown) {
 const raw = String(value ?? '')
 const protectedValue = /^[=+\-@]/.test(raw) ? `'${raw}` : raw
 return `"${protectedValue.replace(/"/g, '""')}"`
}

function downloadHistoryCsv() {
 const rows = filteredHistoryActions.value
 if (!rows.length) return

 const headers = ['Data', 'Hora', 'Tipo', 'Ação', 'Estado', 'Responsável', 'Detalhes']
 const csvRows = rows.map(item => [
 item.dateLabel,
 item.timeLabel,
 item.type,
 item.title,
 item.status,
 item.actor,
 item.details.map(row => `${row.label}: ${row.value || '—'}`).join(' | ')
 ])
 const csv = [headers, ...csvRows].map(row => row.map(csvCell).join(';')).join('\r\n')
 const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' })
 const url = URL.createObjectURL(blob)
 const link = document.createElement('a')
 const identifier = student.value?.student_number || studentId.value || 'aluno'
 link.href = url
 link.download = `historico_${identifier}.csv`
 document.body.appendChild(link)
 link.click()
 document.body.removeChild(link)
 URL.revokeObjectURL(url)
}

watch([historySearch, historyTypeFilter, historyPageSize], () => {
 historyPage.value = 1
})

watch(historyTotalPages, (total) => {
 if (historyPage.value > total) historyPage.value = total
})

const proposalBlockedReason = computed(() => {
 if (!currentEnrollment.value) {
 return 'O aluno precisa de uma matrícula anual ativa para receber uma proposta.'
 }
 if (currentEnrollmentStatus.value !== 'enrolled') {
 return 'Só pode propor estágio a alunos com matrícula ativa.'
 }
 if (blockingAssignment.value) {
 return 'Este aluno já tem uma proposta enviada ou um estágio aceite.'
 }
 return ''
})

const compatibleOffers = computed(() => {
 const enrollmentYear = String(currentEnrollment.value?.school_year || '').trim()
 return proposalOffers.value.filter(item =>
 isProposalOfferCompatible(item, {
 courseName: currentCourseName.value,
 schoolYear: enrollmentYear
 })
 )
})

const offerSelectItems = computed(() =>
 compatibleOffers.value.map(item => ({
 id: item.id,
 label: item.title || 'Estágio sem título',
 company: offerCompanyName(item) || 'Empresa sem nome',
 course: item.course_name || '—',
 schoolYear: item.school_year_code || '—',
 vacancyLabel: buildProposalVacancyLabel(offerAvailableSlots(item), offerTotalSlots(item)),
 search: `${item.title || ''} ${offerCompanyName(item)} ${item.course_name || ''} ${item.school_year_code || ''}`.trim()
 }))
)

const selectedOffer = computed(() =>
 compatibleOffers.value.find(item => String(item.id) === String(selectedOfferId.value || '')) || null
)
const activeProposalTutorOptions = computed(() =>
 proposalTutors.value
.filter(tutor => tutor.is_active !== false)
.map(tutor => ({
 label: tutor.name || tutor.email || `Tutor ${tutor.id}`,
 value: tutor.id
 }))
)
const selectedOfferCompanyId = computed(() => {
 const company = selectedOffer.value?.company
 if (typeof company === 'string') return company
 return selectedOffer.value?.company_id || ''
})

const proposalReady = computed(() => (
 Boolean(selectedOfferId.value)
 && !proposalSaving.value
 && !proposalBlockedReason.value
))

async function loadPage() {
 if (!auth.state.accessToken || !studentId.value) return

 loading.value = true
 error.value = ''
 timesheetProgress.value = []
 timesheetProgressError.value = ''

 try {
 const [studentData, assignmentData] = await Promise.all([
 fetchDirectorStudentDetail(auth.state.accessToken, studentId.value),
 fetchDirectorStudentAssignments(auth.state.accessToken, studentId.value)
 ])

 student.value = studentData
 assignments.value = assignmentData.items
 } catch (caught) {
 student.value = null
 assignments.value = []
 error.value = summarizeDirectorScopeError(caught, 'Ocorreu um erro ao carregar os dados.')
 } finally {
 loading.value = false
 }
}

function openStudentEdit() {
 if (!student.value) return
 studentForm.full_name = student.value.full_name || ''
 studentForm.student_number = student.value.student_number || ''
 studentForm.nif = student.value.nif || ''
 studentEditError.value = ''
 studentEditOpen.value = true
}

async function saveStudentEdit() {
 if (!auth.state.accessToken || !studentId.value) return
 studentEditSaving.value = true
 studentEditError.value = ''
 try {
 student.value = await updateDirectorStudentAdministrativeData(auth.state.accessToken, studentId.value, {
 full_name: studentForm.full_name.trim(),
 student_number: studentForm.student_number.trim(),
 nif: studentForm.nif.trim()
 })
 studentEditOpen.value = false
 } catch (caught) {
 studentEditError.value = summarizeSuperDirectorError(caught, 'Não foi possível guardar os dados do estudante.')
 } finally {
 studentEditSaving.value = false
 }
}

async function loadTimesheetProgress() {
 if (!auth.state.accessToken || !studentId.value) return

 timesheetProgressLoading.value = true
 timesheetProgressError.value = ''

 try {
 timesheetProgress.value = await fetchDirectorStudentTimesheetProgress(auth.state.accessToken, studentId.value)
 } catch (caught) {
 timesheetProgress.value = []
 timesheetProgressError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a progressão de horas.')
 } finally {
 timesheetProgressLoading.value = false
 }
}

async function loadProposalOffers() {
 if (!auth.state.accessToken || !proposalOpen.value) return

 proposalLoading.value = true
 proposalError.value = ''

 try {
 // Pede ao backend apenas propostas com vagas livres (vagas_disponiveis > 0).
 // O estado (approved/active) é refinado em compatibleOffers: uma proposta com
 // várias vagas passa a "active" após a 1.ª aceitação mas continua disponível
 // enquanto restarem vagas.
 proposalOffers.value = await fetchAllDirectorOffers(auth.state.accessToken, {
 available: 1,
 archived: 0
 })
 } catch (caught) {
 proposalOffers.value = []
 proposalError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os estágios disponíveis para proposta.')
 } finally {
 proposalLoading.value = false
 }
}

function offerCompanyName(offer?: DirectorOffer | null) {
 if (!offer) return ''
 if (offer.company_name) return offer.company_name
 return typeof offer.company === 'object' ? offer.company?.name || '' : ''
}

async function loadProposalTutors() {
 if (!auth.state.accessToken || !selectedOfferCompanyId.value) {
 proposalTutors.value = []
 selectedProposalTutorId.value = undefined
 return
 }
 proposalTutorsLoading.value = true
 try {
 proposalTutors.value = await fetchDirectorCompanyOperationalTutors(auth.state.accessToken, selectedOfferCompanyId.value)
 if (!proposalTutors.value.some(tutor => tutor.id === selectedProposalTutorId.value)) {
 selectedProposalTutorId.value = undefined
 }
 } catch {
 proposalTutors.value = []
 selectedProposalTutorId.value = undefined
 } finally {
 proposalTutorsLoading.value = false
 }
}

function goToAssignment(id?: number | string) {
 if (!id) return
 void router.push(`/director/assignments/${id}`)
}

function sectionPath(section: string) {
 return section === 'overview' ? `/director/students/${studentId.value}` : `/director/students/${studentId.value}/${section}`
}

function goToSection(section: string) {
 void router.push(sectionPath(section))
}

function goToDailyLog() {
 if (!activeAssignment.value?.id) return
 void router.push(`/director/daily-logs/assignments/${activeAssignment.value.id}`)
}

function goToFinalMap() {
 if (!activeAssignment.value?.id) return
 void router.push(`/director/daily-logs/assignments/${activeAssignment.value.id}`)
}

function openProposalModal() {
 proposalError.value = ''
 proposalOpen.value = true
}

async function submitProposal() {
 if (!auth.state.accessToken || !studentId.value || !selectedOfferId.value || !proposalReady.value) return

 proposalSaving.value = true
 proposalError.value = ''

 try {
 await withLoading('A enviar proposta e email ao aluno...', async () => {
 const assignment = await createDirectorAssignmentDirect(auth.state.accessToken as string, {
 student_id: studentId.value,
 internship_id: selectedOfferId.value,
 company_tutor: selectedProposalTutorId.value,
 note: proposalNote.value.trim() || undefined
 })
 proposalOpen.value = false
 proposalNote.value = ''
 selectedOfferId.value = ''
 selectedProposalTutorId.value = undefined
 await router.push(`/director/assignments/${assignment.id}`)
 })
 } catch (caught) {
 proposalError.value = summarizeDirectorAssignmentCreateError(caught, 'Não foi possível propor o estágio.')
 } finally {
 proposalSaving.value = false
 }
}

watch(
 () => proposalOpen.value,
 async (isOpen) => {
 if (!isOpen) return
 if (!proposalOffers.value.length) {
 await loadProposalOffers()
 }
 }
)

watch(
 () => selectedOfferId.value,
 async () => {
 selectedProposalTutorId.value = undefined
 if (proposalOpen.value) {
 await loadProposalTutors()
 }
 }
)

onMounted(async () => {
 await loadPage()
 await loadTimesheetProgress()
 if (route.query.action === 'propose') {
 openProposalModal()
 }
})
</script>

<template>
 <UDashboardPanel id="director-student-detail">
 <template #header>
 <UDashboardNavbar title="Direção de curso">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="max-h-[80dvh] space-y-6 overflow-y-auto">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">Detalhe do estudante</h1>
 <p class="text-sm text-toned">Contexto, histórico e decisões de proposta dentro da área de responsabilidade do diretor.</p>
 </div>

 <div class="flex flex-wrap gap-2">
 <UButton
 label="Voltar"
 color="neutral"
 variant="outline"
 icon="i-lucide-arrow-left"
 @click="router.push('/director/students')"
 />
 </div>
 </div>

 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert
 v-if="reassignmentContext"
 color="warning"
 variant="soft"
 icon="i-lucide-refresh-ccw"
 title="Caso de recolocação. O estágio anterior foi interrompido e o aluno pode receber uma nova proposta."
 >
 <template #description>
 <div class="mt-2 space-y-1 text-sm">
 <p v-if="reassignmentContext.interruption_reason">
 <span class="font-medium text-highlighted">Motivo:</span> {{ reassignmentContext.interruption_reason }}
 </p>
 <p v-if="reassignmentContext.interruption_decision_note">
 <span class="font-medium text-highlighted">Nota da decisão:</span> {{ reassignmentContext.interruption_decision_note }}
 </p>
 </div>
 </template>
 </UAlert>

 <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
 A carregar dados do estudante...
 </div>

 <div v-else-if="error && !student" class="rounded-xl border border-default px-4 py-6">
 <div class="space-y-4">
 <p class="text-sm text-toned">
 Não foi possível abrir este detalhe de estudante.
 </p>

 <div class="flex flex-wrap gap-2">
 <UButton label="Tentar novamente" color="neutral" variant="outline" @click="loadPage" />
 <UButton label="Voltar aos estudantes" color="neutral" @click="router.push('/director/students')" />
 </div>
 </div>
 </div>

 <template v-else-if="student">
 <section class="space-y-4 rounded-xl border border-default bg-elevated/20 p-4">
 <div class="flex flex-wrap items-start justify-between gap-4">
 <div class="min-w-0">
 <p class="text-xs font-medium uppercase tracking-wide text-toned">Aluno</p>
 <h2 class="text-2xl font-semibold text-highlighted">{{ student.display_name || student.full_name || 'Estudante' }}</h2>
 <p class="mt-1 text-sm text-toned">{{ student.student_number || 'Sem processo' }} · {{ student.email || 'Sem email' }} · NIF {{ student.nif || '—' }}</p>
 </div>
 <div class="flex flex-wrap gap-2">
 <UButton label="Editar aluno" icon="i-lucide-pencil" color="neutral" variant="outline" @click="openStudentEdit" />
 <UButton
 v-if="canPropose"
 :label="isReassignmentCase ? 'Propor nova colocação' : 'Propor estágio'"
 icon="i-lucide-send"
 :disabled="Boolean(proposalBlockedReason)"
 @click="openProposalModal"
 />
 <UBadge v-else-if="placementBadge" :color="placementBadge.color" variant="subtle" size="lg" class="self-center">
 {{ placementBadge.label }}
 </UBadge>
 </div>
 </div>

 <div class="grid gap-3 text-sm md:grid-cols-2 xl:grid-cols-4">
 <div>
 <p class="text-toned">Matrícula</p>
 <p class="font-medium text-highlighted">{{ currentEnrollment?.course_name || '—' }}</p>
 <p class="text-toned">{{ currentEnrollment?.class_group || 'Sem turma' }} · {{ currentEnrollment?.school_year || 'Ano letivo —' }}</p>
 </div>
 <div>
 <p class="text-toned">Estado escolar</p>
 <p class="font-medium text-highlighted">{{ currentEnrollment ? enrollmentStatusLabel(currentEnrollment.status) : 'Sem matrícula atual' }}</p>
 </div>
 <div>
 <p class="text-toned">Estágio ativo</p>
 <p class="font-medium text-highlighted">{{ activeAssignment?.internship?.title || 'Sem estágio ativo' }}</p>
 <p class="text-toned">{{ assignmentCompanyName }}</p>
 </div>
 <div class="space-y-2">
 <p class="text-toned">Execução</p>
 <p class="font-medium text-highlighted">{{ approvedHoursLabel }} aprovadas · {{ executionPercentage }}</p>
 <div class="h-2 overflow-hidden rounded-full bg-muted">
 <div
 class="h-full rounded-full bg-primary transition-all"
 :style="{ width: `${executionProgressPercent}%` }"
 />
 </div>
 <p class="text-toned">{{ remainingHoursLabel }} em falta</p>
 </div>
 </div>

 </section>

 <UTabs
 :model-value="activeSection"
 :items="workspaceTabs"
 :content="false"
 :ui="workspaceTabsUi"
 class="w-full"
 @update:model-value="goToSection(String($event))"
 />

 <section v-if="activeSection === 'overview'" class="grid gap-4 xl:grid-cols-3">
 <UPageCard title="Situação atual" icon="i-lucide-layout-dashboard" variant="subtle" class="xl:col-span-2">
 <template #body>
 <div class="grid gap-3 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Aluno:</span> {{ student.display_name || student.full_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Processo:</span> {{ student.student_number || '—' }}</p>
 <p><span class="font-medium text-highlighted">Curso:</span> {{ currentEnrollment?.course_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Turma:</span> {{ currentEnrollment?.class_group || '—' }}</p>
 <p><span class="font-medium text-highlighted">Estágio:</span> {{ activeAssignment?.internship?.title || 'Sem estágio ativo' }}</p>
 <p><span class="font-medium text-highlighted">Empresa:</span> {{ assignmentCompanyName }}</p>
 <p><span class="font-medium text-highlighted">Horas aprovadas:</span> {{ approvedHoursLabel }}</p>
 <p><span class="font-medium text-highlighted">Execução:</span> {{ executionPercentage }}</p>
 </div>
 </template>
 </UPageCard>
 <UPageCard title="Alertas" icon="i-lucide-bell" variant="subtle">
 <template #body>
 <div class="max-h-[80dvh] space-y-3 overflow-y-auto">
 <UAlert v-if="!student.nif" color="warning" variant="soft" icon="i-lucide-circle-alert" title="NIF em falta" />
 <UAlert v-if="proposalBlockedReason" color="warning" variant="soft" icon="i-lucide-triangle-alert" :title="proposalBlockedReason" />
 <UAlert v-if="!activeAssignment" color="neutral" variant="soft" icon="i-lucide-briefcase" title="Sem estágio ativo" />
 <UAlert v-if="activeAssignment" color="info" variant="soft" icon="i-lucide-circle-check" title="Use as ações rápidas para operar neste estágio sem pesquisar novamente." />
 </div>
 </template>
 </UPageCard>
 </section>

 <section v-else-if="activeSection === 'enrollment'" class="space-y-4">
 <UPageCard title="Matrículas" icon="i-lucide-book-user" variant="subtle">
 <template #body>
 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Processo</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ano letivo</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Turma</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ano</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!enrollmentRows.length">
 <td colspan="7" class="px-4 py-6 text-center text-toned">Sem matrículas para apresentar.</td>
 </tr>
 <tr v-for="item in enrollmentRows" :key="item.id || `${item.school_year}-${item.course_name}`">
 <td class="px-4 py-3 text-toned">{{ item.student_number || student.student_number || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ item.school_year || '—' }}</td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.course_name" /></td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.class_group || item.class_group_label" /></td>
 <td class="px-4 py-3 text-toned">{{ item.curricular_year || '—' }}</td>
 <td class="px-4 py-3 text-toned">
 <UBadge :color="enrollmentStatusSeverity(item.status)" variant="subtle">
 {{ enrollmentStatusLabel(item.status) }}
 </UBadge>
 </td>
 <td class="px-4 py-3">
 <TableActionButton
 label="Ver detalhe"
 icon="i-lucide-eye"
 @click="openHistoryDetail(makeHistoryAction({ id: `enrollment-detail-${String(item.id || item.school_year || 'current')}`, occurredAt: firstString(toRecord(item).created_at, toRecord(item).updated_at, item.school_year), type: 'Matrícula', title: `Matrícula ${item.school_year || ''}`.trim(), status: enrollmentStatusLabel(item.status), actor: actorLabel(toRecord(item)), details: enrollmentDetailRows(item) }))"
 />
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 </template>
 </UPageCard>
 </section>

 <section v-else-if="activeSection === 'internship'" class="space-y-4">
 <UPageCard v-if="reassignmentContext" title="Contexto de recolocação" icon="i-lucide-refresh-ccw" variant="subtle">
 <template #body>
 <div class="grid gap-3 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Empresa anterior:</span> {{ reassignmentContext.company_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Estágio interrompido:</span> {{ reassignmentContext.internship_title || '—' }}</p>
 <p><span class="font-medium text-highlighted">Interrompido em:</span> {{ formatDirectorDateTime(reassignmentContext.interruption_decided_at) }}</p>
 <p><span class="font-medium text-highlighted">Em falta:</span> {{ formatMinutes(reassignmentContext.remaining_minutes) }}</p>
 </div>
 </template>
 </UPageCard>
 <UPageCard title="Estágios" icon="i-lucide-briefcase-business" variant="subtle">
 <template #body>
 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[560px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Estágio</th>
 <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Operação</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!assignments.length"><td colspan="6" class="px-4 py-6 text-center text-toned">Não existem estágios para este estudante.</td></tr>
 <tr v-for="item in assignments" :key="item.id">
 <td class="px-4 py-3 text-toned"><TableText :value="item.internship?.title" /></td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.internship?.company_name || item.internship?.company?.name" /></td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.internship?.course_name || item.internship?.course?.name" /></td>
 <td class="px-4 py-3">
 <UBadge :color="directorAssignmentStatusColor(item.status)" variant="subtle">{{ assignmentStatusLabel(item.status) }}</UBadge>
 </td>
 <td class="px-4 py-3">
 <UBadge v-if="activeAssignment?.id === item.id" :color="directorOperationalStatusColor(timesheetOperationalSummary.status)" variant="subtle">
 {{ directorOperationalStatusLabel(timesheetOperationalSummary.status) }}
 </UBadge>
 <span v-else class="text-toned">—</span>
 </td>
 <td class="px-4 py-3"><TableActionButton label="Abrir estágio" icon="i-lucide-arrow-up-right" @click="goToAssignment(item.id)" /></td>
 </tr>
 </tbody>
 </table>
 </div>
 </template>
 </UPageCard>
 </section>

 <section v-else-if="activeSection === 'execution'" class="grid gap-4 xl:grid-cols-3">
 <UPageCard title="Resumo de execução" icon="i-lucide-gauge" variant="subtle" class="xl:col-span-2">
 <template #body>
 <div v-if="activeAssignment" class="grid gap-3 text-sm md:grid-cols-3">
 <p><span class="font-medium text-highlighted">Horas aprovadas:</span> {{ approvedHoursLabel }}</p>
 <p><span class="font-medium text-highlighted">Horas obrigatórias:</span> {{ requiredHoursLabel }}</p>
 <p><span class="font-medium text-highlighted">Horas em falta:</span> {{ remainingHoursLabel }}</p>
 <p><span class="font-medium text-highlighted">Execução:</span> {{ executionPercentage }}</p>
 <p><span class="font-medium text-highlighted">Dias em falta:</span> {{ activeAssignment.missing_expected_days_count ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Estado:</span> {{ directorOperationalStatusLabel(timesheetOperationalSummary.status) }}</p>
 </div>
 <div v-else class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">Sem estágio ativo para apresentar execução.</div>
 </template>
 </UPageCard>
 <UPageCard title="Atalhos operacionais" icon="i-lucide-arrow-up-right" variant="subtle">
 <template #body>
 <div class="max-h-[80dvh] space-y-3 overflow-y-auto">
 <UButton label="Abrir diário" icon="i-lucide-calendar-check" block :disabled="!activeAssignment" @click="goToDailyLog" />
 <UButton label="Abrir mapa final" icon="i-lucide-file-text" color="neutral" variant="outline" block :disabled="!activeAssignment" @click="goToFinalMap" />
 <p v-if="!activeAssignment" class="text-sm text-toned">Sem estágio ativo.</p>
 </div>
 </template>
 </UPageCard>
 </section>

 <section v-else-if="activeSection === 'consent'" class="space-y-4">
 <StudentResearchConsentSection v-if="studentId" :student-id="studentId" />
 </section>

 <section v-else-if="activeSection === 'history'" class="space-y-4">
 <UPageCard title="Histórico do aluno" icon="i-lucide-history" variant="subtle">
 <template #body>
 <div class="mb-4 grid gap-3 lg:grid-cols-[minmax(260px,1fr)_220px_180px_auto]">
 <UFormField label="Pesquisar">
 <UInput v-model="historySearch" icon="i-lucide-search" placeholder="Pesquisar no histórico" />
 </UFormField>
 <UFormField label="Tipo">
 <USelect v-model="historyTypeFilter" :items="historyTypeOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="historyPageSize" :items="historyPageSizeOptions" />
 </UFormField>
 <div class="flex items-end justify-end">
 <UButton
 label="Descarregar CSV"
 icon="i-lucide-file-spreadsheet"
 color="neutral"
 variant="outline"
 :disabled="!filteredHistoryActions.length"
 @click="downloadHistoryCsv"
 />
 </div>
 </div>
 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[13%] px-4 py-3 text-left font-medium text-toned">Data</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Hora</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Tipo</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ação</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Responsável</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!filteredHistoryActions.length">
 <td colspan="7" class="px-4 py-6 text-center text-toned">Não existem ações para os filtros selecionados.</td>
 </tr>
 <tr v-for="item in paginatedHistoryActions" :key="item.id">
 <td class="px-4 py-3 text-toned">{{ item.dateLabel }}</td>
 <td class="px-4 py-3 text-toned">{{ item.timeLabel }}</td>
 <td class="px-4 py-3 text-toned">{{ item.type }}</td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.title" /></td>
 <td class="px-4 py-3 text-toned">{{ item.status }}</td>
 <td class="px-4 py-3 text-toned"><TableText :value="item.actor" /></td>
 <td class="px-4 py-3">
 <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openHistoryDetail(item)" />
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">{{ filteredHistoryActions.length }} ação(ões) encontrada(s).</p>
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
 </UPageCard>
 </section>
 </template>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-model:open="proposalOpen"
 :title="isReassignmentCase ? 'Propor nova colocação' : 'Propor estágio'"
 :description="isReassignmentCase ? 'Selecione uma nova proposta compatível para continuar o percurso após a interrupção anterior.' : 'Selecione um estágio compatível e envie a proposta diretamente ao aluno.'"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <UAlert
 color="info"
 variant="soft"
 icon="i-lucide-send"
 title="O aluno poderá aceitar ou recusar esta proposta."
 />

 <UAlert
 v-if="proposalError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="proposalError"
 />

 <UAlert
 v-if="proposalBlockedReason"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 :title="proposalBlockedReason"
 />

 <div class="grid gap-3 rounded-xl border border-default bg-elevated/20 p-4 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Aluno:</span> {{ student?.display_name || student?.full_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Processo:</span> {{ student?.student_number || '—' }}</p>
 <p><span class="font-medium text-highlighted">Curso em contexto:</span> {{ currentEnrollment?.course_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Ano letivo:</span> {{ currentEnrollment?.school_year || '—' }}</p>
 </div>

 <div v-if="reassignmentContext" class="space-y-3 rounded-xl border border-warning/40 bg-warning/5 p-4 text-sm">
 <p class="font-medium text-highlighted">Recolocação em continuação</p>
 <div class="grid gap-2 md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Estágio anterior:</span> {{ reassignmentContext.internship_title || '—' }}</p>
 <p><span class="font-medium text-highlighted">Empresa anterior:</span> {{ reassignmentContext.company_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Carga horária cumprida:</span> {{ formatMinutes(reassignmentContext.approved_minutes) }}</p>
 <p><span class="font-medium text-highlighted">Carga horária em falta:</span> {{ formatMinutes(reassignmentContext.remaining_minutes) }}</p>
 </div>
 <p v-if="reassignmentContext.interruption_reason"><span class="font-medium text-highlighted">Motivo da interrupção:</span> {{ reassignmentContext.interruption_reason }}</p>
 </div>

 <UFormField
 label="Selecionar estágio"
 :help="proposalLoading ? 'A carregar estágios compatíveis.' : 'Só são apresentadas propostas do mesmo curso/ano letivo com vagas disponíveis.'"
 required
 >
 <USelectMenu
 v-model="selectedOfferId"
 :items="offerSelectItems"
 value-key="id"
 label-key="label"
 :filter-fields="['search', 'label', 'company', 'course', 'schoolYear']"
 :search-input="{ placeholder: 'Pesquisar estágio ou empresa' }"
 placeholder="Selecionar estágio"
 class="w-full"
 :disabled="proposalLoading || Boolean(proposalBlockedReason)"
 >
 <template #item-label="{ item }">
 <div class="min-w-0">
 <p class="truncate">{{ item.label }} — {{ item.vacancyLabel }}</p>
 <p class="truncate text-xs text-toned">{{ item.company }} · {{ item.schoolYear }} · {{ item.course }}</p>
 </div>
 </template>
 </USelectMenu>
 </UFormField>

 <UAlert
 v-if="!proposalLoading && !offerSelectItems.length && !proposalBlockedReason"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 title="Não existem estágios compatíveis disponíveis para este aluno na área atual."
 />

 <div v-if="selectedOffer" class="grid gap-3 rounded-xl border border-default bg-elevated/20 p-4 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Estágio:</span> {{ selectedOffer.title || '—' }}</p>
 <p><span class="font-medium text-highlighted">Empresa:</span> {{ offerCompanyName(selectedOffer) || '—' }}</p>
 <p><span class="font-medium text-highlighted">Curso:</span> {{ selectedOffer.course_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Ano letivo:</span> {{ selectedOffer.school_year_code || '—' }}</p>
 <p><span class="font-medium text-highlighted">Vagas totais:</span> {{ selectedOffer.total_vagas ?? selectedOffer.slots ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Vagas ocupadas:</span> {{ selectedOffer.vagas_ocupadas ?? '—' }}</p>
 <p><span class="font-medium text-highlighted">Vagas disponíveis:</span> {{ offerAvailableSlots(selectedOffer) }}</p>
 <p v-if="reassignmentContext"><span class="font-medium text-highlighted">Carga horária ainda em falta:</span> {{ formatMinutes(reassignmentContext.remaining_minutes) }}</p>
 <p v-if="reassignmentContext && selectedOffer.required_total_minutes"><span class="font-medium text-highlighted">Carga horária prevista nesta proposta:</span> {{ formatMinutes(selectedOffer.required_total_minutes) }}</p>
 </div>

 <UFormField
 v-if="selectedOffer && activeProposalTutorOptions.length"
 label="Tutor da empresa"
 help="Pode atribuir já um tutor. Se deixar vazio, a empresa será notificada para o fazer."
 >
 <USelect
 v-model="selectedProposalTutorId"
 :items="activeProposalTutorOptions"
 placeholder="Selecionar tutor"
 class="w-full"
 :disabled="proposalTutorsLoading || proposalSaving"
 />
 </UFormField>

 <UAlert
 v-if="reassignmentContext && selectedOffer && selectedOffer.required_total_minutes && Number(selectedOffer.required_total_minutes) < Number(reassignmentContext.remaining_minutes || 0)"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 title="A carga horária desta proposta é inferior ao trabalho ainda em falta."
 description="Confirme se este estágio permite concluir a componente restante antes de enviar a nova colocação."
 />

 <UAlert
 v-if="selectedOffer"
 color="info"
 variant="soft"
 icon="i-lucide-info"
:title="isReassignmentCase ? 'A nova colocação segue o mesmo fluxo normal de proposta, com validação final da área atribuída e disponibilidade no envio.' : 'A disponibilidade final e as regras da área atribuída são confirmadas pelo sistema ao enviar a proposta.'"
 />

 <UFormField label="Nota interna">
 <UTextarea
 v-model="proposalNote"
 :rows="3"
 placeholder="Opcional"
 :disabled="proposalSaving"
 />
 </UFormField>

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="proposalOpen = false" />
 <UButton
 :label="isReassignmentCase ? 'Propor nova colocação' : 'Propor estágio'"
 icon="i-lucide-send"
 :loading="proposalSaving"
 :disabled="!proposalReady"
 @click="submitProposal"
 />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="historyDetailOpen"
 title="Detalhe da ação"
 :ui="{ content: 'sm:max-w-2xl' }"
 >
 <template #body>
 <div v-if="selectedHistoryAction" class="space-y-4 text-sm">
 <div class="grid gap-3 rounded-lg border border-default bg-elevated/30 p-4 md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Ação:</span> {{ selectedHistoryAction.title }}</p>
 <p><span class="font-medium text-highlighted">Tipo:</span> {{ selectedHistoryAction.type }}</p>
 <p><span class="font-medium text-highlighted">Data:</span> {{ selectedHistoryAction.dateLabel }}</p>
 <p><span class="font-medium text-highlighted">Hora:</span> {{ selectedHistoryAction.timeLabel }}</p>
 <p><span class="font-medium text-highlighted">Responsável:</span> {{ selectedHistoryAction.actor }}</p>
 <p><span class="font-medium text-highlighted">Estado:</span> {{ selectedHistoryAction.status }}</p>
 </div>
 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[560px] divide-y divide-default">
 <tbody class="divide-y divide-default">
 <tr v-for="row in selectedHistoryAction.details" :key="row.label">
 <th class="w-[34%] bg-elevated/40 px-4 py-3 text-left font-medium text-toned">{{ row.label }}</th>
 <td class="px-4 py-3 text-toned whitespace-pre-wrap">{{ row.value || '—' }}</td>
 </tr>
 </tbody>
 </table>
 </div>
 </div>
 </template>
 <template #footer>
 <div class="flex w-full justify-end">
 <UButton label="Fechar" color="neutral" variant="outline" @click="historyDetailOpen = false" />
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="studentEditOpen"
 title="Editar dados do estudante"
 description="Atualize apenas dados administrativos do aluno."
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <UAlert v-if="studentEditError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="studentEditError" />
 <UFormField label="Nome">
 <UInput v-model="studentForm.full_name" :disabled="studentEditSaving" />
 </UFormField>
 <UFormField label="N.º de processo">
 <UInput v-model="studentForm.student_number" inputmode="numeric" :disabled="studentEditSaving" />
 </UFormField>
 <UFormField label="NIF">
 <UInput v-model="studentForm.nif" inputmode="numeric" maxlength="9" :disabled="studentEditSaving" />
 </UFormField>
 <UFormField label="Correio eletrónico">
 <UInput :model-value="student?.email || ''" disabled />
 </UFormField>
 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" :disabled="studentEditSaving" @click="studentEditOpen = false" />
 <UButton label="Guardar" icon="i-lucide-save" :loading="studentEditSaving" @click="saveStudentEdit" />
 </div>
 </div>
 </template>
 </UModal>
</template>
