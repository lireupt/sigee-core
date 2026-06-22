<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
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
 assignmentOperationalStateColor,
 assignmentOperationalStateLabel
} from '../../utils/companyArea'
import {
 createAssignmentFollowUpRecord,
 deleteAssignmentFollowUpRecord,
 fetchAssignmentFollowUpRecords,
 followUpContactTypeLabel,
 followUpContactTypeOptions,
 followUpParticipantLabel,
 followUpParticipantOptions,
 followUpVisibilityColor,
 followUpVisibilityLabel,
 followUpVisibilityOptions,
 updateAssignmentFollowUpRecord,
 type InternshipFollowUpRecord
} from '../../utils/followUpRecords'
import {
 assignDirectorAssignmentTutor,
 directorAssignmentStatusColor,
 assignmentStatusLabel,
 closeEarlyDirectorAssignment,
 completeDirectorAssignment,
 directorCompletionChecklistStatusColor,
 directorCompletionChecklistStatusLabel,
 createDirectorAssignmentDocument,
 deleteDirectorAssignmentDocument,
 directorAssignmentDocumentStatusColor,
 directorAssignmentDocumentStatusLabel,
 fetchDirectorAssignmentCompletionChecklist,
 fetchDirectorAssignmentDetail,
 fetchDirectorAssignmentDocuments,
 fetchDirectorCompanyOperationalTutors,
 fetchDirectorDocumentTemplates,
 formatDirectorDateTime,
 directorOfferStatusLabel,
 reviewDirectorAssignmentDocument,
 summarizeDirectorAssignmentDocumentError,
 summarizeSuperDirectorError,
 summarizeDirectorScopeError,
 updateDirectorAssignmentDocument,
 updateDirectorAssignment,
 removeDirectorAssignmentTutor,
 type DirectorAssignmentCompletionChecklist,
 type DirectorAssignmentDetail,
 type DirectorAssignmentDocument,
 type DirectorCompanyTutor,
 type DirectorDocumentTemplate
} from '../../utils/director'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { withLoading } = useLoading()
const { confirmAction, promptAction } = useSystemDialog()

const loading = ref(false)
const acting = ref('')
const error = ref('')
const success = ref('')
const assignment = ref<DirectorAssignmentDetail | null>(null)
const checklistLoading = ref(false)
const checklistError = ref('')
const completionChecklist = ref<DirectorAssignmentCompletionChecklist | null>(null)
const documentsLoading = ref(false)
const documentsError = ref('')
const documents = ref<DirectorAssignmentDocument[]>([])
const templatesLoading = ref(false)
const templatesError = ref('')
const templateOptions = ref<DirectorDocumentTemplate[]>([])
const finalMapLoading = ref(false)
const finalMapError = ref('')
const documentAction = ref('')
const documentSuccess = ref('')
const documentModalOpen = ref(false)
const editingDocumentId = ref<number | string | null>(null)
const uploadFormError = ref('')
const uploadFieldErrors = ref<Record<string, string>>({})
const reviewError = ref('')
const uploadForm = ref({
 name: '',
 template: '',
 file: null as File | null
})
const completeModalOpen = ref(false)
const closeEarlyModalOpen = ref(false)
const rejectModalOpen = ref(false)
const rejectTarget = ref<DirectorAssignmentDocument | null>(null)
const rejectComment = ref('')
const rejectFieldError = ref('')
const closeEarlyReason = ref('')
const closeEarlyReasonError = ref('')
const tutors = ref<DirectorCompanyTutor[]>([])
const tutorActionLoading = ref(false)
const tutorActionError = ref('')
const tutorActionSuccess = ref('')
const tutorChangeOpen = ref(false)
const tutorChangeMode = ref<'assign' | 'replace' | 'remove'>('assign')
const selectedTutorId = ref<number | undefined>(undefined)
const tutorChangeReason = ref('')
const followUpRecords = ref<InternshipFollowUpRecord[]>([])
const followUpLoading = ref(false)
const followUpAction = ref('')
const followUpError = ref('')
const followUpSuccess = ref('')
const followUpFieldErrors = ref<Record<string, string>>({})
const editingFollowUpRecordId = ref<string | null>(null)
const followUpModalOpen = ref(false)
const followUpDetailOpen = ref(false)
const selectedFollowUpRecord = ref<InternshipFollowUpRecord | null>(null)
const includeArchivedFollowUp = ref(false)
const followUpSearch = ref('')
const followUpTypeFilter = ref('all')
const followUpVisibilityFilter = ref('all')
const followUpPage = ref(1)
const followUpPageSize = ref(10)
const documentSearch = ref('')
const documentStatusFilter = ref('all')
const documentPage = ref(1)
const documentPageSize = ref(10)
const followUpForm = ref({
 contact_date: '',
 contact_type: 'phone',
 participants: 'student',
 participant_notes: '',
 summary: '',
 internal_notes: '',
 next_steps: '',
 requires_follow_up: false,
 follow_up_due_date: '',
 visibility: 'internal_school'
})

const assignmentId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const workspaceSections = [
 { key: 'overview', label: 'Visão geral', icon: 'i-lucide-layout-dashboard' },
 { key: 'operational', label: 'Resumo operacional', icon: 'i-lucide-clipboard-list' },
 { key: 'company', label: 'Estágio & Tutor', icon: 'i-lucide-building-2' },
 { key: 'followup', label: 'Acompanhamento', icon: 'i-lucide-message-square-text' },
 { key: 'documents', label: 'Documentos', icon: 'i-lucide-folder-open' },
 { key: 'closure', label: 'Conclusão', icon: 'i-lucide-clipboard-check' }
]
const workspaceTabs = workspaceSections.map(item => ({
 label: item.label,
 value: item.key,
 icon: item.icon
}))
const workspaceTabsUi = {
 trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}
const tablePageSizeOptions = [
 { label: '10', value: 10 },
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]
const activeSection = computed(() => {
 const section = String((route.params as Record<string, string | undefined>).section || 'overview')
 return workspaceSections.some(item => item.key === section) ? section : 'overview'
})
function sectionPath(section: string) {
 return section === 'overview' ? `/director/assignments/${assignmentId.value}` : `/director/assignments/${assignmentId.value}/${section}`
}
function goToSection(section: string) {
 void router.push(sectionPath(section))
}
const normalizedStatus = computed(() => String(assignment.value?.status || '').trim().toLowerCase())
const internshipStatus = computed(() => {
 const internship = assignment.value?.internship as { status?: string } | undefined
 return String(internship?.status || '').trim().toLowerCase()
})
const internshipStatusLabel = computed(() => {
 const internship = assignment.value?.internship as { status?: string } | undefined
 return directorOfferStatusLabel(internship?.status) || 'Sem estado'
})
const canAccept = computed(() => normalizedStatus.value === 'proposed' && internshipStatus.value === 'approved')
const canDecline = computed(() => normalizedStatus.value === 'proposed')
const canCancel = computed(() => ['proposed', 'accepted'].includes(normalizedStatus.value))
const canApproveInterruption = computed(() => normalizedStatus.value === 'interruption_requested')
const canRejectInterruption = computed(() => normalizedStatus.value === 'interruption_requested')
const canShowCompleteAction = computed(() => normalizedStatus.value === 'accepted')
const canShowCloseEarlyAction = computed(() => ['accepted', 'interrupted'].includes(normalizedStatus.value))
const canComplete = computed(() => Boolean(completionChecklist.value?.can_complete_now))
const canGenerateFinalDailyLogMap = computed(() => ['completed', 'closed_early'].includes(normalizedStatus.value))
const acceptBlockedByInternship = computed(() => normalizedStatus.value === 'proposed' && internshipStatus.value !== 'approved')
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
 if (normalizedStatus.value === 'proposed') return 'Proposta enviada ao aluno. O próximo passo é o aluno aceitar ou recusar.'
 if (normalizedStatus.value === 'accepted') return 'Atribuição aceite. O acompanhamento diário segue na fase de acompanhamento.'
 if (normalizedStatus.value === 'interruption_requested') return 'A empresa pediu a interrupção. O próximo passo é decidir se o estágio termina aqui ou continua ativo.'
 if (normalizedStatus.value === 'interrupted') return 'Interrupção aprovada. O aluno regressou ao circuito de recolocação com o histórico preservado.'
 if (normalizedStatus.value === 'closed_early') return 'Estágio encerrado antecipadamente com fecho formal. Restam apenas consultas e artefactos finais.'
 if (normalizedStatus.value === 'completed') return 'Estágio concluído. Restam apenas os fechos e consultas históricas.'
 if (normalizedStatus.value === 'declined') return 'Atribuição recusada pelo aluno. Pode avançar com outra proposta se necessário.'
 if (normalizedStatus.value === 'cancelled') return 'Atribuição cancelada. O aluno pode voltar ao circuito de colocação, se aplicável.'
 return 'Estado sem resumo específico.'
})
const hasInterruptionHistory = computed(() => Boolean(
 assignment.value?.interruption_reason
 || assignment.value?.interruption_requested_at
 || assignment.value?.interruption_decision_note
))
const courseId = computed(() => assignment.value?.course_id || '')
const templateSelectItems = computed(() => templateOptions.value.map(template => ({
 label: template.name
 ? (template.code ? `${template.name} (${template.code})` : template.name)
 : (template.code || `Modelo ${template.id}`),
 value: String(template.id)
})))
const canUploadDocuments = computed(() => {
 const context = String(auth.state.selectedContext || '').trim().toLowerCase()
 return context === 'director'
})
const documentsEmpty = computed(() => !documentsLoading.value && documents.value.length === 0)
const followUpEmpty = computed(() => !followUpLoading.value && followUpRecords.value.length === 0)
const followUpTypeFilterOptions = computed(() => [
 { label: 'Todos os tipos', value: 'all' },
 ...followUpContactTypeOptions
])
const followUpVisibilityFilterOptions = computed(() => [
 { label: 'Todas as visibilidades', value: 'all' },
 ...followUpVisibilityOptions
])
const filteredFollowUpRecords = computed(() => {
 const query = followUpSearch.value.trim().toLowerCase()
 return followUpRecords.value.filter((item) => {
 if (followUpTypeFilter.value !== 'all' && item.contact_type !== followUpTypeFilter.value) return false
 if (followUpVisibilityFilter.value !== 'all' && item.visibility !== followUpVisibilityFilter.value) return false
 if (!query) return true
 const haystack = [
 formatFollowUpDate(item.contact_date),
 followUpContactTypeLabel(item.contact_type),
 followUpParticipantLabel(item.participants),
 followUpVisibilityLabel(item.visibility),
 item.participant_notes,
 item.summary,
 item.internal_notes,
 item.next_steps,
 item.created_by_name,
 item.archive_reason
 ].join(' ').toLowerCase()
 return haystack.includes(query)
 })
})
const followUpTotalPages = computed(() => Math.max(1, Math.ceil(filteredFollowUpRecords.value.length / followUpPageSize.value)))
const paginatedFollowUpRecords = computed(() => {
 const safePage = Math.min(followUpPage.value, followUpTotalPages.value)
 const start = (safePage - 1) * followUpPageSize.value
 return filteredFollowUpRecords.value.slice(start, start + followUpPageSize.value)
})
const documentStatusFilterOptions = computed(() => [
 { label: 'Todos os estados', value: 'all' },
 ...Array.from(new Set(documents.value.map(item => String(item.status || '').trim()).filter(Boolean)))
 .sort((left, right) => directorAssignmentDocumentStatusLabel(left).localeCompare(directorAssignmentDocumentStatusLabel(right), 'pt'))
 .map(status => ({ label: directorAssignmentDocumentStatusLabel(status), value: status }))
])
const filteredDocuments = computed(() => {
 const query = documentSearch.value.trim().toLowerCase()
 return documents.value.filter((item) => {
 if (documentStatusFilter.value !== 'all' && String(item.status || '').trim() !== documentStatusFilter.value) return false
 if (!query) return true
 const haystack = [
 item.name,
 linkedTemplateLabel(item),
 directorAssignmentDocumentStatusLabel(item.status),
 item.uploaded_by,
 item.review_comment,
 formatDocumentDate(item.uploaded_at || item.created_at),
 formatDocumentDate(item.reviewed_at)
 ].join(' ').toLowerCase()
 return haystack.includes(query)
 })
})
const documentTotalPages = computed(() => Math.max(1, Math.ceil(filteredDocuments.value.length / documentPageSize.value)))
const paginatedDocuments = computed(() => {
 const safePage = Math.min(documentPage.value, documentTotalPages.value)
 const start = (safePage - 1) * documentPageSize.value
 return filteredDocuments.value.slice(start, start + documentPageSize.value)
})
const followUpFormTitle = computed(() => editingFollowUpRecordId.value ? 'Editar registo' : 'Novo registo')
const documentModalTitle = computed(() => editingDocumentId.value ? 'Editar documento' : 'Novo documento')
const checklistItems = computed(() => completionChecklist.value?.items || [])
const blockingChecklistItems = computed(() => checklistItems.value.filter(item => item.blocking))
const operationalChecklistCards = computed(() => checklistItems.value.map(item => ({
 ...item,
 icon: operationalChecklistIcon(item.key),
 detailText: isDocumentsChecklistItem(item) ? documentRequiredSummary(item) : item.detail
})))
const completionChecklistHelper = computed(() => {
 if (!canShowCompleteAction.value) return ''
 if (checklistLoading.value) return 'A checklist de conclusão está a ser atualizada.'
 if (canComplete.value) return 'Todos os bloqueios mínimos atuais estão resolvidos.'
 if (!blockingChecklistItems.value.length) return 'A conclusão está temporariamente indisponível.'
 return blockingChecklistItems.value.map(item => item.label).join(' · ')
})

function isDocumentsChecklistItem(item: { key?: string }) {
 return item.key === 'documents'
}

function documentRequiredSummary(item: {
 required_total?: number
 present_required_count?: number
}) {
 const total = Number(item.required_total || 0)
 const present = Number(item.present_required_count || 0)
 return `${present} de ${total} documentos obrigatórios validados`
}

function operationalChecklistIcon(key?: string) {
 if (key === 'daily_logs') return 'i-lucide-calendar-check'
 if (key === 'exceptions') return 'i-lucide-file-warning'
 if (key === 'final_evaluation') return 'i-lucide-clipboard-check'
 if (key === 'documents') return 'i-lucide-folder-check'
 if (key === 'assignment_status') return 'i-lucide-briefcase-business'
 return 'i-lucide-clipboard-list'
}

function openAssignmentDailyLogs() {
 if (!assignmentId.value) return
 void router.push(`/director/daily-logs/assignments/${assignmentId.value}`)
}

function formatMinutes(value?: number | null) {
 const minutes = Number(value || 0)
 const hours = Math.floor(minutes / 60)
 const rest = minutes % 60
 return `${hours}h ${rest}m`
}

function formatDocumentDate(value?: string | null) {
 if (!value) return '—'
 return formatDirectorDateTime(value)
}

function formatFollowUpDate(value?: string | null) {
 if (!value) return '—'
 return formatDirectorDateTime(value)
}

function datetimeLocalNow() {
 const now = new Date()
 now.setMinutes(now.getMinutes() - now.getTimezoneOffset())
 return now.toISOString().slice(0, 16)
}

function resetFinalMapFeedback() {
 finalMapError.value = ''
 documentSuccess.value = ''
}

function linkedTemplateLabel(item: DirectorAssignmentDocument) {
 if (item.template_name) {
 return item.template_code
 ? `${item.template_name} (${item.template_code})`
 : item.template_name
 }
 if (item.template_code) return item.template_code
 if (item.template) return `Modelo #${item.template}`
 return 'Sem modelo'
}

function canReviewDocument(item: DirectorAssignmentDocument) {
 return String(item.status || '').trim().toLowerCase() === 'uploaded'
}

watch([followUpSearch, followUpTypeFilter, followUpVisibilityFilter, followUpPageSize, includeArchivedFollowUp], () => {
 followUpPage.value = 1
})

watch(followUpTotalPages, (total) => {
 if (followUpPage.value > total) followUpPage.value = total
})

watch([documentSearch, documentStatusFilter, documentPageSize], () => {
 documentPage.value = 1
})

watch(documentTotalPages, (total) => {
 if (documentPage.value > total) documentPage.value = total
})

function onDocumentFileChange(event: Event) {
 const input = event.target as HTMLInputElement | null
 uploadForm.value.file = input?.files?.[0] || null
}

function resetUploadFeedback() {
 uploadFormError.value = ''
 uploadFieldErrors.value = {}
 documentSuccess.value = ''
}

function resetReviewFeedback() {
 reviewError.value = ''
 documentSuccess.value = ''
 rejectFieldError.value = ''
}

function resetUploadForm() {
 uploadForm.value = {
 name: '',
 template: '',
 file: null
 }
 editingDocumentId.value = null
}

function openCreateDocumentModal() {
 resetUploadFeedback()
 resetUploadForm()
 documentModalOpen.value = true
}

function startEditDocument(item: DirectorAssignmentDocument) {
 resetUploadFeedback()
 editingDocumentId.value = item.id
 uploadForm.value = {
 name: item.name || '',
 template: item.template ? String(item.template) : '',
 file: null
 }
 documentModalOpen.value = true
}

function closeDocumentModal() {
 documentModalOpen.value = false
 resetUploadFeedback()
 resetUploadForm()
}

function openDocumentFile(item: DirectorAssignmentDocument) {
 if (!item.file) return
 window.open(item.file, '_blank', 'noopener,noreferrer')
}

function downloadDocumentFile(item: DirectorAssignmentDocument) {
 if (!item.file) return

 const link = document.createElement('a')
 link.href = item.file
 link.download = item.name || `documento-${item.id}`
 link.target = '_blank'
 document.body.appendChild(link)
 link.click()
 document.body.removeChild(link)
}

async function loadDocuments() {
 if (!auth.state.accessToken || !assignmentId.value) return

 documentsLoading.value = true
 documentsError.value = ''
 try {
 documents.value = await fetchDirectorAssignmentDocuments(auth.state.accessToken, assignmentId.value)
 } catch (caught) {
 documents.value = []
 documentsError.value = summarizeDirectorAssignmentDocumentError(caught, 'Não foi possível carregar os documentos.')
 } finally {
 documentsLoading.value = false
 }
}

async function loadCompletionChecklist() {
 if (!auth.state.accessToken || !assignmentId.value) return

 checklistLoading.value = true
 checklistError.value = ''
 try {
 completionChecklist.value = await fetchDirectorAssignmentCompletionChecklist(auth.state.accessToken, assignmentId.value)
 } catch (caught) {
 completionChecklist.value = null
 checklistError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a checklist de conclusão.')
 } finally {
 checklistLoading.value = false
 }
}

async function loadTemplateOptions() {
 if (!auth.state.accessToken) return

 templatesLoading.value = true
 templatesError.value = ''
 try {
 templateOptions.value = await fetchDirectorDocumentTemplates(auth.state.accessToken, {
 course: courseId.value || undefined,
 is_active: true
 })
 } catch (caught) {
 templateOptions.value = []
 templatesError.value = summarizeDirectorAssignmentDocumentError(caught, 'Não foi possível carregar os modelos.')
 } finally {
 templatesLoading.value = false
 }
}

async function loadAssignment() {
 if (!auth.state.accessToken || !assignmentId.value) return

 loading.value = true
 error.value = ''

 try {
 assignment.value = await fetchDirectorAssignmentDetail(auth.state.accessToken, assignmentId.value)
 } catch (caught) {
 assignment.value = null
 error.value = summarizeDirectorScopeError(caught, 'Ocorreu um erro ao carregar os dados.')
 } finally {
 loading.value = false
 }
}

async function loadFollowUpRecords() {
 if (!auth.state.accessToken || !assignmentId.value) return

 followUpLoading.value = true
 followUpError.value = ''
 try {
 followUpRecords.value = await fetchAssignmentFollowUpRecords(
 auth.state.accessToken,
 assignmentId.value,
 auth.state.selectedContext || undefined,
 includeArchivedFollowUp.value
 )
 } catch (caught) {
 followUpRecords.value = []
 followUpError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os registos de acompanhamento.')
 } finally {
 followUpLoading.value = false
 }
}

async function loadTutors() {
 if (!auth.state.accessToken || !assignmentCompanyId.value) return
 try {
 tutors.value = await fetchDirectorCompanyOperationalTutors(auth.state.accessToken, assignmentCompanyId.value)
 } catch {
 tutors.value = []
 }
}

function resetFollowUpForm() {
 editingFollowUpRecordId.value = null
 followUpForm.value = {
 contact_date: datetimeLocalNow(),
 contact_type: 'phone',
 participants: 'student',
 participant_notes: '',
 summary: '',
 internal_notes: '',
 next_steps: '',
 requires_follow_up: false,
 follow_up_due_date: '',
 visibility: 'internal_school'
 }
 followUpFieldErrors.value = {}
}

function openCreateFollowUpRecord() {
 followUpError.value = ''
 followUpSuccess.value = ''
 resetFollowUpForm()
 followUpModalOpen.value = true
}

function closeFollowUpModal() {
 followUpModalOpen.value = false
 resetFollowUpForm()
}

function openFollowUpDetail(item: InternshipFollowUpRecord) {
 selectedFollowUpRecord.value = item
 followUpDetailOpen.value = true
}

function editSelectedFollowUpRecord() {
 if (!selectedFollowUpRecord.value) return
 followUpDetailOpen.value = false
 startEditFollowUpRecord(selectedFollowUpRecord.value)
}

function startEditFollowUpRecord(item: InternshipFollowUpRecord) {
 editingFollowUpRecordId.value = item.id
 followUpError.value = ''
 followUpSuccess.value = ''
 followUpFieldErrors.value = {}
 followUpForm.value = {
 contact_date: item.contact_date ? item.contact_date.slice(0, 16) : datetimeLocalNow(),
 contact_type: item.contact_type || 'phone',
 participants: item.participants || 'student',
 participant_notes: item.participant_notes || '',
 summary: item.summary || '',
 internal_notes: item.internal_notes || '',
 next_steps: item.next_steps || '',
 requires_follow_up: item.requires_follow_up === true,
 follow_up_due_date: item.follow_up_due_date || '',
 visibility: item.visibility || 'internal_school'
 }
 followUpModalOpen.value = true
}

async function submitFollowUpRecord() {
 if (!auth.state.accessToken || !assignmentId.value || followUpAction.value) return
 followUpError.value = ''
 followUpSuccess.value = ''
 followUpFieldErrors.value = {}
 if (!followUpForm.value.contact_date) {
 followUpFieldErrors.value.contact_date = 'Indique a data do contacto.'
 }
 if (!followUpForm.value.summary.trim()) {
 followUpFieldErrors.value.summary = 'Registe um resumo do contacto.'
 }
 if (followUpForm.value.requires_follow_up && !followUpForm.value.follow_up_due_date) {
 followUpFieldErrors.value.follow_up_due_date = 'Indique a data prevista.'
 }
 if (Object.keys(followUpFieldErrors.value).length > 0) {
 followUpError.value = 'Existem campos por corrigir.'
 return
 }

 followUpAction.value = editingFollowUpRecordId.value ? `update-${editingFollowUpRecordId.value}` : 'create'
 try {
 const payload = {
 contact_date: new Date(followUpForm.value.contact_date).toISOString(),
 contact_type: followUpForm.value.contact_type as any,
 participants: followUpForm.value.participants as any,
 participant_notes: followUpForm.value.participant_notes.trim(),
 summary: followUpForm.value.summary.trim(),
 internal_notes: followUpForm.value.internal_notes.trim(),
 next_steps: followUpForm.value.next_steps.trim(),
 requires_follow_up: followUpForm.value.requires_follow_up,
 follow_up_due_date: followUpForm.value.requires_follow_up ? followUpForm.value.follow_up_due_date : null,
 visibility: followUpForm.value.visibility as any
 }
 if (editingFollowUpRecordId.value) {
 await updateAssignmentFollowUpRecord(
 auth.state.accessToken,
 editingFollowUpRecordId.value,
 payload,
 auth.state.selectedContext || undefined
 )
 followUpSuccess.value = 'Registo de acompanhamento atualizado.'
 } else {
 await createAssignmentFollowUpRecord(
 auth.state.accessToken,
 assignmentId.value,
 payload,
 auth.state.selectedContext || undefined
 )
 followUpSuccess.value = 'Registo de acompanhamento criado.'
 }
 resetFollowUpForm()
 followUpModalOpen.value = false
 await loadFollowUpRecords()
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível criar o registo.'
 )
 followUpError.value = parsed.formError
 followUpFieldErrors.value = parsed.fieldErrors
 } finally {
 followUpAction.value = ''
 }
}

async function removeFollowUpRecord(item: InternshipFollowUpRecord) {
 if (!auth.state.accessToken || followUpAction.value) return
 const archiveReason = await promptAction({
 title: 'Arquivar registo de acompanhamento?',
 description: 'Esta ação retira o registo da lista ativa. Indique o motivo para ficar registado no histórico.',
 confirmLabel: 'Arquivar registo',
 color: 'error',
 inputLabel: 'Motivo do arquivo/anulação',
 inputPlaceholder: 'Explique o motivo do arquivo.'
 })
 if (!archiveReason) return
 followUpAction.value = `delete-${item.id}`
 followUpError.value = ''
 followUpSuccess.value = ''
 try {
 await deleteAssignmentFollowUpRecord(auth.state.accessToken, item.id, auth.state.selectedContext || undefined, archiveReason)
 followUpSuccess.value = 'Registo arquivado.'
 await loadFollowUpRecords()
 } catch (caught) {
 followUpError.value = summarizeSuperDirectorError(caught, 'Não foi possível eliminar o registo.')
 } finally {
 followUpAction.value = ''
 }
}

async function submitDocumentUpload() {
 if (!auth.state.accessToken || !assignmentId.value || documentAction.value) return

 resetUploadFeedback()
 const isEditing = Boolean(editingDocumentId.value)
 if (!uploadForm.value.name.trim()) {
 uploadFieldErrors.value = { name: 'Indique o nome do documento.' }
 uploadFormError.value = 'Existem campos por corrigir. Verifique os erros assinalados abaixo.'
 return
 }
 if (!isEditing && !uploadForm.value.file) {
 uploadFieldErrors.value = { file: 'Selecione um ficheiro.' }
 uploadFormError.value = 'Existem campos por corrigir. Verifique os erros assinalados abaixo.'
 return
 }

 documentAction.value = isEditing ? `update-${editingDocumentId.value}` : 'upload'
 try {
 await withLoading(isEditing ? 'A atualizar documento...' : 'A carregar documento...', async () => {
 if (isEditing && editingDocumentId.value) {
 await updateDirectorAssignmentDocument(auth.state.accessToken as string, editingDocumentId.value, {
 name: uploadForm.value.name,
 file: uploadForm.value.file,
 template: uploadForm.value.template || null
 })
 documentSuccess.value = 'Documento atualizado com sucesso.'
 } else {
 await createDirectorAssignmentDocument(auth.state.accessToken as string, assignmentId.value, {
 name: uploadForm.value.name,
 file: uploadForm.value.file!,
 template: uploadForm.value.template || null
 })
 documentSuccess.value = 'Documento carregado com sucesso.'
 }
 documentModalOpen.value = false
 resetUploadForm()
 await Promise.all([loadDocuments(), loadCompletionChecklist()])
 })
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível carregar o documento.'
 )
 uploadFormError.value = parsed.formError
 uploadFieldErrors.value = parsed.fieldErrors
 } finally {
 documentAction.value = ''
 }
}

async function deleteDocument(item: DirectorAssignmentDocument) {
 if (!auth.state.accessToken || documentAction.value) return
 const confirmed = await confirmAction({
 title: `Eliminar o documento "${item.name || 'Documento'}"?`,
 description: 'Esta ação é irreversível. O ficheiro será removido do estágio.',
 confirmLabel: 'Eliminar documento',
 color: 'error',
 icon: 'i-lucide-trash'
 })
 if (!confirmed) return

 resetReviewFeedback()
 documentAction.value = `delete-${item.id}`
 try {
 await deleteDirectorAssignmentDocument(auth.state.accessToken, item.id)
 documentSuccess.value = 'Documento eliminado com sucesso.'
 await Promise.all([loadDocuments(), loadCompletionChecklist()])
 } catch (caught) {
 reviewError.value = summarizeDirectorAssignmentDocumentError(caught, 'Não foi possível eliminar o documento.')
 } finally {
 documentAction.value = ''
 }
}

async function generateFinalDailyLogMapPdf() {
 if (!auth.state.accessToken || !assignmentId.value || finalMapLoading.value || !canGenerateFinalDailyLogMap.value) return

 resetFinalMapFeedback()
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

function openCompleteModal() {
 if (!canComplete.value || checklistLoading.value) return
 error.value = ''
 success.value = ''
 completeModalOpen.value = true
}

function openCloseEarlyModal() {
 error.value = ''
 success.value = ''
 closeEarlyReason.value = ''
 closeEarlyReasonError.value = ''
 closeEarlyModalOpen.value = true
}

async function confirmCompleteAssignment() {
 if (!auth.state.accessToken || !assignment.value?.id || acting.value) return

 acting.value = 'completed'
 error.value = ''
 success.value = ''

 try {
 await withLoading('A concluir estágio...', async () => {
 await completeDirectorAssignment(auth.state.accessToken as string, assignment.value!.id)
 completeModalOpen.value = false
 success.value = 'Estágio concluído com sucesso.'
 await Promise.all([loadAssignment(), loadCompletionChecklist()])
 })
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível concluir o estágio.')
 } finally {
 acting.value = ''
 }
}

async function confirmCloseEarlyAssignment() {
 if (!auth.state.accessToken || !assignment.value?.id || acting.value) return
 if (!closeEarlyReason.value.trim()) {
 closeEarlyReasonError.value = 'Indique o motivo do encerramento antecipado.'
 return
 }

 acting.value = 'closed_early'
 error.value = ''
 success.value = ''
 closeEarlyReasonError.value = ''

 try {
 await closeEarlyDirectorAssignment(auth.state.accessToken, assignment.value.id, closeEarlyReason.value.trim())
 closeEarlyModalOpen.value = false
 success.value = 'Estágio encerrado antecipadamente com sucesso.'
 await Promise.all([loadAssignment(), loadCompletionChecklist()])
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível encerrar antecipadamente o estágio.')
 } finally {
 acting.value = ''
 }
}

async function validateDocument(item: DirectorAssignmentDocument) {
 if (!auth.state.accessToken || documentAction.value) return
 resetReviewFeedback()
 documentAction.value = `validate-${item.id}`

 try {
 await reviewDirectorAssignmentDocument(auth.state.accessToken, item.id, { status: 'validated' })
 documentSuccess.value = 'Documento validado com sucesso.'
 await Promise.all([loadDocuments(), loadCompletionChecklist()])
 } catch (caught) {
 reviewError.value = summarizeDirectorAssignmentDocumentError(caught, 'Não foi possível validar o documento.')
 } finally {
 documentAction.value = ''
 }
}

function openRejectModal(item: DirectorAssignmentDocument) {
 resetReviewFeedback()
 rejectTarget.value = item
 rejectComment.value = item.review_comment || ''
 rejectModalOpen.value = true
}

async function submitRejectDocument() {
 if (!auth.state.accessToken || !rejectTarget.value || documentAction.value) return

 rejectFieldError.value = ''
 reviewError.value = ''
 documentSuccess.value = ''
 if (!rejectComment.value.trim()) {
 rejectFieldError.value = 'Indique o motivo da rejeição.'
 return
 }

 documentAction.value = `reject-${rejectTarget.value.id}`
 try {
 await reviewDirectorAssignmentDocument(auth.state.accessToken, rejectTarget.value.id, {
 status: 'rejected',
 review_comment: rejectComment.value.trim()
 })
 documentSuccess.value = 'Documento rejeitado com sucesso.'
 rejectModalOpen.value = false
 rejectTarget.value = null
 rejectComment.value = ''
 await Promise.all([loadDocuments(), loadCompletionChecklist()])
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível rejeitar o documento.'
 )
 reviewError.value = parsed.formError
 rejectFieldError.value = parsed.fieldErrors.review_comment || ''
 } finally {
 documentAction.value = ''
 }
}

async function transitionAssignment(nextStatus: 'accepted' | 'declined' | 'cancelled' | 'completed', question: string) {
 if (!auth.state.accessToken || !assignment.value?.id) return
 const confirmed = await confirmAction({
 title: question,
 description: nextStatus === 'cancelled'
 ? 'Esta alteração cancela a atribuição e deve ser usada apenas quando a decisão está confirmada.'
 : 'Confirme para atualizar o estado deste estágio.',
 confirmLabel: 'Confirmar',
 color: nextStatus === 'declined' || nextStatus === 'cancelled' ? 'warning' : 'success'
 })
 if (!confirmed) return

 acting.value = nextStatus
 error.value = ''
 success.value = ''

 try {
 await withLoading('A atualizar estágio...', async () => {
 await updateDirectorAssignment(auth.state.accessToken as string, assignment.value!.id, { status: nextStatus })
 success.value = 'Atribuição atualizada com sucesso.'
 await Promise.all([loadAssignment(), loadCompletionChecklist()])
 })
 } catch (caught) {
 const rawMessage = summarizeSuperDirectorError(caught, 'Não foi possível atualizar o estágio.')
 error.value = rawMessage === 'Internship must be approved before acceptance.'
 ? 'Só pode aceitar o estágio depois da proposta estar aprovada.'
 : rawMessage
 } finally {
 acting.value = ''
 }
}

async function decideInterruption(nextStatus: 'accepted' | 'interrupted', question: string) {
 if (!auth.state.accessToken || !assignment.value?.id) return
 const note = await promptAction({
 title: question,
 description: nextStatus === 'interrupted'
 ? 'A interrupção será registada no histórico do estágio. Indique uma nota para justificar a decisão.'
 : 'A recusa será registada no histórico do estágio. Indique uma nota para justificar a decisão.',
 confirmLabel: nextStatus === 'interrupted' ? 'Interromper estágio' : 'Recusar interrupção',
 color: nextStatus === 'interrupted' ? 'error' : 'warning',
 inputLabel: nextStatus === 'interrupted'
 ? 'Nota da decisão do diretor'
 : 'Motivo para recusar o pedido de interrupção',
 inputPlaceholder: 'Registe o contexto da decisão.'
 })
 if (!note) return

 acting.value = nextStatus
 error.value = ''
 success.value = ''

 try {
 await updateDirectorAssignment(auth.state.accessToken, assignment.value.id, {
 status: nextStatus,
 note
 })
 success.value = 'Pedido de interrupção atualizado com sucesso.'
 await Promise.all([loadAssignment(), loadCompletionChecklist()])
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar o pedido de interrupção.')
 } finally {
 acting.value = ''
 }
}

function openStudentDetail(studentId?: number | string) {
 if (!studentId) return
 void router.push(`/director/students/${studentId}`)
}

function openTutorChange(mode: 'assign' | 'replace' | 'remove') {
 tutorChangeMode.value = mode
 selectedTutorId.value = assignment.value?.company_tutor_id || activeTutorOptions.value[0]?.value
 tutorChangeReason.value = mode === 'remove' ? '' : 'Ajuste de responsabilidade'
 tutorActionError.value = ''
 tutorActionSuccess.value = ''
 tutorChangeOpen.value = true
}

async function submitTutorChange() {
 if (!auth.state.accessToken || !assignment.value || tutorActionLoading.value) return
 if (tutorChangeMode.value !== 'remove' && !selectedTutorId.value) {
 tutorActionError.value = 'Seleciona um tutor.'
 return
 }
 if (tutorChangeMode.value === 'remove' && !tutorChangeReason.value.trim()) {
 tutorActionError.value = 'Indica o motivo para remover o tutor.'
 return
 }
 tutorActionLoading.value = true
 tutorActionError.value = ''
 tutorActionSuccess.value = ''
 try {
 await withLoading('A atualizar tutor do estágio...', async () => {
 if (tutorChangeMode.value === 'remove') {
 assignment.value = await removeDirectorAssignmentTutor(auth.state.accessToken as string, assignment.value!.id, {
 reason: tutorChangeReason.value.trim()
 })
 } else {
 assignment.value = await assignDirectorAssignmentTutor(auth.state.accessToken as string, assignment.value!.id, selectedTutorId.value as number, {
 reason: tutorChangeReason.value.trim()
 })
 }
 tutorChangeOpen.value = false
 tutorActionSuccess.value = tutorChangeMode.value === 'remove' ? 'Tutor removido.' : 'Tutor atribuído.'
 await loadTutors()
 })
 } catch (caught) {
 tutorActionError.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar o tutor.')
 } finally {
 tutorActionLoading.value = false
 }
}

onMounted(async () => {
 resetFollowUpForm()
 await loadAssignment()
 await loadTutors()
 await Promise.all([
 loadCompletionChecklist(),
 loadDocuments(),
 loadFollowUpRecords(),
 loadTemplateOptions()
 ])
})
</script>

<template>
 <UDashboardPanel id="director-assignment-detail">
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
 <h1 class="text-xl font-semibold text-highlighted">Detalhe do estágio</h1>
 <p class="text-sm text-toned">Contexto, estado e decisão na área de responsabilidade do diretor.</p>
 </div>

 <div class="flex flex-wrap gap-2">
 <UButton
 label="Voltar"
 color="neutral"
 variant="outline"
 icon="i-lucide-arrow-left"
 @click="router.push('/director/assignments')"
 />
 <UButton
 v-if="canAccept"
 label="Aceitar proposta"
 :loading="acting === 'accepted'"
 @click="transitionAssignment('accepted', 'Aceitar esta proposta?')"
 />
 <UButton
 v-if="canDecline"
 label="Recusar proposta"
 color="warning"
 variant="soft"
 :loading="acting === 'declined'"
 @click="transitionAssignment('declined', 'Recusar esta proposta?')"
 />
 <UButton
 v-if="canCancel"
 label="Cancelar estágio"
 color="error"
 variant="soft"
 :loading="acting === 'cancelled'"
 @click="transitionAssignment('cancelled', 'Cancelar esto estágio?')"
 />
 <UButton
 v-if="canApproveInterruption"
 label="Aprovar interrupção"
 color="error"
 variant="soft"
 :loading="acting === 'interrupted'"
 @click="decideInterruption('interrupted', 'Aprovar o pedido de interrupção deste estágio?')"
 />
 <UButton
 v-if="canRejectInterruption"
 label="Recusar interrupção"
 color="neutral"
 variant="outline"
 :loading="acting === 'accepted'"
 @click="decideInterruption('accepted', 'Recusar o pedido de interrupção e manter o estágio em curso?')"
 />
 <UButton
 v-if="canShowCompleteAction"
 label="Concluir estágio"
 color="info"
 variant="soft"
 :loading="acting === 'completed'"
 :disabled="checklistLoading || !canComplete"
 @click="openCompleteModal"
 />
 <UButton
 v-if="canShowCloseEarlyAction"
 label="Encerrar antecipadamente"
 color="warning"
 variant="soft"
 :loading="acting === 'closed_early'"
 @click="openCloseEarlyModal"
 />
 </div>
 </div>

 <UAlert
 v-if="error"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="error"
 />
 <UAlert
 v-if="success"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="success"
 />
 <UAlert
 v-if="documentSuccess"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="documentSuccess"
 />
 <UAlert
 v-if="reviewError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="reviewError"
 />
 <UAlert
 v-if="!loading && assignment && normalizedStatus === 'interruption_requested'"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 title="Pedido de interrupção pendente. Decida agora se o estágio é interrompido ou se continua ativo."
 />
 <UAlert
 v-if="!loading && assignment && normalizedStatus === 'interrupted'"
 color="error"
 variant="soft"
 icon="i-lucide-octagon-x"
 title="Estágio interrompido. O aluno regressou ao circuito de recolocação."
 description="O histórico deste estágio mantém-se disponível. O próximo passo é abrir o aluno e avançar com uma nova colocação."
 >
 <template #description>
 <div class="mt-2 flex flex-wrap gap-2">
 <UButton
 v-if="assignment.student"
 label="Propor nova colocação"
 color="neutral"
 variant="outline"
 @click="openStudentDetail(assignment.student)"
 />
 </div>
 </template>
 </UAlert>
 <UAlert
 v-if="!loading && assignment && acceptBlockedByInternship"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 title="Só pode aceitar o estágio depois da proposta estar aprovada."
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
 <UButton
 label="Tentar novamente"
 color="neutral"
 variant="outline"
 @click="loadAssignment"
 />
 <UButton
 label="Voltar aos estágios"
 color="neutral"
 @click="router.push('/director/assignments')"
 />
 </div>
 </div>
 </div>

 <template v-else-if="assignment">
 <UTabs
 :model-value="activeSection"
 :items="workspaceTabs"
 :content="false"
 :ui="workspaceTabsUi"
 class="w-full"
 @update:model-value="value => goToSection(String(value))"
 />

 <div v-if="activeSection === 'overview'" class="grid items-start gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(320px,0.8fr)]">
 <UPageCard variant="subtle">
 <template #body>
 <div class="mb-4 flex flex-wrap items-start justify-between gap-3">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-briefcase-business" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Resumo da atribuição</h2>
 </div>
 <UBadge :color="directorAssignmentStatusColor(assignment.status)" variant="subtle">
 {{ assignmentStatusLabel(assignment.status) }}
 </UBadge>
 </div>

 <div class="grid gap-3 sm:grid-cols-3">
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-clock-3" class="size-5" />
 <p class="text-xs font-medium uppercase">Horas aprovadas</p>
 </div>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatMinutes(assignment.approved_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-target" class="size-5" />
 <p class="text-xs font-medium uppercase">Horas exigidas</p>
 </div>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatMinutes(assignment.required_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <div class="flex items-center gap-2 text-primary">
 <UIcon :name="assignment.completion_ready ? 'i-lucide-circle-check' : 'i-lucide-hourglass'" class="size-5" />
 <p class="text-xs font-medium uppercase">Conclusão</p>
 </div>
 <p class="mt-2 text-sm font-semibold text-highlighted">
 {{ assignment.completion_ready ? 'Pronto para concluir' : 'Ainda não disponível' }}
 </p>
 </div>
 </div>

 <div class="mt-4 grid gap-3 sm:grid-cols-2">
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Ano letivo</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ assignment.academic_year || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Proposta enviada</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatDirectorDateTime(assignment.proposed_at) }}</p>
 </div>
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Resposta do estudante</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ formatDirectorDateTime(assignment.responded_at) }}</p>
 </div>
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Situação atual</p>
 <p class="mt-1 text-sm text-toned">{{ statusSummary }}</p>
 </div>
 </div>

 <div
 v-if="assignment.interruption_reason || assignment.interruption_requested_at || assignment.interruption_decision_note || assignment.closed_early_reason || assignment.closed_early_at"
 class="mt-4 rounded-lg border border-warning/30 bg-warning/5 px-4 py-3 text-sm"
 >
 <div class="mb-2 flex items-center gap-2 text-warning">
 <UIcon name="i-lucide-triangle-alert" class="size-4" />
 <p class="font-medium">Ocorrências do estágio</p>
 </div>
 <div class="grid gap-2 text-toned">
 <p v-if="assignment.interruption_reason"><span class="font-medium text-highlighted">Motivo do pedido:</span> {{ assignment.interruption_reason }}</p>
 <p v-if="assignment.interruption_requested_at"><span class="font-medium text-highlighted">Pedido em:</span> {{ formatDirectorDateTime(assignment.interruption_requested_at) }}</p>
 <p v-if="assignment.interruption_decision_note"><span class="font-medium text-highlighted">Nota da decisão:</span> {{ assignment.interruption_decision_note }}</p>
 <p v-if="assignment.closed_early_reason"><span class="font-medium text-highlighted">Motivo do encerramento:</span> {{ assignment.closed_early_reason }}</p>
 <p v-if="assignment.closed_early_at"><span class="font-medium text-highlighted">Encerrado em:</span> {{ formatDirectorDateTime(assignment.closed_early_at) }}</p>
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard variant="subtle">
 <template #body>
 <div class="mb-4 flex items-center gap-2">
 <UIcon name="i-lucide-graduation-cap" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Estudante</h2>
 </div>
 <div class="space-y-3 text-sm">
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Nome</p>
 <p class="mt-1 font-medium text-highlighted">{{ assignment.student_full_name || assignment.student_label || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Email</p>
 <p class="mt-1 break-all text-highlighted">{{ assignment.student_email || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Número</p>
 <p class="mt-1 font-medium text-highlighted">{{ assignment.student_number || '—' }}</p>
 </div>
 <UButton
 v-if="assignment.student"
 label="Abrir estudante"
 icon="i-lucide-arrow-up-right"
 color="neutral"
 variant="outline"
 block
 @click="openStudentDetail(assignment.student)"
 />
 </div>
 </template>
 </UPageCard>
 </div>

 <UPageCard v-if="activeSection === 'operational'" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="flex flex-wrap items-center justify-between gap-4 border-b border-default pb-4">
 <div class="flex min-w-0 items-start gap-3">
 <div class="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
 <UIcon name="i-lucide-clipboard-list" class="size-5" />
 </div>
 <div>
 <h2 class="font-semibold text-highlighted">Resumo operacional</h2>
 <p class="mt-1 text-sm text-toned">
 Verifique os requisitos que ainda condicionam a conclusão do estágio.
 </p>
 </div>
 </div>
 <UButton
 label="Abrir diário de estágio"
 icon="i-lucide-calendar-range"
 variant="outline"
 @click="openAssignmentDailyLogs"
 />
 </div>

 <UAlert
 v-if="checklistError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="checklistError"
 />

 <div v-if="checklistLoading" class="rounded-xl border border-default px-4 py-4 text-sm text-toned">
 A carregar checklist de conclusão...
 </div>

 <div v-else-if="!checklistItems.length" class="rounded-xl border border-default px-4 py-4 text-sm text-toned">
 Ainda não foi possível apurar itens para esta checklist.
 </div>

 <div v-else class="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
 <div
 v-for="item in operationalChecklistCards"
 :key="item.key"
 class="rounded-xl border border-default bg-elevated/30 px-4 py-4"
 >
 <div class="flex h-full flex-col gap-4">
 <div class="flex items-start justify-between gap-3">
 <div class="flex items-start gap-3">
 <UIcon :name="item.icon" class="mt-1 size-5 text-primary" />
 <div class="space-y-1">
 <p class="font-medium text-highlighted">{{ item.label }}</p>
 <p class="text-sm text-toned">{{ item.detailText }}</p>
 </div>
 </div>
 <UBadge :color="directorCompletionChecklistStatusColor(item.status)" variant="subtle">
 {{ directorCompletionChecklistStatusLabel(item.status) }}
 </UBadge>
 </div>

 <div
 v-if="isDocumentsChecklistItem(item) && item.missing_required?.length"
 class="rounded-lg bg-warning/10 px-3 py-2 text-sm text-warning"
 >
 <p v-if="item.missing_required?.length" class="text-warning">
 Em falta: {{ item.missing_required.map(doc => doc.name || doc.code || `Modelo ${doc.id}`).join(', ') }}
 </p>
 </div>
 </div>
 </div>
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard
 v-if="hasInterruptionHistory && activeSection === 'overview'"
 title="Histórico da interrupção"
 icon="i-lucide-triangle-alert"
 variant="subtle"
 >
 <template #body>
 <div class="grid gap-2 text-sm md:grid-cols-2">
 <p v-if="assignment.interruption_reason"><span class="font-medium text-highlighted">Motivo do pedido:</span> {{ assignment.interruption_reason }}</p>
 <p v-if="assignment.interruption_requested_at"><span class="font-medium text-highlighted">Pedido em:</span> {{ formatDirectorDateTime(assignment.interruption_requested_at) }}</p>
 <p v-if="assignment.interruption_decided_at"><span class="font-medium text-highlighted">Decisão em:</span> {{ formatDirectorDateTime(assignment.interruption_decided_at) }}</p>
 <p v-if="assignment.interruption_decision_note"><span class="font-medium text-highlighted">Nota da decisão:</span> {{ assignment.interruption_decision_note }}</p>
 <p><span class="font-medium text-highlighted">Horas validadas:</span> {{ formatMinutes(assignment.approved_minutes) }}</p>
 <p><span class="font-medium text-highlighted">Carga horária em falta:</span> {{ formatMinutes(Math.max(0, Number(assignment.required_minutes || 0) - Number(assignment.approved_minutes || 0))) }}</p>
 </div>
 </template>
 <template #footer>
 <UButton
 v-if="normalizedStatus === 'interrupted' && assignment.student"
 label="Propor nova colocação"
 color="neutral"
 variant="outline"
 @click="openStudentDetail(assignment.student)"
 />
 </template>
 </UPageCard>

 <div v-if="activeSection === 'company'" class="grid items-stretch gap-4 xl:grid-cols-[minmax(320px,0.85fr)_minmax(0,1.45fr)]">
 <UPageCard variant="subtle" class="h-full">
 <template #body>
 <div class="flex h-full flex-col gap-4">
 <div class="flex flex-wrap items-start justify-between gap-3">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-users" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Tutor da empresa</h2>
 </div>
 <UBadge :color="assignmentOperationalStateColor(operationalState)" variant="subtle">
 {{ assignmentOperationalStateLabel(operationalState) }}
 </UBadge>
 </div>

 <UAlert v-if="tutorActionError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="tutorActionError" />
 <UAlert v-if="tutorActionSuccess" color="success" variant="soft" icon="i-lucide-circle-check" :title="tutorActionSuccess" />

 <div class="grid gap-3">
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Tutor atual</p>
 <p class="mt-1 font-medium text-highlighted">{{ assignment.company_tutor_name || 'Sem tutor atribuído' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Contacto</p>
 <p class="mt-1 break-words text-sm text-highlighted">
 {{ assignment.company_tutor_email || '—' }}<span v-if="assignment.company_tutor_phone"> · {{ assignment.company_tutor_phone }}</span>
 </p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Função</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ assignment.company_tutor_position || '—' }}</p>
 </div>
 </div>

 <div
 v-if="['needs_reassignment', 'orphaned'].includes(operationalState)"
 :class="[
 'flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3',
 operationalState === 'orphaned'
 ? 'border-error/30 bg-error/5'
 : 'border-warning/30 bg-warning/5'
 ]"
 >
 <div class="flex items-center gap-2">
 <UIcon
 :name="operationalState === 'orphaned' ? 'i-lucide-circle-alert' : 'i-lucide-user-round-x'"
 :class="operationalState === 'orphaned' ? 'size-5 text-error' : 'size-5 text-warning'"
 />
 <p class="text-sm font-medium text-highlighted">
 {{ operationalState === 'orphaned' ? 'Responsabilidade inconsistente' : 'Tutor por atribuir' }}
 </p>
 </div>
 <UButton
 v-if="['needs_reassignment', 'orphaned'].includes(operationalState)"
 size="sm"
 icon="i-lucide-user-check"
 label="Atribuir tutor"
 :disabled="!activeTutorOptions.length"
 @click="openTutorChange('assign')"
 />
 </div>

 <div v-else-if="operationalState === 'assigned_to_tutor'" class="mt-auto flex flex-wrap justify-end gap-2 border-t border-default pt-4">
 <UButton size="sm" icon="i-lucide-user-check" label="Substituir tutor" @click="openTutorChange('replace')" />
 <UButton size="sm" color="error" variant="outline" icon="i-lucide-user-minus" label="Remover tutor" @click="openTutorChange('remove')" />
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard variant="subtle" class="h-full">
 <template #body>
 <div class="flex h-full flex-col">
 <div class="mb-4 flex flex-wrap items-start justify-between gap-3">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-building-2" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Estágio e empresa</h2>
 </div>
 <UBadge color="neutral" variant="subtle">{{ internshipStatusLabel }}</UBadge>
 </div>

 <div class="grid gap-3 sm:grid-cols-2">
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3 sm:col-span-2">
 <p class="text-xs font-medium uppercase text-muted">Estágio</p>
 <p class="mt-1 font-medium text-highlighted">{{ assignment.internship?.title || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3 sm:col-span-2">
 <p class="text-xs font-medium uppercase text-muted">Empresa</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ assignment.internship?.company_name || assignment.internship?.company?.name || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Unidade</p>
 <p class="mt-1 text-sm text-highlighted">{{ assignment.company_location_name || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Curso</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ assignment.internship?.course_name || assignment.internship?.course?.name || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Início planeado</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ assignment.internship?.start_date || '—' }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Fim planeado</p>
 <p class="mt-1 text-sm font-medium text-highlighted">{{ assignment.internship?.end_date || '—' }}</p>
 </div>
 </div>

 <div class="mt-4 rounded-lg border border-default px-4 py-3">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-sticky-note" class="size-4 text-primary" />
 <p class="text-sm font-medium text-highlighted">Nota da atribuição</p>
 </div>
 <p class="mt-2 whitespace-pre-line text-sm text-toned">{{ assignment.note || 'Sem nota registada.' }}</p>
 </div>
 </div>
 </template>
 </UPageCard>
 </div>

 <div v-if="activeSection === 'followup'" class="space-y-4">
 <UPageCard title="Acompanhamento" icon="i-lucide-message-square-text" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <UButton label="Novo registo" icon="i-lucide-clipboard-plus" @click="openCreateFollowUpRecord" />
 <div class="flex flex-wrap items-center gap-3">
 <UCheckbox v-model="includeArchivedFollowUp" label="Incluir arquivados" @update:model-value="() => loadFollowUpRecords()" />
 <UButton size="sm" color="neutral" variant="outline" icon="i-lucide-refresh-cw" @click="loadFollowUpRecords" />
 </div>
 </div>
 <div class="grid gap-3 lg:grid-cols-[minmax(260px,1fr)_180px_220px_160px]">
 <UFormField label="Pesquisar">
 <UInput v-model="followUpSearch" icon="i-lucide-search" placeholder="Pesquisar acompanhamento" />
 </UFormField>
 <UFormField label="Tipo">
 <USelect v-model="followUpTypeFilter" :items="followUpTypeFilterOptions" />
 </UFormField>
 <UFormField label="Visibilidade">
 <USelect v-model="followUpVisibilityFilter" :items="followUpVisibilityFilterOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="followUpPageSize" :items="tablePageSizeOptions" />
 </UFormField>
 </div>
 <UAlert v-if="followUpSuccess" color="success" variant="soft" icon="i-lucide-circle-check" :title="followUpSuccess" />
 <UAlert v-if="followUpError && !followUpModalOpen" color="error" variant="soft" icon="i-lucide-circle-alert" :title="followUpError" />
 <UAlert v-if="followUpLoading" color="neutral" variant="soft" icon="i-lucide-loader" title="A carregar registos de acompanhamento..." />
 <div v-else-if="followUpEmpty" class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">
 Ainda não existem contactos ou visitas registados para este estágio.
 </div>
 <div v-else-if="!filteredFollowUpRecords.length" class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">
 Não existem registos para os filtros selecionados.
 </div>

 <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[520px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-40 px-4 py-3 text-left font-medium text-toned">Data</th>
 <th class="w-32 px-4 py-3 text-left font-medium text-toned">Tipo</th>
 <th class="w-36 px-4 py-3 text-left font-medium text-toned">Participantes</th>
 <th class="w-36 px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-36 px-4 py-3 text-right font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="item in paginatedFollowUpRecords" :key="item.id">
 <td class="px-4 py-3 align-top text-toned">{{ formatFollowUpDate(item.contact_date) }}</td>
 <td class="px-4 py-3 align-top text-toned">{{ followUpContactTypeLabel(item.contact_type) }}</td>
 <td class="px-4 py-3 align-top text-toned">
 <p>{{ followUpParticipantLabel(item.participants) }}</p>
 </td>
 <td class="px-4 py-3 align-top">
 <div class="flex flex-wrap gap-1">
 <UBadge :color="followUpVisibilityColor(item.visibility)" variant="subtle">{{ followUpVisibilityLabel(item.visibility) }}</UBadge>
 <UBadge v-if="item.requires_follow_up" color="warning" variant="subtle">Seguimento</UBadge>
 <UBadge v-if="item.archived_at" color="error" variant="subtle">Arquivado</UBadge>
 </div>
 </td>
 <td class="px-4 py-3 align-top">
 <div class="flex justify-end gap-1">
 <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openFollowUpDetail(item)" />
 <TableActionButton v-if="!item.archived_at" label="Editar registo" icon="i-lucide-pencil" @click="startEditFollowUpRecord(item)" />
 <TableActionButton v-if="!item.archived_at" label="Arquivar registo" icon="i-lucide-archive" color="error" :loading="followUpAction === `delete-${item.id}`" @click="removeFollowUpRecord(item)" />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 <div v-if="!followUpLoading && !followUpEmpty" class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">{{ filteredFollowUpRecords.length }} registo(s) encontrado(s).</p>
 <UPagination
 :page="followUpPage"
 :items-per-page="followUpPageSize"
 :total="filteredFollowUpRecords.length"
 :sibling-count="1"
 show-edges
 @update:page="followUpPage = Math.min($event, followUpTotalPages)"
 />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>

 <div v-if="activeSection === 'closure'" class="grid items-stretch gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(360px,0.8fr)]">
 <UPageCard variant="subtle" class="h-full">
 <template #body>
 <div class="flex h-full flex-col gap-4">
 <div class="flex flex-wrap items-start justify-between gap-3">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-clipboard-check" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">Fecho formal do estágio</h2>
 </div>
 <UBadge :color="directorAssignmentStatusColor(assignment.status)" variant="subtle">
 {{ assignmentStatusLabel(assignment.status) }}
 </UBadge>
 </div>

 <div class="grid gap-3 sm:grid-cols-3">
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-clock-3" class="size-5" />
 <p class="text-xs font-medium uppercase">Horas aprovadas</p>
 </div>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatMinutes(assignment.approved_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <div class="flex items-center gap-2 text-primary">
 <UIcon name="i-lucide-target" class="size-5" />
 <p class="text-xs font-medium uppercase">Horas exigidas</p>
 </div>
 <p class="mt-2 text-xl font-semibold text-highlighted">{{ formatMinutes(assignment.required_minutes) }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 p-3">
 <div class="flex items-center gap-2 text-primary">
 <UIcon :name="canComplete ? 'i-lucide-circle-check' : 'i-lucide-hourglass'" class="size-5" />
 <p class="text-xs font-medium uppercase">Conclusão</p>
 </div>
 <p class="mt-2 text-sm font-semibold text-highlighted">
 {{ checklistLoading ? 'A atualizar...' : (canComplete ? 'Pronto para concluir' : 'Com pendências') }}
 </p>
 </div>
 </div>

 <div
 :class="[
 'flex items-start gap-3 rounded-lg border px-4 py-3',
 canComplete
 ? 'border-success/30 bg-success/5'
 : canShowCompleteAction
 ? 'border-warning/30 bg-warning/5'
 : 'border-default bg-elevated/30'
 ]"
 >
 <UIcon
 :name="canComplete ? 'i-lucide-circle-check' : canShowCompleteAction ? 'i-lucide-triangle-alert' : 'i-lucide-info'"
 :class="canComplete ? 'mt-0.5 size-5 text-success' : canShowCompleteAction ? 'mt-0.5 size-5 text-warning' : 'mt-0.5 size-5 text-muted'"
 />
 <div>
 <p class="text-sm font-medium text-highlighted">
 {{ canComplete ? 'O estágio pode ser concluído formalmente.' : canShowCompleteAction ? 'Ainda existem requisitos por cumprir.' : 'Conclusão indisponível no estado atual.' }}
 </p>
 <p v-if="canShowCompleteAction && !canComplete" class="mt-1 text-sm text-toned">
 {{ completionChecklistHelper || 'Consulte o resumo operacional deste estágio.' }}
 </p>
 </div>
 </div>

 <div class="mt-auto flex flex-wrap justify-end gap-2 border-t border-default pt-4">
 <UButton
 v-if="canShowCloseEarlyAction"
 label="Encerrar antecipadamente"
 color="warning"
 variant="outline"
 :loading="acting === 'closed_early'"
 @click="openCloseEarlyModal"
 />
 <UButton
 v-if="canShowCompleteAction"
 label="Concluir estágio"
 icon="i-lucide-clipboard-check"
 :loading="acting === 'completed'"
 :disabled="checklistLoading || !canComplete"
 @click="openCompleteModal"
 />
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard variant="subtle" class="h-full">
 <template #body>
 <div class="flex h-full flex-col gap-4">
 <div class="flex items-center gap-2">
 <UIcon name="i-lucide-file-text" class="size-5 text-primary" />
 <h2 class="font-semibold text-highlighted">{{ FINAL_DAILY_LOG_MAP_TITLE }}</h2>
 </div>

 <p class="text-sm text-toned">{{ FINAL_DAILY_LOG_MAP_DESCRIPTION }}</p>

 <UAlert
 v-if="finalMapError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="finalMapError"
 />

 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="text-xs font-medium uppercase text-muted">Disponibilidade</p>
 <div class="mt-2 flex items-center gap-2">
 <UIcon
 :name="canGenerateFinalDailyLogMap ? 'i-lucide-file-check' : 'i-lucide-lock-keyhole'"
 :class="canGenerateFinalDailyLogMap ? 'size-5 text-success' : 'size-5 text-muted'"
 />
 <p class="text-sm font-medium text-highlighted">
 {{ canGenerateFinalDailyLogMap ? 'Documento disponível' : FINAL_DAILY_LOG_MAP_UNAVAILABLE_MESSAGE }}
 </p>
 </div>
 </div>

 <div class="mt-auto border-t border-default pt-4">
 <UButton
 :label="FINAL_DAILY_LOG_MAP_ACTION_LABEL"
 icon="i-lucide-file-text"
 :loading="finalMapLoading"
 :disabled="!canGenerateFinalDailyLogMap"
 block
 @click="generateFinalDailyLogMapPdf"
 />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>

 <div v-if="activeSection === 'documents'" class="space-y-4">
 <UPageCard title="Documentos" icon="i-lucide-folder-open" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <UButton label="Novo documento" icon="i-lucide-file-plus" :disabled="!canUploadDocuments" @click="openCreateDocumentModal" />
 <UButton size="sm" color="neutral" variant="outline" icon="i-lucide-refresh-cw" @click="loadDocuments" />
 </div>
 <div class="grid gap-3 md:grid-cols-[minmax(260px,1fr)_220px_160px]">
 <UFormField label="Pesquisar">
 <UInput v-model="documentSearch" icon="i-lucide-search" placeholder="Pesquisar documentos" />
 </UFormField>
 <UFormField label="Estado">
 <USelect v-model="documentStatusFilter" :items="documentStatusFilterOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="documentPageSize" :items="tablePageSizeOptions" />
 </UFormField>
 </div>
 <UAlert v-if="documentSuccess" color="success" variant="soft" icon="i-lucide-circle-check" :title="documentSuccess" />
 <UAlert
 v-if="documentsError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="documentsError"
 />
 <UAlert v-if="reviewError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="reviewError" />
 <UAlert
 v-if="!canUploadDocuments"
 color="info"
 variant="soft"
 icon="i-lucide-info"
 title="O carregamento de documentos está disponível apenas em contexto de direção de curso."
 />

 <div v-if="documentsLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
 A carregar documentos...
 </div>

 <div v-else-if="documentsEmpty" class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">
 Ainda não existem documentos associados a este estágio.
 </div>
 <div v-else-if="!filteredDocuments.length" class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">
 Não existem documentos para os filtros selecionados.
 </div>

 <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Documento</th>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Modelo</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Carregado</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Revisto</th>
 <th class="w-[10%] px-4 py-3 text-right font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="item in paginatedDocuments" :key="item.id">
 <td class="px-4 py-3 align-top">
 <p class="font-medium text-highlighted"><TableText :value="item.name || 'Documento sem nome'" /></p>
 <p class="text-xs text-toned">Por {{ item.uploaded_by || '—' }}</p>
 <p v-if="item.status === 'rejected'" class="mt-1 text-xs text-error">
 {{ item.review_comment || 'Rejeitado sem comentário registado.' }}
 </p>
 </td>
 <td class="px-4 py-3 align-top text-toned"><TableText :value="linkedTemplateLabel(item)" /></td>
 <td class="px-4 py-3 align-top">
 <UBadge :color="directorAssignmentDocumentStatusColor(item.status)" variant="subtle">
 {{ directorAssignmentDocumentStatusLabel(item.status) }}
 </UBadge>
 </td>
 <td class="px-4 py-3 align-top text-toned">{{ formatDocumentDate(item.uploaded_at || item.created_at) }}</td>
 <td class="px-4 py-3 align-top text-toned">{{ formatDocumentDate(item.reviewed_at) }}</td>
 <td class="px-4 py-3 align-top">
 <div class="flex justify-end gap-1">
 <TableActionButton v-if="item.file" label="Abrir documento" icon="i-lucide-eye" @click="openDocumentFile(item)" />
 <TableActionButton v-if="item.file" label="Descarregar documento" icon="i-lucide-download" @click="downloadDocumentFile(item)" />
 <TableActionButton label="Editar documento" icon="i-lucide-pencil" @click="startEditDocument(item)" />
 <TableActionButton v-if="canReviewDocument(item)" label="Validar documento" icon="i-lucide-check" color="success" :loading="documentAction === `validate-${item.id}`" @click="validateDocument(item)" />
 <TableActionButton v-if="canReviewDocument(item)" label="Rejeitar documento" icon="i-lucide-x" color="warning" :loading="documentAction === `reject-${item.id}`" @click="openRejectModal(item)" />
 <TableActionButton label="Eliminar documento" icon="i-lucide-trash" color="error" :loading="documentAction === `delete-${item.id}`" @click="deleteDocument(item)" />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 <div v-if="!documentsLoading && !documentsEmpty" class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">{{ filteredDocuments.length }} documento(s) encontrado(s).</p>
 <UPagination
 :page="documentPage"
 :items-per-page="documentPageSize"
 :total="filteredDocuments.length"
 :sibling-count="1"
 show-edges
 @update:page="documentPage = Math.min($event, documentTotalPages)"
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

 <UModal
 v-model:open="documentModalOpen"
 :title="documentModalTitle"
 :ui="{ content: 'sm:max-w-xl' }"
 @update:open="value => { if (!value) closeDocumentModal() }"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="templatesError"
 color="info"
 variant="soft"
 icon="i-lucide-info"
 title="Os modelos não estão disponíveis de momento."
 :description="`${templatesError} Pode continuar sem associar modelo.`"
 />
 <UAlert
 v-if="uploadFormError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="uploadFormError"
 />

 <UFormField label="Nome" required :error="uploadFieldErrors.name">
 <UInput v-model="uploadForm.name" placeholder="Ex.: Plano de estágio assinado" :disabled="!canUploadDocuments || Boolean(documentAction)" />
 </UFormField>

 <UFormField label="Modelo" :error="uploadFieldErrors.template">
 <USelect
 v-model="uploadForm.template"
 :items="templateSelectItems"
 placeholder="Sem modelo"
 :loading="templatesLoading"
 :disabled="!canUploadDocuments || Boolean(documentAction)"
 />
 </UFormField>

 <UFormField :label="editingDocumentId ? 'Substituir ficheiro' : 'Ficheiro'" :required="!editingDocumentId" :error="uploadFieldErrors.file">
 <UInput
 type="file"
 accept=".pdf,.doc,.docx"
 :disabled="!canUploadDocuments || Boolean(documentAction)"
 @change="onDocumentFileChange"
 />
 </UFormField>

 <p v-if="uploadForm.file" class="text-sm text-toned">
 Ficheiro selecionado: {{ uploadForm.file.name }}
 </p>
 <p v-else-if="editingDocumentId" class="text-sm text-toned">
 Deixe o ficheiro vazio para manter o documento atual.
 </p>
 </div>
 </template>

 <template #footer>
 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="Boolean(documentAction)" @click="closeDocumentModal" />
 <UButton
 :label="editingDocumentId ? 'Guardar alterações' : 'Carregar documento'"
 icon="i-lucide-save"
 :loading="documentAction === 'upload' || documentAction === `update-${editingDocumentId}`"
 :disabled="!canUploadDocuments"
 @click="submitDocumentUpload"
 />
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="followUpDetailOpen"
 title="Detalhe do acompanhamento"
 :ui="{ content: 'sm:max-w-2xl' }"
 >
 <template #body>
 <div v-if="selectedFollowUpRecord" class="space-y-4 text-sm">
 <div class="grid gap-3 md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Data:</span> {{ formatFollowUpDate(selectedFollowUpRecord.contact_date) }}</p>
 <p><span class="font-medium text-highlighted">Tipo:</span> {{ followUpContactTypeLabel(selectedFollowUpRecord.contact_type) }}</p>
 <p><span class="font-medium text-highlighted">Participantes:</span> {{ followUpParticipantLabel(selectedFollowUpRecord.participants) }}</p>
 <p><span class="font-medium text-highlighted">Criado por:</span> {{ selectedFollowUpRecord.created_by_name || '—' }}</p>
 </div>

 <div v-if="selectedFollowUpRecord.participant_notes" class="rounded-lg border border-default bg-elevated/30 px-3 py-2 text-toned">
 <span class="font-medium text-highlighted">Notas dos participantes:</span> {{ selectedFollowUpRecord.participant_notes }}
 </div>

 <div>
 <p class="font-medium text-highlighted">Resumo</p>
 <p class="mt-1 whitespace-pre-wrap text-toned">{{ selectedFollowUpRecord.summary || '—' }}</p>
 </div>

 <div v-if="selectedFollowUpRecord.next_steps">
 <p class="font-medium text-highlighted">Próxima ação</p>
 <p class="mt-1 whitespace-pre-wrap text-toned">{{ selectedFollowUpRecord.next_steps }}</p>
 </div>

 <div v-if="selectedFollowUpRecord.internal_notes" class="rounded-lg border border-default bg-elevated/30 px-3 py-2">
 <p class="font-medium text-highlighted">Observações internas</p>
 <p class="mt-1 whitespace-pre-wrap text-toned">{{ selectedFollowUpRecord.internal_notes }}</p>
 </div>

 <div class="flex flex-wrap gap-2">
 <UBadge :color="followUpVisibilityColor(selectedFollowUpRecord.visibility)" variant="subtle">
 {{ followUpVisibilityLabel(selectedFollowUpRecord.visibility) }}
 </UBadge>
 <UBadge v-if="selectedFollowUpRecord.requires_follow_up" color="warning" variant="subtle">
 Requer seguimento<span v-if="selectedFollowUpRecord.follow_up_due_date"> · {{ selectedFollowUpRecord.follow_up_due_date }}</span>
 </UBadge>
 <UBadge v-if="selectedFollowUpRecord.archived_at" color="error" variant="subtle">Arquivado</UBadge>
 </div>

 <div v-if="selectedFollowUpRecord.archived_at" class="rounded-lg border border-error/30 bg-error/5 px-3 py-2 text-toned">
 <span class="font-medium text-highlighted">Arquivo:</span>
 {{ formatFollowUpDate(selectedFollowUpRecord.archived_at) }}<span v-if="selectedFollowUpRecord.archive_reason"> · {{ selectedFollowUpRecord.archive_reason }}</span>
 </div>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-3">
 <UButton label="Fechar" color="neutral" variant="outline" @click="followUpDetailOpen = false" />
 <UButton
 v-if="selectedFollowUpRecord && !selectedFollowUpRecord.archived_at"
 label="Editar"
 icon="i-lucide-pencil"
 @click="editSelectedFollowUpRecord"
 />
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="followUpModalOpen"
 :title="followUpFormTitle"
 description="Registe contactos, visitas e próximos passos do acompanhamento."
 :ui="{ content: 'sm:max-w-2xl' }"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert v-if="followUpError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="followUpError" />

 <UFormField label="Data" required :error="followUpFieldErrors.contact_date">
 <UInput v-model="followUpForm.contact_date" type="datetime-local" />
 </UFormField>

 <div class="grid gap-3">
 <UFormField label="Tipo de contacto">
 <USelect v-model="followUpForm.contact_type" :items="followUpContactTypeOptions" />
 </UFormField>

 <UFormField label="Participantes">
 <USelect v-model="followUpForm.participants" :items="followUpParticipantOptions" />
 </UFormField>
 </div>

 <UFormField label="Notas dos participantes" :error="followUpFieldErrors.participant_notes">
 <UInput v-model="followUpForm.participant_notes" placeholder="Ex.: encarregado de educação, outro contacto" />
 </UFormField>

 <UFormField label="Resumo" required :error="followUpFieldErrors.summary">
 <UTextarea v-model="followUpForm.summary" :rows="4" placeholder="Registe o essencial do contacto." />
 </UFormField>

 <UFormField label="Observações internas" :error="followUpFieldErrors.internal_notes">
 <UTextarea v-model="followUpForm.internal_notes" :rows="3" placeholder="Visível apenas pela escola." />
 </UFormField>

 <UFormField label="Próxima ação" :error="followUpFieldErrors.next_steps">
 <UTextarea v-model="followUpForm.next_steps" :rows="3" placeholder="Opcional" />
 </UFormField>

 <div class="grid gap-3">
 <div class="space-y-3">
 <UCheckbox v-model="followUpForm.requires_follow_up" label="Requer novo contacto" />

 <UFormField v-if="followUpForm.requires_follow_up" label="Data prevista" required :error="followUpFieldErrors.follow_up_due_date">
 <UInput v-model="followUpForm.follow_up_due_date" type="date" />
 </UFormField>
 </div>

 <UFormField label="Visibilidade" :error="followUpFieldErrors.visibility">
 <USelect v-model="followUpForm.visibility" :items="followUpVisibilityOptions" />
 </UFormField>
 </div>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-3">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="Boolean(followUpAction)" @click="closeFollowUpModal" />
 <UButton
 :label="editingFollowUpRecordId ? 'Atualizar registo' : 'Guardar registo'"
 icon="i-lucide-save"
 :loading="followUpAction === 'create' || followUpAction === `update-${editingFollowUpRecordId}`"
 @click="submitFollowUpRecord"
 />
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="completeModalOpen"
 title="Concluir estágio"
 description="Esta ação marca formalmente o estágio como concluído."
 >
 <template #body>
 <div class="space-y-3 text-sm text-toned">
 <p>Confirme que pretende concluir este estágio.</p>
 <p>Nesta fase, a conclusão exige apenas que os bloqueios da plataforma mínimos estejam resolvidos.</p>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-3">
 <UButton
 label="Cancelar"
 color="neutral"
 variant="outline"
 :disabled="acting === 'completed'"
 @click="completeModalOpen = false"
 />
 <UButton
 label="Confirmar conclusão"
 color="info"
 :loading="acting === 'completed'"
 @click="confirmCompleteAssignment"
 />
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="tutorChangeOpen"
 :title="tutorChangeMode === 'remove' ? 'Remover tutor' : (tutorChangeMode === 'replace' ? 'Substituir tutor' : 'Atribuir tutor')"
 description="A alteração fica registado no histórico do estágio."
 >
 <template #body>
 <div class="space-y-4">
 <UFormField v-if="tutorChangeMode !== 'remove'" label="Tutor">
 <USelect v-model="selectedTutorId" :items="activeTutorOptions" placeholder="Selecionar tutor" />
 </UFormField>
 <UFormField :label="tutorChangeMode === 'remove' ? 'Motivo' : 'Motivo/nota'">
 <UInput v-model="tutorChangeReason" placeholder="Indique o motivo da alteração" />
 </UFormField>
 <UAlert v-if="tutorActionError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="tutorActionError" />
 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="tutorActionLoading" @click="tutorChangeOpen = false" />
 <UButton
 :label="tutorChangeMode === 'remove' ? 'Remover tutor' : 'Guardar'"
 :color="tutorChangeMode === 'remove' ? 'error' : 'primary'"
 :loading="tutorActionLoading"
 @click="submitTutorChange"
 />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="closeEarlyModalOpen"
 title="Encerrar antecipadamente"
 description="Registe o motivo do encerramento formal antecipado deste estágio."
 >
 <template #body>
 <div class="space-y-4">
 <UFormField
 label="Motivo"
 required
 :error="closeEarlyReasonError"
 >
 <UTextarea
 v-model="closeEarlyReason"
 :rows="4"
 placeholder="Explique o motivo do encerramento antecipado."
 />
 </UFormField>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-3">
 <UButton
 label="Cancelar"
 color="neutral"
 variant="outline"
 :disabled="acting === 'closed_early'"
 @click="closeEarlyModalOpen = false"
 />
 <UButton
 label="Confirmar encerramento"
 color="warning"
 :loading="acting === 'closed_early'"
 @click="confirmCloseEarlyAssignment"
 />
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="rejectModalOpen"
 title="Rejeitar documento"
 description="Indique o motivo da rejeição antes de concluir a revisão."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="reviewError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="reviewError"
 />

 <UFormField
 label="Comentário de revisão"
 required
 :error="rejectFieldError"
 >
 <UTextarea
 v-model="rejectComment"
 :rows="4"
 placeholder="Explique o que precisa de ser corrigido."
 />
 </UFormField>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-3">
 <UButton
 label="Cancelar"
 color="neutral"
 variant="outline"
 @click="rejectModalOpen = false"
 />
 <UButton
 label="Rejeitar"
 color="warning"
 :loading="Boolean(rejectTarget && documentAction === `reject-${rejectTarget.id}`)"
 @click="submitRejectDocument"
 />
 </div>
 </template>
 </UModal>
</template>
