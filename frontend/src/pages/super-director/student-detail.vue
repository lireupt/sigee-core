<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import StudentResearchConsentSection from '../../components/consents/StudentResearchConsentSection.vue'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
  createSuperDirectorEnrollment,
  companyInviteStatusLabel,
  enrollmentStatusLabel,
  enrollmentStatusSeverity,
  fetchAvailableSchoolYears,
  fetchSuperDirectorClassGroups,
  fetchCurricularYears,
  fetchSuperDirectorCourses,
  fetchSuperDirectorStudentAssignments,
  fetchSuperDirectorStudentDetail,
  fetchSuperDirectorStudentTimesheetProgress,
  formatSuperDirectorDateTime,
  summarizeSuperDirectorError,
  updateSuperDirectorStudentAdministrativeData,
  renewSuperDirectorEnrollment,
  updateSuperDirectorEnrollment,
  assignmentStatusLabel,
  type SuperDirectorAssignment,
  type SuperDirectorClassGroup,
  type CurricularYearOption,
  type SuperDirectorEnrollment,
  type SuperDirectorStudentDetail,
  type SuperDirectorTimesheetProgress
} from '../../utils/superDirector'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const activeYearCode = ref('')
const student = ref<SuperDirectorStudentDetail | null>(null)
const assignments = ref<SuperDirectorAssignment[]>([])
const timesheetProgress = ref<SuperDirectorTimesheetProgress[]>([])
const schoolYears = ref<Array<{ id: number, code: string }>>([])
const courses = ref<Array<{ id: number, name: string, code?: string }>>([])
const curricularYears = ref<CurricularYearOption[]>([])
const classGroups = ref<SuperDirectorClassGroup[]>([])
const classGroupsLoading = ref(false)
const previousAssignments = ref<SuperDirectorAssignment[]>([])
const timesheetProgressLoading = ref(false)
const timesheetProgressError = ref('')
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

const enrollmentOpen = ref(false)
const enrollmentMode = ref<'create' | 'edit'>('create')
const editingEnrollmentId = ref<number | null>(null)
const enrollmentError = ref('')

const enrollmentForm = reactive({
  previous_enrollment_id: 0,
  school_year_id: 0,
  course: 0,
  class_group_ref_id: undefined as number | undefined,
  curricular_year: '',
  status: 'enrolled',
  continuation_status: 'none',
  continuation_assignment_id: 'none',
  continuation_note: ''
})

const statusOptions = [
  { label: 'Ativo', value: 'enrolled' },
  { label: 'Suspenso', value: 'suspended' },
  { label: 'Concluído', value: 'completed' },
  { label: 'Transferido', value: 'transferred_out' },
  { label: 'Desistente', value: 'dropped_out' }
]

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
const schoolYearOptions = computed(() =>
  schoolYears.value.map(item => ({
    label: item.code,
    value: item.id
  }))
)
const courseOptions = computed(() =>
  courses.value.map(item => ({
    label: item.code ? `${item.name} (${item.code})` : item.name,
    value: item.id
  }))
)
const curricularYearOptions = computed(() =>
  curricularYears.value.map(item => ({
    label: item.label || `${item.value}.º ano`,
    value: String(item.value)
  }))
)
const classGroupOptions = computed(() => {
  const schoolYearId = Number(enrollmentForm.school_year_id || 0)
  const courseId = Number(enrollmentForm.course || 0)
  const curricularYear = Number(enrollmentForm.curricular_year || 0)
  if (!schoolYearId || !courseId || !curricularYear) return []
  return classGroups.value
    .filter(item =>
      item.is_active !== false
      && Number(item.school_year || 0) === schoolYearId
      && Number(item.course || 0) === courseId
      && Number(item.curricular_year || 0) === curricularYear
    )
    .map(item => ({
      label: item.label && item.label !== item.code ? `${item.label} (${item.code})` : item.code,
      value: item.id
    }))
})
const previousEnrollmentOptions = computed(() =>
  (student.value?.enrollment_history || []).map(item => ({
    label: `${item.school_year || 'Ano letivo'} · ${item.course_name || 'Curso'} · ${item.curricular_year || '—'}.º ano`,
    value: item.id || 0
  })).filter(item => item.value)
)
const selectedPreviousEnrollment = computed(() =>
  (student.value?.enrollment_history || []).find(item => item.id === enrollmentForm.previous_enrollment_id) || null
)
const isRenewalCreate = computed(() => enrollmentMode.value === 'create' && Boolean(enrollmentForm.previous_enrollment_id))
// Reka UI (Nuxt UI v3) não permite SelectItem com value === ''. Usamos 'none'
// como sentinela na UI e convertemos para '' ao gravar a matrícula.
const NO_CONTINUATION = 'none'
const continuationStatusOptions = [
  { label: 'Sem decisão de continuidade', value: NO_CONTINUATION },
  { label: 'Abrir continuidade do estágio', value: 'approved' },
  { label: 'Não abrir continuidade do estágio', value: 'rejected' },
  { label: 'Deixar decisão pendente', value: 'pending' }
]
const previousAssignmentOptions = computed(() =>
  previousAssignments.value.map(item => ({
    label: `${item.internship?.title || 'Estágio'} · ${assignmentStatusLabel(item.status)}`,
    value: String(item.id)
  }))
)
const hasEnrollmentInActiveYear = computed(() => {
  if (!currentEnrollment.value || !activeYearCode.value) return false
  return String(currentEnrollment.value.school_year || '').trim() === String(activeYearCode.value).trim()
})
const canCreateEnrollment = computed(() => !hasEnrollmentInActiveYear.value)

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
  const year = currentEnrollment.value?.school_year
  if (!year) return null
  return timesheetProgress.value.find(item => item.academic_year === year) || null
})
const activeAssignment = computed(() => primaryAssignment.value)
const assignmentCompanyName = computed(() =>
  activeAssignment.value?.internship?.company_name
  || activeAssignment.value?.internship?.company?.name
  || '—'
)
const approvedMinutes = computed(() => Number((activeAssignment.value as { approved_minutes?: number } | null)?.approved_minutes || currentYearProgress.value?.total_minutes || 0))
const requiredMinutes = computed(() => Number((activeAssignment.value as { required_minutes?: number } | null)?.required_minutes || currentEnrollment.value?.required_total_minutes || currentYearProgress.value?.required_minutes || 0))
const remainingMinutes = computed(() => requiredMinutes.value ? Math.max(requiredMinutes.value - approvedMinutes.value, 0) : Number(currentYearProgress.value?.remaining_minutes || 0))
const executionProgressPercent = computed(() => requiredMinutes.value ? Math.round(Math.min(approvedMinutes.value / requiredMinutes.value, 1) * 100) : 0)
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
  const formatted = formatSuperDirectorDateTime(value)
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

function enrollmentDetailRows(item: SuperDirectorEnrollment) {
  return [
    { label: 'Processo', value: item.student_number || student.value?.student_number || '—' },
    { label: 'Ano letivo', value: item.school_year || '—' },
    { label: 'Curso', value: item.course_name || '—' },
    { label: 'Turma', value: item.class_group || item.class_group_label || '—' },
    { label: 'Ano de escolaridade', value: item.curricular_year != null ? String(item.curricular_year) : '—' },
    { label: 'Estado', value: enrollmentStatusLabel(item.status) }
  ]
}

function assignmentDetailRows(item: SuperDirectorAssignment) {
  return [
    { label: 'Estágio', value: item.internship?.title || '—' },
    { label: 'Empresa', value: item.internship?.company_name || item.internship?.company?.name || '—' },
    { label: 'Curso', value: item.internship?.course_name || item.internship?.course?.name || '—' },
    { label: 'Tutor', value: item.company_tutor_name || '—' },
    { label: 'Unidade', value: item.company_location_name || '—' },
    { label: 'Estado', value: assignmentStatusLabel(item.status) }
  ]
}

function assignmentStatusColor(status?: string | null) {
  const normalized = String(status || '').trim().toLowerCase()
  if (normalized === 'accepted') return 'success'
  if (normalized === 'proposed') return 'warning'
  if (normalized === 'declined' || normalized === 'cancelled') return 'error'
  if (normalized === 'completed') return 'neutral'
  return 'neutral'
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

function resetEnrollmentForm(enrollment?: SuperDirectorEnrollment | null) {
  enrollmentForm.previous_enrollment_id = 0
  enrollmentForm.school_year_id = enrollment?.school_year_id || 0
  enrollmentForm.course = Number(enrollment?.course || 0)
  enrollmentForm.class_group_ref_id = enrollment?.class_group_ref_id ? Number(enrollment.class_group_ref_id) : undefined
  enrollmentForm.curricular_year = enrollment?.curricular_year != null ? String(enrollment.curricular_year) : ''
  enrollmentForm.status = enrollment?.status || 'enrolled'
  enrollmentForm.continuation_status = NO_CONTINUATION
  enrollmentForm.continuation_assignment_id = NO_CONTINUATION
  enrollmentForm.continuation_note = ''
  previousAssignments.value = []
}

function closeEnrollmentModal() {
  if (saving.value) return
  enrollmentOpen.value = false
  enrollmentError.value = ''
}

function summarizeEnrollmentModalError(caught: unknown) {
  return summarizeSuperDirectorError(caught, 'Não foi possível guardar a matrícula.')
}

async function loadCoursesForSchoolYear() {
  if (!auth.state.accessToken) return

  const selectedYear = schoolYears.value.find(item => item.id === enrollmentForm.school_year_id)

  try {
    const response = await fetchSuperDirectorCourses(auth.state.accessToken, {
      page_size: 200,
      managed: 1,
      school_year: selectedYear?.code || activeYearCode.value || undefined
    })
    courses.value = response.items
  } catch {
    courses.value = []
  }
}

async function loadClassGroupsForEnrollment() {
  classGroups.value = []
  if (!auth.state.accessToken || !enrollmentForm.school_year_id || !enrollmentForm.course || !enrollmentForm.curricular_year) return

  classGroupsLoading.value = true
  try {
    const response = await fetchSuperDirectorClassGroups(auth.state.accessToken, {
      active: '1',
      page_size: 500,
      school_year_id: enrollmentForm.school_year_id,
      course_id: enrollmentForm.course,
      curricular_year: enrollmentForm.curricular_year
    })
    classGroups.value = response.items
    if (!classGroupOptions.value.some(item => item.value === enrollmentForm.class_group_ref_id)) {
      enrollmentForm.class_group_ref_id = classGroupOptions.value.length === 1 ? classGroupOptions.value[0].value : undefined
    }
  } catch {
    classGroups.value = []
    enrollmentForm.class_group_ref_id = undefined
  } finally {
    classGroupsLoading.value = false
  }
}

async function loadPreviousAssignments() {
  previousAssignments.value = []
  if (!auth.state.accessToken || !studentId.value || !selectedPreviousEnrollment.value?.school_year) return

  try {
    const response = await fetchSuperDirectorStudentAssignments(
      auth.state.accessToken,
      studentId.value,
      selectedPreviousEnrollment.value.school_year
    )
    previousAssignments.value = response.items.filter(item =>
      ['accepted', 'interrupted', 'closed_early', 'completed'].includes(String(item.status || '').toLowerCase())
    )
  } catch {
    previousAssignments.value = []
  }
}

function openCreateEnrollment() {
  if (!canCreateEnrollment.value) return
  enrollmentMode.value = 'create'
  editingEnrollmentId.value = null
  const defaultYear = schoolYears.value.find(item => item.code === activeYearCode.value) || schoolYears.value[0]
  resetEnrollmentForm({
    school_year_id: defaultYear?.id || 0,
    status: 'enrolled'
  })
  enrollmentForm.previous_enrollment_id = student.value?.enrollment_history?.[0]?.id || 0
  success.value = ''
  error.value = ''
  enrollmentError.value = ''
  enrollmentOpen.value = true
}

function openEditEnrollment() {
  if (!currentEnrollment.value?.id) return
  enrollmentMode.value = 'edit'
  editingEnrollmentId.value = currentEnrollment.value.id
  resetEnrollmentForm(currentEnrollment.value)
  success.value = ''
  error.value = ''
  enrollmentError.value = ''
  enrollmentOpen.value = true
}

async function loadPage() {
  if (!auth.state.accessToken || !studentId.value) return

  loading.value = true
  error.value = ''
  timesheetProgress.value = []
  timesheetProgressError.value = ''

  try {
    const [context, years, studentData, assignmentData] = await Promise.all([
      fetchPlatformContext(auth.state.accessToken),
      fetchAvailableSchoolYears(auth.state.accessToken),
      fetchSuperDirectorStudentDetail(auth.state.accessToken, studentId.value),
      fetchSuperDirectorStudentAssignments(auth.state.accessToken, studentId.value)
    ])

    activeYearCode.value = context.active_school_year?.code || ''
    schoolYears.value = years
    student.value = studentData
    assignments.value = assignmentData.items
    curricularYears.value = await fetchCurricularYears(auth.state.accessToken)
  } catch (caught) {
    student.value = null
    assignments.value = []
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o detalhe do estudante.')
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
    student.value = await updateSuperDirectorStudentAdministrativeData(auth.state.accessToken, studentId.value, {
      full_name: studentForm.full_name.trim(),
      student_number: studentForm.student_number.trim(),
      nif: studentForm.nif.trim()
    })
    studentEditOpen.value = false
    success.value = 'Dados do estudante atualizados com sucesso.'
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
    timesheetProgress.value = await fetchSuperDirectorStudentTimesheetProgress(auth.state.accessToken, studentId.value)
  } catch (caught) {
    timesheetProgress.value = []
    timesheetProgressError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a progressão de horas.')
  } finally {
    timesheetProgressLoading.value = false
  }
}

async function saveEnrollment() {
  if (!auth.state.accessToken || !studentId.value) return

  saving.value = true
  error.value = ''
  success.value = ''
  enrollmentError.value = ''

  const payload = {
    student_id: Number(studentId.value),
    school_year_id: enrollmentForm.school_year_id,
    course: enrollmentForm.course,
    class_group_ref_id: enrollmentForm.class_group_ref_id,
    curricular_year: Number(enrollmentForm.curricular_year),
    status: enrollmentForm.status
  }

  try {
    if (isRenewalCreate.value) {
      const continuationStatus = enrollmentForm.continuation_status === NO_CONTINUATION ? '' : enrollmentForm.continuation_status
      const continuationAssignmentId = enrollmentForm.continuation_assignment_id === NO_CONTINUATION ? null : (enrollmentForm.continuation_assignment_id || null)
      await renewSuperDirectorEnrollment(auth.state.accessToken, {
        ...payload,
        previous_enrollment_id: enrollmentForm.previous_enrollment_id,
        continuation_assignment_id: continuationAssignmentId,
        continuation_status: continuationStatus,
        continuation_note: enrollmentForm.continuation_note.trim()
      })
      success.value = enrollmentForm.continuation_status === 'approved'
        ? 'Matrícula renovada com continuidade de estágio aprovada.'
        : enrollmentForm.continuation_status === 'rejected'
          ? 'Matrícula renovada sem abertura de continuidade de estágio.'
          : 'Matrícula renovada com sucesso.'
    } else if (enrollmentMode.value === 'create') {
      await createSuperDirectorEnrollment(auth.state.accessToken, payload)
      success.value = 'Matrícula criada com sucesso.'
    } else if (editingEnrollmentId.value) {
      await updateSuperDirectorEnrollment(auth.state.accessToken, editingEnrollmentId.value, payload)
      success.value = 'Matrícula atualizada com sucesso.'
    }

    enrollmentOpen.value = false
    enrollmentError.value = ''
    await loadPage()
  } catch (caught) {
    enrollmentError.value = summarizeEnrollmentModalError(caught)
  } finally {
    saving.value = false
  }
}

function goToAssignment(id?: number | string) {
  if (!id) return
  void router.push(`/super-director/assignments/${id}`)
}

function sectionPath(section: string) {
  return section === 'overview' ? `/super-director/students/${studentId.value}` : `/super-director/students/${studentId.value}/${section}`
}

function goToSection(section: string) {
  void router.push(sectionPath(section))
}

function goToDailyLog() {
  if (!activeAssignment.value?.id) return
  void router.push(`/super-director/assignments/${activeAssignment.value.id}`)
}

function goToFinalMap() {
  if (!activeAssignment.value?.id) return
  void router.push(`/super-director/assignments/${activeAssignment.value.id}`)
}

watch(
  () => enrollmentForm.school_year_id,
  async (nextValue, previousValue) => {
    if (!enrollmentOpen.value || nextValue === previousValue) return
    await loadCoursesForSchoolYear()
    if (!courses.value.some(item => item.id === enrollmentForm.course)) {
      enrollmentForm.course = 0
    }
    enrollmentForm.class_group_ref_id = undefined
    await loadClassGroupsForEnrollment()
  }
)

watch(
  () => [enrollmentForm.course, enrollmentForm.curricular_year],
  async () => {
    if (!enrollmentOpen.value) return
    enrollmentForm.class_group_ref_id = undefined
    await loadClassGroupsForEnrollment()
  }
)

watch(
  () => enrollmentOpen.value,
  async (value) => {
    if (!value) return
    await loadCoursesForSchoolYear()
    await loadClassGroupsForEnrollment()
  }
)

watch(
  () => enrollmentForm.previous_enrollment_id,
  async () => {
    enrollmentForm.continuation_assignment_id = NO_CONTINUATION
    await loadPreviousAssignments()
  }
)

onMounted(async () => {
  await loadPage()
  await loadTimesheetProgress()
})
</script>

<template>
  <UDashboardPanel id="super-director-student-detail">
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
            <h1 class="text-xl font-semibold text-highlighted">Detalhe do estudante</h1>
            <p class="text-sm text-toned">Leitura transversal do contexto, histórico e matrícula atual.</p>
          </div>

          <UButton
            label="Voltar"
            color="neutral"
            variant="outline"
            icon="i-lucide-arrow-left"
            @click="router.push('/super-director/students')"
          />
        </div>

        <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
        <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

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
              <UButton label="Voltar aos estudantes" color="neutral" @click="router.push('/super-director/students')" />
            </div>
          </div>
        </div>

        <template v-else-if="student">
          <section class="space-y-4 rounded-xl border border-default bg-elevated/20 p-4">
            <div class="flex flex-wrap items-start justify-between gap-4">
              <div class="min-w-0">
                <p class="text-xs font-medium uppercase tracking-wide text-toned">Aluno</p>
                <h2 class="truncate text-2xl font-semibold text-highlighted">{{ student.display_name || student.full_name || 'Estudante' }}</h2>
                <p class="mt-1 text-sm text-toned">{{ student.student_number || 'Sem processo' }} · {{ student.email || 'Sem email' }} · NIF {{ student.nif || '—' }}</p>
              </div>
              <div class="flex flex-wrap gap-2">
                <UButton label="Editar aluno" icon="i-lucide-pencil" color="neutral" variant="outline" @click="openStudentEdit" />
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
                <p class="font-medium text-highlighted">{{ formatMinutes(approvedMinutes) }} aprovadas · {{ executionPercentage }}</p>
                <div class="h-2 overflow-hidden rounded-full bg-muted">
                  <div
                    class="h-full rounded-full bg-primary transition-all"
                    :style="{ width: `${executionProgressPercent}%` }"
                  />
                </div>
                <p class="text-toned">{{ remainingMinutes ? formatMinutes(remainingMinutes) : '—' }} em falta</p>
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
                  <p><span class="font-medium text-highlighted">Horas aprovadas:</span> {{ formatMinutes(approvedMinutes) }}</p>
                  <p><span class="font-medium text-highlighted">Execução:</span> {{ executionPercentage }}</p>
                </div>
              </template>
            </UPageCard>
            <UPageCard title="Alertas" icon="i-lucide-bell" variant="subtle">
              <template #body>
                <div class="space-y-3">
                  <UAlert v-if="!student.nif" color="warning" variant="soft" icon="i-lucide-circle-alert" title="NIF em falta" />
                  <UAlert v-if="hasEnrollmentInActiveYear" color="info" variant="soft" icon="i-lucide-info" :title="`O estudante já tem matrícula no ano letivo ativo ${activeYearCode}.`" />
                  <UAlert v-if="!activeAssignment" color="neutral" variant="soft" icon="i-lucide-briefcase" title="Sem estágio ativo" />
                  <UAlert v-if="activeAssignment" color="info" variant="soft" icon="i-lucide-circle-check" title="Use as ações rápidas para abrir as áreas operacionais do estágio." />
                </div>
              </template>
            </UPageCard>
          </section>

          <section v-else-if="activeSection === 'enrollment'" class="space-y-4">
            <UPageCard title="Matrículas" icon="i-lucide-book-user" variant="subtle">
              <template #body>
                <div class="space-y-4">
                  <div class="flex flex-wrap gap-2">
                    <UButton label="Adicionar matrícula" icon="i-lucide-plus" :disabled="!canCreateEnrollment" @click="openCreateEnrollment" />
                    <UButton v-if="currentEnrollment" label="Editar matrícula atual" color="neutral" variant="outline" icon="i-lucide-pencil" @click="openEditEnrollment" />
                  </div>
                  <div class="w-full overflow-x-auto rounded-xl border border-default">
                    <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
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
                            <div class="flex flex-nowrap items-center gap-2">
                              <TableActionButton
                                label="Ver detalhe"
                                icon="i-lucide-eye"
                                @click="openHistoryDetail(makeHistoryAction({ id: `enrollment-detail-${String(item.id || item.school_year || 'current')}`, occurredAt: firstString(toRecord(item).created_at, toRecord(item).updated_at, item.school_year), type: 'Matrícula', title: `Matrícula ${item.school_year || ''}`.trim(), status: enrollmentStatusLabel(item.status), actor: actorLabel(toRecord(item)), details: enrollmentDetailRows(item) }))"
                              />
                              <TableActionButton
                                v-if="currentEnrollment?.id && item.id === currentEnrollment.id"
                                label="Editar matrícula"
                                icon="i-lucide-pencil"
                                @click="openEditEnrollment"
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
          </section>

          <section v-else-if="activeSection === 'internship'" class="space-y-4">
            <UPageCard title="Estágios" icon="i-lucide-briefcase-business" variant="subtle">
              <template #body>
                <div class="w-full overflow-x-auto rounded-xl border border-default">
                  <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
                    <thead class="bg-elevated/50">
                      <tr>
                        <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Estágio</th>
                        <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
                        <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Curso</th>
                        <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Tutor</th>
                        <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Unidade</th>
                        <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                        <th class="w-[6%] px-4 py-3 text-left font-medium text-toned">Ações</th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                      <tr v-if="!assignments.length"><td colspan="7" class="px-4 py-6 text-center text-toned">Não existem estágios para este estudante.</td></tr>
                      <tr v-for="item in assignments" :key="item.id">
                        <td class="px-4 py-3 text-toned"><TableText :value="item.internship?.title" /></td>
                        <td class="px-4 py-3 text-toned"><TableText :value="item.internship?.company_name || item.internship?.company?.name" /></td>
                        <td class="px-4 py-3 text-toned"><TableText :value="item.internship?.course_name || item.internship?.course?.name" /></td>
                        <td class="px-4 py-3 text-toned"><TableText :value="item.company_tutor_name" /></td>
                        <td class="px-4 py-3 text-toned"><TableText :value="item.company_location_name" /></td>
                        <td class="px-4 py-3">
                          <UBadge :color="assignmentStatusColor(item.status)" variant="subtle">
                            {{ assignmentStatusLabel(item.status) }}
                          </UBadge>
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
                  <p><span class="font-medium text-highlighted">Horas aprovadas:</span> {{ formatMinutes(approvedMinutes) }}</p>
                  <p><span class="font-medium text-highlighted">Horas obrigatórias:</span> {{ requiredMinutes ? formatMinutes(requiredMinutes) : '—' }}</p>
                  <p><span class="font-medium text-highlighted">Horas em falta:</span> {{ remainingMinutes ? formatMinutes(remainingMinutes) : '—' }}</p>
                  <p><span class="font-medium text-highlighted">Execução:</span> {{ executionPercentage }}</p>
                  <p><span class="font-medium text-highlighted">Estado:</span> {{ assignmentStatusLabel(activeAssignment.status) }}</p>
                </div>
                <div v-else class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">Sem estágio ativo para apresentar execução.</div>
              </template>
            </UPageCard>
            <UPageCard title="Atalhos operacionais" icon="i-lucide-arrow-up-right" variant="subtle">
              <template #body>
                <div class="space-y-3">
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
          <table class="w-full min-w-[600px] divide-y divide-default">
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
    v-model:open="enrollmentOpen"
    :title="enrollmentMode === 'create' ? 'Adicionar matrícula' : 'Editar matrícula'"
    :description="enrollmentMode === 'create' ? 'Crie a matrícula anual e, se aplicável, registe a decisão de continuidade do estágio.' : 'Atualize o contexto letivo do estudante.'"
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="enrollmentError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="enrollmentError"
        />

        <UFormField v-if="enrollmentMode === 'create' && previousEnrollmentOptions.length" label="Matrícula anterior">
          <USelect
            v-model="enrollmentForm.previous_enrollment_id"
            :items="[{ label: 'Criar sem ligação a matrícula anterior', value: 0 }, ...previousEnrollmentOptions]"
          />
        </UFormField>

        <UFormField label="Ano letivo">
          <USelect v-model="enrollmentForm.school_year_id" :items="schoolYearOptions" />
        </UFormField>

        <UFormField label="Curso">
          <USelect v-model="enrollmentForm.course" :items="courseOptions" />
        </UFormField>

        <UFormField label="Turma">
          <USelect
            v-model="enrollmentForm.class_group_ref_id"
            :items="classGroupOptions"
            :loading="classGroupsLoading"
            placeholder="Selecionar turma existente"
            :disabled="!enrollmentForm.school_year_id || !enrollmentForm.course || !enrollmentForm.curricular_year"
          />
          <p
            v-if="enrollmentForm.school_year_id && enrollmentForm.course && enrollmentForm.curricular_year && !classGroupsLoading && !classGroupOptions.length"
            class="mt-1 text-xs text-warning"
          >
            Não existem turmas criadas para este curso, ano letivo e ano de escolaridade.
          </p>
        </UFormField>

        <UFormField label="Ano de escolaridade">
          <USelect
            v-if="curricularYearOptions.length"
            v-model="enrollmentForm.curricular_year"
            :items="curricularYearOptions"
            placeholder="Selecionar ano de escolaridade"
          />
          <UInput v-else v-model="enrollmentForm.curricular_year" type="number" min="1" placeholder="Ano de escolaridade" />
        </UFormField>

        <UFormField label="Estado">
          <USelect v-model="enrollmentForm.status" :items="statusOptions" />
        </UFormField>

        <div v-if="isRenewalCreate" class="space-y-4 rounded-lg border border-default p-4">
          <div>
            <p class="text-sm font-medium text-highlighted">Continuidade do estágio</p>
            <p class="text-xs text-toned">
              Use esta decisão quando a matrícula nova dá seguimento a uma fase de estágio de um ano letivo anterior.
            </p>
          </div>

          <UFormField label="Decisão">
            <USelect v-model="enrollmentForm.continuation_status" :items="continuationStatusOptions" />
          </UFormField>

          <UFormField
            v-if="enrollmentForm.continuation_status !== 'none'"
            label="Atribuição anterior"
            help="Opcional, mas recomendado quando a continuidade vem de um estágio concreto."
          >
            <USelect
              v-model="enrollmentForm.continuation_assignment_id"
              :items="[{ label: 'Sem estágio associada', value: 'none' }, ...previousAssignmentOptions]"
              placeholder="Selecionar estágio anterior"
            />
          </UFormField>

          <UFormField v-if="enrollmentForm.continuation_status !== 'none'" label="Nota da decisão">
            <UTextarea
              v-model="enrollmentForm.continuation_note"
              placeholder="Ex.: Aluno transitou para a segunda fase do estágio."
              :rows="3"
            />
          </UFormField>
        </div>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="closeEnrollmentModal" />
          <UButton :label="enrollmentMode === 'create' ? 'Criar' : 'Guardar'" :loading="saving" @click="saveEnrollment" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="studentEditOpen"
    title="Editar dados do estudante"
    description="Atualize apenas dados administrativos do aluno."
  >
    <template #body>
      <div class="space-y-4">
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
