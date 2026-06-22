<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import CompanyLocationForm, { type CompanyLocationFormState } from '../../components/company/CompanyLocationForm.vue'
import { useLoading } from '../../composables/useLoading'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { HttpError } from '../../lib/http'
import { useAuthStore } from '../../stores/auth'
import { parseApiFormErrors } from '../../utils/apiForm'
import { offerAvailableSlots } from '../../utils/proposalOffers'
import {
  computePlanningDailyMinutes,
  computePlanningFinalEndDate,
  computePlanningRequiredWorkdays
} from '../../utils/planningCalc'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
  assignmentOperationalStateColor,
  assignmentOperationalStateLabel,
  companyProposalStatusLabel,
  tutorInviteStatusLabel,
  type CompanyProposal,
  type SchoolManagedAssignmentPayload
} from '../../utils/companyArea'
import {
  activateSuperDirectorCompanyOperationalLocation,
  activateSuperDirectorCompanyOperationalTutor,
  activateSuperDirectorCompanyForActiveYear,
  assignSuperDirectorAssignmentTutor,
  assignSuperDirectorSchoolInternshipStudent,
  assignmentStatusLabel,
  companyAccessStatusLabel,
  companyParticipationLabel,
  companyStatusLabel,
  createSuperDirectorCompanyOperationalLocation,
  createSuperDirectorCompanyOperationalTutor,
  createSuperDirectorSchoolManagedAssignment,
  deactivateSuperDirectorCompanyOperationalLocation,
  deactivateSuperDirectorCompanyOperationalTutor,
  deactivateSuperDirectorCompanyForActiveYear,
  fetchAvailableSchoolYears,
  fetchSuperDirectorCompanyCourses,
  fetchSuperDirectorCompanyDetail,
  fetchSuperDirectorCompanyOperationalLocations,
  fetchSuperDirectorCompanyProposals,
  fetchSuperDirectorCompanyOperationalTutors,
  fetchSuperDirectorAssignments,
  fetchSuperDirectorCourses,
  fetchSuperDirectorStudents,
  formatSuperDirectorDateTime,
  reviewSuperDirectorCompanyAccount,
  saveSuperDirectorCompanyCourses,
  summarizeSuperDirectorError,
  updateSuperDirectorCompanyOperationalLocation,
  updateSuperDirectorSchoolInternshipOpportunity,
  type SuperDirectorCompanyDetail,
  type SuperDirectorAssignment,
  type SuperDirectorCompanyLocation,
  type SuperDirectorCompanyTutor,
  type SuperDirectorStudent
} from '../../utils/superDirector'
import {
  createDirectorCompanyTutorInvite,
  fetchDirectorCompanyTutorInvites,
  resendDirectorCompanyTutorInvite,
  revokeDirectorCompanyTutorInvite,
  type DirectorCompanyTutorInvite
} from '../../utils/director'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { withLoading } = useLoading()
const { confirmAction } = useSystemDialog()

const loading = ref(false)
const schoolYearsLoading = ref(false)
const coursesLoading = ref(false)
const courseOptionsLoading = ref(false)
const savingCourses = ref(false)
const activating = ref(false)
const reviewing = ref(false)
const error = ref('')
const success = ref('')
const coursesError = ref('')
const activationError = ref('')
const approvalError = ref('')
const rejectModalOpen = ref(false)
const rejectModalError = ref('')
const rejectModalSuccess = ref('')
const rejectionReason = ref('')
const detailTab = ref('overview')
const proposalTab = ref('school')
const proposalSearch = ref('')
const proposalCourseFilter = ref('all')
const proposalStatusFilter = ref('all')
const proposalPage = ref(1)
const proposalPageSize = ref(10)
const operationalTab = ref('tutors')
const operationalLoading = ref(false)
const operationalError = ref('')
const operationalSuccess = ref('')
const tutors = ref<SuperDirectorCompanyTutor[]>([])
const tutorInvites = ref<DirectorCompanyTutorInvite[]>([])
const locations = ref<SuperDirectorCompanyLocation[]>([])
const companyAssignments = ref<SuperDirectorAssignment[]>([])
const companyProposals = ref<CompanyProposal[]>([])
const assignmentsLoading = ref(false)
const assignmentsError = ref('')
const proposalsLoading = ref(false)
const proposalsError = ref('')
const proposalCreateOpen = ref(false)
const proposalSaving = ref(false)
const proposalMode = ref<'create' | 'edit'>('create')
const editingSchoolInternship = ref<CompanyProposal | null>(null)
const placementStudentsLoading = ref(false)
const placementStudents = ref<SuperDirectorStudent[]>([])
const assignStudentOpen = ref(false)
const assignStudentSaving = ref(false)
const assignStudentError = ref('')
const selectedSchoolInternship = ref<CompanyProposal | null>(null)
const assignStudentForm = reactive({
  student_id: undefined as number | undefined,
  company_location: null as number | null,
  note: ''
})
const tutorAssignmentsOpen = ref(false)
const tutorAssignOpen = ref(false)
const selectedTutor = ref<SuperDirectorCompanyTutor | null>(null)
const selectedTutorOpportunityId = ref<string | undefined>(undefined)
const selectedTutorStudentId = ref<number | undefined>(undefined)
const assignmentActionLoading = ref(false)
const tutorCreateOpen = ref(false)
const inviteCreateOpen = ref(false)
const locationCreateOpen = ref(false)
const locationMode = ref<'create' | 'edit'>('create')
const selectedLocation = ref<SuperDirectorCompanyLocation | null>(null)
const coursesModalOpen = ref(false)
const companyInfoOpen = ref(false)
const contactInfoOpen = ref(false)
const operationalInfoOpen = ref(false)
const locationInfoOpen = ref(false)
const savingTutor = ref(false)
const savingLocation = ref(false)
const selectedHistoryAction = ref<CompanyHistoryAction | null>(null)
const historyDetailOpen = ref(false)
const historySearch = ref('')
const historyTypeFilter = ref('all')
const historyPage = ref(1)
const historyPageSize = ref(10)

const company = ref<SuperDirectorCompanyDetail | null>(null)
const schoolYears = ref<Array<{ id: number, code: string }>>([])
const courseOptions = ref<Array<{ id: number, name: string, code?: string }>>([])
const selectedCourseIds = ref<number[]>([])
const draftCourseIds = ref<number[]>([])
const selectedSchoolYearCode = ref('')
const activeSchoolYearCode = ref('')
const fullWidthCardUi = {
  wrapper: 'w-full',
  body: 'w-full'
}
const detailTabsUi = {
  trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}

type DetailRow = {
  label: string
  value: string
}

type CompanyHistoryAction = {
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
const tutorForm = reactive({
  first_name: '',
  last_name: '',
  email: '',
  phone: '',
  position: '',
  default_location: undefined as number | undefined,
  temporary_password: ''
})
const inviteForm = reactive({
  first_name: '',
  last_name: '',
  email: '',
  phone: '',
  position: '',
  default_location: undefined as number | undefined
})
const locationForm = reactive({
  name: '',
  address_line: '',
  postal_code: '',
  city: '',
  phone: '',
  email: '',
  notes: ''
})
const locationFieldErrors = ref<Partial<Record<keyof CompanyLocationFormState, string>>>({})
const locationFormError = ref('')
const proposalForm = reactive({
  course: undefined as number | undefined,
  assign_student_now: false,
  student_id: undefined as number | undefined,
  title: '',
  description: '',
  location: '',
  company_location: null as number | null,
  slots: 1,
  final_start_date: '',
  final_weekdays: ['mon', 'tue', 'wed', 'thu', 'fri'] as string[],
  final_time_start: '09:00',
  final_time_end: '17:00',
  final_break_minutes: 60,
  required_total_hours: 0,
  note: ''
})

const companyId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const schoolYearOptions = computed(() =>
  schoolYears.value.map(item => ({
    label: item.code,
    value: item.code
  }))
)
const isActiveInActiveSchoolYear = computed(() => Boolean(company.value?.active_in_active_school_year))
const annualActivationLabel = computed(() => companyParticipationLabel({
  id: companyId.value,
  active_in_active_school_year: company.value?.active_in_active_school_year
}))
const accountStatusLabel = computed(() => companyStatusLabel(company.value?.status))
const accessStatusLabel = computed(() => companyAccessStatusLabel(company.value?.access_status))
const isAccountApproved = computed(() => String(company.value?.status || '').trim().toLowerCase() === 'approved')
const isAccountRejected = computed(() => String(company.value?.status || '').trim().toLowerCase() === 'rejected')
const canRejectAccount = computed(() => !isAccountApproved.value)
const canActivateAnnual = computed(() => (
  Boolean(activeSchoolYearCode.value)
  && isAccountApproved.value
  && company.value?.profile_completed === true
  && !isActiveInActiveSchoolYear.value
))
const canDeactivateAnnual = computed(() => (
  Boolean(activeSchoolYearCode.value)
  && isActiveInActiveSchoolYear.value
  && !hasActiveAssignments.value
))
const activeAssignmentCount = computed(() => Number(company.value?.active_assignment_count_in_active_school_year || 0))
const hasActiveAssignments = computed(() => activeAssignmentCount.value > 0)
const activeCompanyAssignments = computed(() =>
  companyAssignments.value.filter(item => ['accepted', 'interruption_requested'].includes(String(item.status || '').trim().toLowerCase()))
)
const SCHOOL_INTERNSHIP_SOURCES = new Set(['director_created', 'super_director_created'])
const externalCompanyProposals = computed(() =>
  companyProposals.value.filter(item => !SCHOOL_INTERNSHIP_SOURCES.has(String(item.source || '')))
)
const schoolCreatedInternships = computed(() =>
  companyProposals.value.filter(item => SCHOOL_INTERNSHIP_SOURCES.has(String(item.source || '')))
)
// Uma oportunidade está disponível enquanto tiver vagas livres (calculado a
// partir das atribuições que ocupam vaga). Desistências/cancelamentos libertam
// vagas e voltam a tornar a oportunidade atribuível.
function schoolInternshipAvailable(internship: CompanyProposal) {
  return offerAvailableSlots(internship) > 0
}
function schoolInternshipStatusValue(internship: CompanyProposal) {
  return schoolInternshipAvailable(internship) ? 'available' : 'full'
}

function schoolInternshipStatusLabel(internship: CompanyProposal) {
  return schoolInternshipAvailable(internship) ? 'Disponível para estágio' : 'Sem vagas disponíveis'
}

function proposalMatchesSearch(item: CompanyProposal) {
  const query = proposalSearch.value.trim().toLowerCase()
  if (!query) return true
  return [
    item.title,
    item.location,
    item.course_name,
    companyProposalStatusLabel(item.status || 'draft')
  ].some(value => String(value || '').toLowerCase().includes(query))
}

function proposalMatchesCourse(item: CompanyProposal) {
  if (proposalCourseFilter.value === 'all') return true
  return String(item.course_name || '—') === proposalCourseFilter.value
}

const proposalCourseFilterOptions = computed(() => [
  { label: 'Todos os cursos', value: 'all' },
  ...Array.from(new Set(companyProposals.value.map(item => String(item.course_name || '—'))))
    .sort((a, b) => a.localeCompare(b, 'pt'))
    .map(course => ({ label: course, value: course }))
])
const schoolProposalStatusOptions = [
  { label: 'Todos os estados', value: 'all' },
  { label: 'Disponível para estágio', value: 'available' },
  { label: 'Sem vagas disponíveis', value: 'full' }
]
const externalProposalStatusOptions = computed(() => [
  { label: 'Todos os estados', value: 'all' },
  ...Array.from(new Map(externalCompanyProposals.value.map(item => {
    const value = String(item.status || 'draft')
    return [value, { label: companyProposalStatusLabel(value), value }]
  })).values())
])
const proposalStatusFilterOptions = computed(() =>
  proposalTab.value === 'school' ? schoolProposalStatusOptions : externalProposalStatusOptions.value
)
const filteredSchoolCreatedInternships = computed(() =>
  schoolCreatedInternships.value.filter(item =>
    proposalMatchesSearch(item)
    && proposalMatchesCourse(item)
    && (proposalStatusFilter.value === 'all' || schoolInternshipStatusValue(item) === proposalStatusFilter.value)
  )
)
const filteredExternalCompanyProposals = computed(() =>
  externalCompanyProposals.value.filter(item =>
    proposalMatchesSearch(item)
    && proposalMatchesCourse(item)
    && (proposalStatusFilter.value === 'all' || String(item.status || 'draft') === proposalStatusFilter.value)
  )
)
const currentFilteredProposalsCount = computed(() =>
  proposalTab.value === 'school' ? filteredSchoolCreatedInternships.value.length : filteredExternalCompanyProposals.value.length
)
const proposalTotalPages = computed(() => Math.max(1, Math.ceil(currentFilteredProposalsCount.value / proposalPageSize.value)))
const paginatedSchoolCreatedInternships = computed(() => {
  const start = (proposalPage.value - 1) * proposalPageSize.value
  return filteredSchoolCreatedInternships.value.slice(start, start + proposalPageSize.value)
})
const paginatedExternalCompanyProposals = computed(() => {
  const start = (proposalPage.value - 1) * proposalPageSize.value
  return filteredExternalCompanyProposals.value.slice(start, start + proposalPageSize.value)
})
const proposalModalTitle = computed(() => proposalMode.value === 'edit' ? 'Editar oportunidade de estágio' : 'Criar oportunidade de estágio')
const proposalModalDescription = computed(() =>
  proposalMode.value === 'edit'
    ? 'Atualize os dados da oportunidade antes de atribuir um aluno.'
    : 'A oportunidade fica imediatamente disponível para gestão da escola. O aluno é opcional nesta fase — o tutor é tratado depois no fluxo próprio.'
)
const proposalSubmitLabel = computed(() => {
  if (proposalMode.value === 'edit') return 'Guardar alterações'
  return proposalForm.assign_student_now ? 'Criar e atribuir aluno' : 'Criar oportunidade'
})
const proposalDailyMinutes = computed(() => computePlanningDailyMinutes({
  time_start: proposalForm.final_time_start,
  time_end: proposalForm.final_time_end,
  break_minutes: proposalForm.final_break_minutes
}))
const proposalDailyHours = computed(() => Number((proposalDailyMinutes.value / 60).toFixed(2)))
const proposalRequiredTotalMinutes = computed(
  () => Math.ceil(Number(proposalForm.required_total_hours || 0) * 60)
)
const proposalRequiredWorkdays = computed(() => computePlanningRequiredWorkdays({
  daily_minutes: proposalDailyMinutes.value,
  required_total_minutes: proposalRequiredTotalMinutes.value
}))
const proposalComputedFinalEndDate = computed(() => computePlanningFinalEndDate({
  start_date: proposalForm.final_start_date,
  weekdays: proposalForm.final_weekdays,
  workdays_needed: proposalRequiredWorkdays.value
}))
const assignmentsNeedingTutor = computed(() =>
  activeCompanyAssignments.value.filter(item => {
    const state = String(item.assignment_operational_state || '').trim().toLowerCase()
    return state === 'needs_reassignment' || (company.value?.uses_tutors === true && !item.company_tutor_id && state === 'institutional_company')
  })
)
const availableSchoolInternshipOptions = computed(() =>
  schoolCreatedInternships.value
    .filter(item => schoolInternshipAvailable(item))
    .map(item => ({
      label: `${item.title || 'Oportunidade'} · ${item.course_name || '—'}`,
      value: String(item.id)
    }))
)
const selectedTutorOpportunity = computed(() =>
  schoolCreatedInternships.value.find(item => String(item.id) === String(selectedTutorOpportunityId.value || '')) || null
)
const orphanedAssignments = computed(() =>
  activeCompanyAssignments.value.filter(item => String(item.assignment_operational_state || '').trim().toLowerCase() === 'orphaned')
)
const attentionAssignments = computed(() => [...assignmentsNeedingTutor.value, ...orphanedAssignments.value])
const requestedCourseIds = computed(() => (company.value?.requested_courses || []).map(course => Number(course.id)).filter(Number.isFinite))
const companyDisplayName = computed(() => company.value?.trade_name || company.value?.legal_name || 'Empresa')
const parentCompanyReceiverLabel = computed(() => `${companyDisplayName.value} (empresa mãe)`)
const activeLocationOptions = computed(() => locations.value.filter(item => item.is_active !== false).map(item => ({ label: item.name, value: item.id })))
function activeTutorForLocation(locationId?: number | string | null) {
  if (!locationId) return null
  const matchingTutors = tutors.value.filter(item =>
    item.is_active !== false && Number(item.default_location) === Number(locationId)
  )
  return matchingTutors.length === 1 ? matchingTutors[0] : null
}

function receiverEntityLabel(location: SuperDirectorCompanyLocation) {
  const tutor = activeTutorForLocation(location.id)
  const base = `${companyDisplayName.value} - ${location.name}`
  return tutor?.name ? `${base} (Tutor: ${tutor.name})` : base
}

const receiverEntityOptions = computed(() => [
  { label: parentCompanyReceiverLabel.value, value: null as number | null },
  ...locations.value
    .filter(item => item.is_active !== false)
    .map(item => ({ label: receiverEntityLabel(item), value: item.id as number | null }))
])
const selectedTutorLocationLabel = computed(() => {
  if (!selectedTutor.value?.default_location) return ''
  const location = locations.value.find(item => Number(item.id) === Number(selectedTutor.value?.default_location))
  const locationName = location?.name || selectedTutor.value.default_location_name || 'Unidade'
  return `${companyDisplayName.value} - ${locationName} (Tutor: ${selectedTutor.value.name || '—'})`
})
const activeTutorsCount = computed(() => tutors.value.filter(item => item.is_active).length)
const activeLocationsCount = computed(() => locations.value.filter(item => item.is_active !== false).length)
const locationModalTitle = computed(() => locationMode.value === 'edit' ? 'Editar unidade' : 'Criar unidade')
const locationModalDescription = computed(() =>
  locationMode.value === 'edit'
    ? 'Atualize os dados de contacto e localização desta unidade.'
    : 'Defina o nome e os dados de contacto da unidade da empresa.'
)
const locationSubmitLabel = computed(() => locationMode.value === 'edit' ? 'Guardar alterações' : 'Criar')
const locationDependencyWarning = computed(() => {
  if (locationMode.value !== 'edit' || !selectedLocation.value) return ''
  if ((selectedLocation.value.assignments_count || 0) > 0) {
    return 'Esta unidade tem estágios ativos associados. As alterações serão aplicadas aos dados da unidade sem alterar os estágios já existentes.'
  }
  if ((selectedLocation.value.tutors_count || 0) > 0) {
    return 'Esta unidade tem tutores associados. Confirme os dados antes de guardar as alterações.'
  }
  return ''
})
const courseSelectItems = computed(() =>
  courseOptions.value.map(course => ({
    id: course.id,
    label: course.name,
    code: course.code || '',
    search: course.code ? `${course.name} ${course.code}` : course.name
  }))
)
const proposalCourseOptions = computed(() =>
  courseOptions.value
    .filter(course => selectedCourseIds.value.includes(Number(course.id)))
    .map(course => ({
      label: course.code ? `${course.name} (${course.code})` : course.name,
      value: course.id
    }))
)
const placementStudentOptions = computed(() =>
  placementStudents.value.map(item => ({
    label: `${item.display_name || item.student_display_name || item.student_name || item.student_email || item.student_id}${item.class_group ? ` · ${item.class_group}` : ''}`,
    value: item.student_id
  }))
)
const weekdayOptions = [
  { label: 'Seg', value: 'mon' },
  { label: 'Ter', value: 'tue' },
  { label: 'Qua', value: 'wed' },
  { label: 'Qui', value: 'thu' },
  { label: 'Sex', value: 'fri' },
  { label: 'Sáb', value: 'sat' },
  { label: 'Dom', value: 'sun' }
]
const operationalTabs = [
  { label: 'Tutores', value: 'tutors', icon: 'i-lucide-users' },
  { label: 'Convites', value: 'invites', icon: 'i-lucide-mail-plus' },
  { label: 'Unidades', value: 'locations', icon: 'i-lucide-building-2' }
]
const detailTabs = [
  { label: 'Visão geral', value: 'overview', icon: 'i-lucide-layout-dashboard' },
  { label: 'Propostas', value: 'proposals', icon: 'i-lucide-briefcase-business' },
  { label: 'Tutoria', value: 'tutoring', icon: 'i-lucide-users' },
  { label: 'Histórico', value: 'history', icon: 'i-lucide-history' }
]
const proposalTabs = computed(() => [
  { label: `Propostas criadas pela escola (${schoolCreatedInternships.value.length})`, value: 'school', icon: 'i-lucide-school' },
  { label: `Propostas enviadas pela empresa (${externalCompanyProposals.value.length})`, value: 'company', icon: 'i-lucide-building-2' }
])
const proposalPageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]
const historyPageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]
const operationalTabsUi = {
  trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}
const showingRequestedCourseSuggestion = computed(() => (
  selectedCourseIds.value.length > 0
  && requestedCourseIds.value.length > 0
  && selectedCourseIds.value.every(id => requestedCourseIds.value.includes(id))
))
const selectedCourseBadges = computed(() =>
  selectedCourseIds.value
    .map(courseId => courseSelectItems.value.find(course => course.id === courseId))
    .filter((course): course is NonNullable<typeof course> => Boolean(course))
)
const draftCourseBadges = computed(() =>
  draftCourseIds.value
    .map(courseId => courseSelectItems.value.find(course => course.id === courseId))
    .filter((course): course is NonNullable<typeof course> => Boolean(course))
)
const selectedCoursesSummary = computed(() => {
  if (courseOptionsLoading.value || coursesLoading.value) return 'A carregar cursos...'
  if (!selectedCourseIds.value.length) return 'Sem cursos autorizados'
  if (selectedCourseIds.value.length === 1) {
    const item = selectedCourseBadges.value[0]
    if (!item) return '1 curso autorizado'
    return item.code ? `${item.label} (${item.code})` : item.label
  }
  return `${selectedCourseIds.value.length} cursos autorizados`
})
const draftCoursesSummary = computed(() => {
  if (!draftCourseIds.value.length) return 'Selecionar um ou mais cursos'
  if (draftCourseIds.value.length === 1) {
    const item = draftCourseBadges.value[0]
    if (!item) return '1 curso selecionado'
    return item.code ? `${item.label} (${item.code})` : item.label
  }
  return `${draftCourseIds.value.length} cursos selecionados`
})

const companyHistoryActions = computed<CompanyHistoryAction[]>(() => {
  const actions: CompanyHistoryAction[] = []

  if (company.value) {
    const record = toRecord(company.value)
    const occurredAt = firstString(record.updated_at, record.created_at, record.access_activated_at)
    actions.push(makeHistoryAction({
      id: `company-${companyId.value}`,
      occurredAt,
      type: 'Empresa',
      title: companyDisplayName.value,
      status: accountStatusLabel.value,
      actor: actorLabel(record, 'managed_by_name'),
      details: [
        { label: 'Nome legal', value: company.value.legal_name || '—' },
        { label: 'Acesso', value: accessStatusLabel.value },
        { label: 'Participação anual', value: annualActivationLabel.value },
        { label: 'Ano letivo ativo', value: company.value.active_school_year_code || activeSchoolYearCode.value || '—' }
      ]
    }))
  }

  for (const item of companyProposals.value) {
    const record = toRecord(item)
    const occurredAt = firstString(record.created_at, record.updated_at, item.final_start_date, item.suggested_start_date)
    actions.push(makeHistoryAction({
      id: `proposal-${String(item.id)}`,
      occurredAt,
      type: SCHOOL_INTERNSHIP_SOURCES.has(String(item.source || '')) ? 'Oportunidade' : 'Proposta',
      title: item.title || 'Proposta sem título',
      status: companyProposalStatusLabel(item.status || 'draft'),
      actor: actorLabel(record, 'created_by_name'),
      details: [
        { label: 'Curso', value: item.course_name || '—' },
        { label: 'Local', value: item.location || '—' },
        { label: 'Ano letivo', value: item.school_year_code || selectedSchoolYearCode.value || '—' },
        { label: 'Origem', value: SCHOOL_INTERNSHIP_SOURCES.has(String(item.source || '')) ? 'Escola' : 'Empresa' }
      ]
    }))
  }

  for (const item of companyAssignments.value) {
    const record = toRecord(item)
    const occurredAt = firstString(record.responded_at, record.proposed_at, record.created_at)
    actions.push(makeHistoryAction({
      id: `assignment-${String(item.id)}`,
      occurredAt,
      type: 'Estágio',
      title: item.internship?.title || 'Estágio',
      status: assignmentStatusLabel(item.status),
      actor: actorLabel(record, 'proposed_by_name'),
      details: [
        { label: 'Aluno', value: assignmentStudentLabel(item) },
        { label: 'Curso', value: assignmentCourseLabel(item) },
        { label: 'Tutor', value: item.company_tutor_name || '—' },
        { label: 'Unidade', value: item.company_location_name || '—' }
      ]
    }))
  }

  for (const item of tutors.value) {
    const record = toRecord(item)
    actions.push(makeHistoryAction({
      id: `tutor-${String(item.id)}`,
      occurredAt: firstString(record.created_at, record.updated_at),
      type: 'Tutor',
      title: item.name || item.email || 'Tutor',
      status: item.is_active === false ? 'Inativo' : 'Ativo',
      actor: actorLabel(record, 'invited_by_name'),
      details: [
        { label: 'Email', value: item.email || '—' },
        { label: 'Cargo/Função', value: item.position || '—' },
        { label: 'Unidade', value: item.default_location_name || '—' },
        { label: 'Estágios ativos', value: String(item.active_assignments_count ?? 0) }
      ]
    }))
  }

  for (const item of tutorInvites.value) {
    const record = toRecord(item)
    const occurredAt = firstString(item.accepted_at, item.sent_at, item.created_at)
    actions.push(makeHistoryAction({
      id: `invite-${String(item.id)}`,
      occurredAt,
      type: 'Convite',
      title: [item.first_name, item.last_name].filter(Boolean).join(' ') || item.email,
      status: tutorInviteStatusLabel(item.status),
      actor: actorLabel(record, 'invited_by_name'),
      details: [
        { label: 'Email', value: item.email || '—' },
        { label: 'Cargo/Função', value: item.position || '—' },
        { label: 'Unidade', value: item.default_location_name || '—' },
        { label: 'Reenvios', value: String(item.resend_count ?? 0) }
      ]
    }))
  }

  for (const item of locations.value) {
    const record = toRecord(item)
    actions.push(makeHistoryAction({
      id: `location-${String(item.id)}`,
      occurredAt: firstString(record.created_at, record.updated_at),
      type: 'Unidade',
      title: item.name || 'Unidade',
      status: item.is_active === false ? 'Inativa' : 'Ativa',
      actor: actorLabel(record),
      details: [
        { label: 'Cidade', value: item.city || '—' },
        { label: 'Contacto', value: item.email || item.phone || '—' },
        { label: 'Tutores', value: String(item.tutors_count ?? 0) },
        { label: 'Estágios ativos', value: String(item.assignments_count ?? 0) }
      ]
    }))
  }

  return actions.sort((left, right) => comparableDate(right.occurredAt) - comparableDate(left.occurredAt))
})

const historyTypeOptions = computed(() => [
  { label: 'Todos os tipos', value: 'all' },
  ...Array.from(new Set(companyHistoryActions.value.map(item => item.type)))
    .sort((left, right) => left.localeCompare(right, 'pt'))
    .map(type => ({ label: type, value: type }))
])

const filteredHistoryActions = computed(() => {
  const query = historySearch.value.trim().toLowerCase()
  return companyHistoryActions.value.filter((item) => {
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
    'invited_by_name',
    'managed_by_name',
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

function makeHistoryAction(input: Omit<CompanyHistoryAction, 'dateLabel' | 'timeLabel'>): CompanyHistoryAction {
  const { date, time } = splitDateTime(input.occurredAt)
  return {
    ...input,
    dateLabel: date,
    timeLabel: time
  }
}

function openHistoryDetail(action: CompanyHistoryAction) {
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
  link.href = url
  link.download = `historico_empresa_${companyId.value || 'empresa'}.csv`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

async function loadCourseOptions() {
  if (!auth.state.accessToken) return

  courseOptionsLoading.value = true

  try {
    const response = await fetchSuperDirectorCourses(auth.state.accessToken, { page_size: 200 })
    courseOptions.value = response.items
  } catch {
    courseOptions.value = []
  } finally {
    courseOptionsLoading.value = false
  }
}

async function loadCompany() {
  if (!auth.state.accessToken || !companyId.value) return

  loading.value = true
  error.value = ''

  try {
    company.value = await fetchSuperDirectorCompanyDetail(
      auth.state.accessToken,
      companyId.value,
      selectedSchoolYearCode.value || undefined
    )
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a empresa.')
  } finally {
    loading.value = false
  }
}

async function loadCompanyCourses() {
  if (!auth.state.accessToken || !companyId.value || !selectedSchoolYearCode.value) {
    selectedCourseIds.value = []
    return
  }

  coursesLoading.value = true
  coursesError.value = ''

  try {
    const items = await fetchSuperDirectorCompanyCourses(auth.state.accessToken, companyId.value, selectedSchoolYearCode.value)
    const activeIds = items.filter(item => item.is_active).map(item => item.id)
    if (activeIds.length > 0) {
      selectedCourseIds.value = activeIds
    } else {
      const availableIds = new Set(courseOptions.value.map(item => item.id))
      selectedCourseIds.value = requestedCourseIds.value.filter(id => availableIds.has(id))
    }
  } catch (caught) {
    selectedCourseIds.value = []
    coursesError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os cursos associados.')
  } finally {
    coursesLoading.value = false
  }
}

async function loadOperational() {
  if (!auth.state.accessToken || !companyId.value) return
  operationalLoading.value = true
  operationalError.value = ''
  try {
    const [tutorRows, locationRows, inviteRows] = await Promise.all([
      fetchSuperDirectorCompanyOperationalTutors(auth.state.accessToken, companyId.value),
      fetchSuperDirectorCompanyOperationalLocations(auth.state.accessToken, companyId.value),
      company.value?.numeric_id
        ? fetchDirectorCompanyTutorInvites(auth.state.accessToken, { company_id: company.value.numeric_id })
        : Promise.resolve({ items: [] as DirectorCompanyTutorInvite[], count: 0 })
    ])
    tutors.value = tutorRows
    locations.value = locationRows
    tutorInvites.value = inviteRows.items
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a tutoria.')
  } finally {
    operationalLoading.value = false
  }
}

async function loadCompanyAssignments() {
  if (!auth.state.accessToken || !companyId.value) return
  assignmentsLoading.value = true
  assignmentsError.value = ''
  try {
    const response = await fetchSuperDirectorAssignments(auth.state.accessToken, {
      company: companyId.value,
      school_year: selectedSchoolYearCode.value || undefined,
      page_size: 100
    })
    companyAssignments.value = response.items
  } catch (caught) {
    companyAssignments.value = []
    assignmentsError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os estágios da empresa.')
  } finally {
    assignmentsLoading.value = false
  }
}

async function loadCompanyProposals() {
  if (!auth.state.accessToken || !companyId.value) return
  proposalsLoading.value = true
  proposalsError.value = ''
  try {
    const response = await fetchSuperDirectorCompanyProposals(auth.state.accessToken, companyId.value, {
      school_year: selectedSchoolYearCode.value || undefined,
      page_size: 100
    })
    companyProposals.value = response.items
  } catch (caught) {
    companyProposals.value = []
    proposalsError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as propostas da empresa.')
  } finally {
    proposalsLoading.value = false
  }
}

function openAssignment(id?: string | number) {
  if (!id) return
  void router.push(`/super-director/assignments/${id}`)
}

function viewProposalDetails(proposal: CompanyProposal) {
  void router.push({
    path: `/super-director/proposals/${proposal.id}`,
    query: {
      company: companyId.value,
      school_year: proposal.school_year_code || selectedSchoolYearCode.value || undefined
    }
  })
}

function assignmentStudentLabel(assignment: SuperDirectorAssignment) {
  return assignment.student_full_name || assignment.student_label || assignment.student_email || 'Aluno'
}

function assignmentCourseLabel(assignment: SuperDirectorAssignment) {
  return assignment.internship?.course_name || assignment.internship?.course?.name || '—'
}

function assignmentStatusColor(status?: string | null) {
  const normalized = String(status || '').trim().toLowerCase()
  if (normalized === 'accepted') return 'success'
  if (normalized === 'interruption_requested') return 'warning'
  return 'neutral'
}

function activeAssignmentsForTutor(tutor: SuperDirectorCompanyTutor | null) {
  if (!tutor?.user_id) return []
  return activeCompanyAssignments.value.filter(item => Number(item.company_tutor_id) === Number(tutor.user_id))
}

function openTutorAssignments(tutor: SuperDirectorCompanyTutor) {
  selectedTutor.value = tutor
  tutorAssignmentsOpen.value = true
}

function openAssignAssignment(tutor: SuperDirectorCompanyTutor) {
  selectedTutor.value = tutor
  selectedTutorOpportunityId.value = availableSchoolInternshipOptions.value[0]?.value
  selectedTutorStudentId.value = undefined
  if (selectedTutorOpportunity.value) {
    void loadAssignStudentCandidates(selectedTutorOpportunity.value)
  } else {
    placementStudents.value = []
  }
  operationalError.value = ''
  operationalSuccess.value = ''
  tutorAssignOpen.value = true
}

function resetTutorForm() {
  tutorForm.first_name = ''
  tutorForm.last_name = ''
  tutorForm.email = ''
  tutorForm.phone = ''
  tutorForm.position = ''
  tutorForm.default_location = undefined
  tutorForm.temporary_password = ''
}

function resetInviteForm() {
  inviteForm.first_name = ''
  inviteForm.last_name = ''
  inviteForm.email = ''
  inviteForm.phone = ''
  inviteForm.position = ''
  inviteForm.default_location = undefined
}

function resetLocationForm() {
  locationForm.name = ''
  locationForm.address_line = ''
  locationForm.postal_code = ''
  locationForm.city = ''
  locationForm.phone = ''
  locationForm.email = ''
  locationForm.notes = ''
  locationFieldErrors.value = {}
  locationFormError.value = ''
}

function resetProposalForm() {
  proposalForm.course = proposalCourseOptions.value[0]?.value
  proposalForm.assign_student_now = false
  proposalForm.student_id = undefined
  proposalForm.title = ''
  proposalForm.description = ''
  proposalForm.location = ''
  proposalForm.company_location = null
  proposalForm.slots = 1
  proposalForm.final_start_date = ''
  proposalForm.final_weekdays = ['mon', 'tue', 'wed', 'thu', 'fri']
  proposalForm.final_time_start = '09:00'
  proposalForm.final_time_end = '17:00'
  proposalForm.final_break_minutes = 60
  proposalForm.required_total_hours = 0
  proposalForm.note = ''
}

async function loadPlacementStudents() {
  if (!auth.state.accessToken || !proposalForm.course) {
    placementStudents.value = []
    return
  }
  placementStudentsLoading.value = true
  try {
    const response = await fetchSuperDirectorStudents(auth.state.accessToken, {
      page: 1,
      page_size: 100,
      has_assignment: 'false',
      school_year: selectedSchoolYearCode.value || undefined,
      course: proposalForm.course
    })
    placementStudents.value = response.items
  } catch {
    placementStudents.value = []
  } finally {
    placementStudentsLoading.value = false
  }
}

function openProposalModal() {
  resetProposalForm()
  proposalMode.value = 'create'
  editingSchoolInternship.value = null
  proposalsError.value = ''
  placementStudents.value = []
  proposalCreateOpen.value = true
}

function openEditSchoolInternshipModal(internship: CompanyProposal) {
  proposalMode.value = 'edit'
  editingSchoolInternship.value = internship
  proposalsError.value = ''
  placementStudents.value = []
  proposalForm.course = Number(internship.course) || proposalCourseOptions.value[0]?.value
  proposalForm.assign_student_now = false
  proposalForm.student_id = undefined
  proposalForm.title = internship.title || ''
  proposalForm.description = internship.description || ''
  proposalForm.location = internship.location || ''
  proposalForm.company_location = null
  proposalForm.slots = Number(internship.slots) || 1
  proposalForm.final_start_date = internship.final_start_date || internship.suggested_start_date || ''
  proposalForm.final_weekdays = [...(internship.final_weekdays?.length ? internship.final_weekdays : internship.suggested_weekdays?.length ? internship.suggested_weekdays : ['mon', 'tue', 'wed', 'thu', 'fri'])]
  proposalForm.final_time_start = (internship.final_time_start || internship.suggested_time_start || '09:00').slice(0, 5)
  proposalForm.final_time_end = (internship.final_time_end || internship.suggested_time_end || '17:00').slice(0, 5)
  proposalForm.final_break_minutes = Number(internship.final_break_minutes ?? internship.suggested_break_minutes ?? 60)
  proposalForm.required_total_hours = Number(internship.required_total_minutes || 0) / 60
  proposalForm.note = ''
  proposalCreateOpen.value = true
}

function selectedPlacementLocationLabel() {
  const selected = locations.value.find(item => item.id === proposalForm.company_location)
  return selected?.name || proposalForm.location || companyDisplayName.value
}

function buildProposalPayload(): SchoolManagedAssignmentPayload {
  const dailyHours = proposalDailyHours.value
  const payload: SchoolManagedAssignmentPayload = {
    course: proposalForm.course || '',
    title: proposalForm.title.trim(),
    description: proposalForm.description.trim(),
    location: selectedPlacementLocationLabel(),
    company_location: proposalForm.company_location || null,
    slots: Number(proposalForm.slots) || 1,
    final_start_date: proposalForm.final_start_date,
    final_end_date: proposalComputedFinalEndDate.value,
    final_weekdays: proposalForm.final_weekdays,
    final_time_start: proposalForm.final_time_start,
    final_time_end: proposalForm.final_time_end,
    final_break_minutes: Number(proposalForm.final_break_minutes) || 0,
    required_total_minutes: proposalRequiredTotalMinutes.value || null,
    note: proposalForm.note.trim(),
    final_days: proposalForm.final_weekdays.map(weekday => ({
      weekday,
      expected_hours: dailyHours,
      is_active: true
    }))
  }
  if (proposalForm.assign_student_now && proposalForm.student_id) {
    payload.student_id = proposalForm.student_id
  }
  return payload
}

async function createProposal() {
  if (!auth.state.accessToken || !companyId.value || proposalSaving.value) return
  if (!proposalComputedFinalEndDate.value) {
    proposalsError.value = 'Defina o início, a carga horária e os dias para o sistema calcular a data de fim prevista.'
    return
  }
  proposalSaving.value = true
  proposalsError.value = ''
    success.value = ''
  try {
    if (proposalMode.value === 'edit' && editingSchoolInternship.value) {
      await updateSuperDirectorSchoolInternshipOpportunity(
        auth.state.accessToken,
        companyId.value,
        String(editingSchoolInternship.value.id),
        buildProposalPayload()
      )
      success.value = 'Oportunidade atualizada.'
    } else {
      const response = await createSuperDirectorSchoolManagedAssignment(auth.state.accessToken, companyId.value, buildProposalPayload())
      if (response.assignment) {
        companyAssignments.value = [response.assignment, ...companyAssignments.value]
        success.value = 'Oportunidade criada e aluno atribuído.'
      } else {
        success.value = 'Oportunidade criada. Pode atribuir um aluno mais tarde.'
      }
    }
    proposalCreateOpen.value = false
    await loadCompanyProposals()
  } catch (caught) {
    proposalsError.value = summarizeSuperDirectorError(caught, 'Não foi possível criar a oportunidade.')
  } finally {
    proposalSaving.value = false
  }
}

async function openAssignStudentModal(internship: CompanyProposal) {
  selectedSchoolInternship.value = internship
  assignStudentError.value = ''
  assignStudentForm.student_id = undefined
  assignStudentForm.company_location = null
  assignStudentForm.note = ''
  assignStudentOpen.value = true
  await loadAssignStudentCandidates(internship)
}

function closeAssignStudentModal() {
  assignStudentOpen.value = false
  selectedSchoolInternship.value = null
}

async function loadAssignStudentCandidates(internship: CompanyProposal) {
  if (!auth.state.accessToken) {
    placementStudents.value = []
    return
  }
  placementStudentsLoading.value = true
  try {
    const response = await fetchSuperDirectorStudents(auth.state.accessToken, {
      page: 1,
      page_size: 100,
      has_assignment: 'false',
      school_year: internship.school_year_code || selectedSchoolYearCode.value || undefined,
      course: internship.course
    })
    placementStudents.value = response.items
  } catch {
    placementStudents.value = []
  } finally {
    placementStudentsLoading.value = false
  }
}

async function submitAssignStudent() {
  if (!auth.state.accessToken || !selectedSchoolInternship.value || assignStudentSaving.value) return
  if (!assignStudentForm.student_id) {
    assignStudentError.value = 'Selecione um aluno.'
    return
  }
  assignStudentSaving.value = true
  assignStudentError.value = ''
  try {
    let assignment = await assignSuperDirectorSchoolInternshipStudent(
      auth.state.accessToken,
      companyId.value,
      String(selectedSchoolInternship.value.id),
      {
        student_id: assignStudentForm.student_id,
        company_location: assignStudentForm.company_location || null,
        note: assignStudentForm.note.trim()
      }
    )
    const tutor = activeTutorForLocation(assignStudentForm.company_location)
    if (tutor) {
      assignment = await assignSuperDirectorAssignmentTutor(auth.state.accessToken, assignment.id, tutor.id, {
        reason: 'Atribuição automática pela unidade recetora'
      })
    }
    companyAssignments.value = [assignment, ...companyAssignments.value]
    success.value = 'Aluno atribuído à oportunidade.'
    closeAssignStudentModal()
    await loadCompanyProposals()
  } catch (caught) {
    assignStudentError.value = summarizeSuperDirectorError(caught, 'Não foi possível atribuir o aluno.')
  } finally {
    assignStudentSaving.value = false
  }
}

function openTutorModal() {
  resetTutorForm()
  tutorCreateOpen.value = true
}

function openInviteModal() {
  resetInviteForm()
  inviteCreateOpen.value = true
}

function openLocationModal() {
  locationMode.value = 'create'
  selectedLocation.value = null
  resetLocationForm()
  locationCreateOpen.value = true
}

function openLocationEditModal(location: SuperDirectorCompanyLocation) {
  locationMode.value = 'edit'
  selectedLocation.value = location
  locationForm.name = location.name || ''
  locationForm.address_line = location.address_line || ''
  locationForm.postal_code = location.postal_code || ''
  locationForm.city = location.city || ''
  locationForm.phone = location.phone || ''
  locationForm.email = location.email || ''
  locationForm.notes = location.notes || ''
  locationFieldErrors.value = {}
  locationFormError.value = ''
  locationCreateOpen.value = true
}

function closeLocationModal() {
  locationCreateOpen.value = false
  selectedLocation.value = null
  locationMode.value = 'create'
  resetLocationForm()
}

function locationPayload() {
  return {
    name: locationForm.name.trim(),
    address_line: locationForm.address_line.trim(),
    postal_code: locationForm.postal_code.trim(),
    city: locationForm.city.trim(),
    phone: locationForm.phone.trim(),
    email: locationForm.email.trim(),
    notes: locationForm.notes.trim()
  }
}

function applyLocationFormError(caught: unknown, fallback: string) {
  if (caught instanceof HttpError) {
    const parsed = parseApiFormErrors(caught.data, fallback)
    locationFormError.value = parsed.formError
    locationFieldErrors.value = parsed.fieldErrors
    operationalError.value = parsed.formError
    return
  }
  locationFormError.value = fallback
  locationFieldErrors.value = {}
  operationalError.value = summarizeSuperDirectorError(caught, fallback)
}

async function createTutor() {
  if (!auth.state.accessToken || savingTutor.value) return
  savingTutor.value = true
  operationalError.value = ''
  operationalSuccess.value = ''
  try {
    await createSuperDirectorCompanyOperationalTutor(auth.state.accessToken, companyId.value, {
      first_name: tutorForm.first_name.trim(),
      last_name: tutorForm.last_name.trim(),
      email: tutorForm.email.trim(),
      phone: tutorForm.phone.trim(),
      position: tutorForm.position.trim(),
      default_location: tutorForm.default_location,
      temporary_password: tutorForm.temporary_password.trim()
    })
    tutorCreateOpen.value = false
    resetTutorForm()
    operationalSuccess.value = 'Tutor criado.'
    await Promise.all([loadCompany(), loadOperational()])
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível criar o tutor.')
  } finally {
    savingTutor.value = false
  }
}

async function createInvite() {
  if (!auth.state.accessToken || !company.value?.numeric_id || savingTutor.value) return
  const companyNumericId = company.value.numeric_id
  savingTutor.value = true
  operationalError.value = ''
  operationalSuccess.value = ''
  try {
    await withLoading('A enviar convite de tutor...', async () => {
    const invite = await createDirectorCompanyTutorInvite(auth.state.accessToken as string, {
      company_id: companyNumericId,
      first_name: inviteForm.first_name.trim(),
      last_name: inviteForm.last_name.trim(),
      email: inviteForm.email.trim(),
      phone: inviteForm.phone.trim(),
      position: inviteForm.position.trim(),
      default_location: inviteForm.default_location,
      confirm_enable_tutors: true
    })
    tutorInvites.value = [invite, ...tutorInvites.value]
    inviteCreateOpen.value = false
    resetInviteForm()
    operationalSuccess.value = 'Convite enviado.'
    await loadCompany()
    })
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível enviar o convite.')
  } finally {
    savingTutor.value = false
  }
}

async function toggleTutor(tutor: SuperDirectorCompanyTutor) {
  if (!auth.state.accessToken) return
  const message = tutor.is_active
    ? 'Desativar este tutor? Estágios ativos serão devolvidos temporariamente à empresa e marcados para reestágio.'
    : 'Ativar este tutor?'
  const confirmed = await confirmAction({
    title: message,
    description: tutor.is_active
      ? 'Confirme apenas se pretende retirar este tutor das atribuições ativas.'
      : 'O tutor volta a ficar disponível para novas atribuições.',
    confirmLabel: tutor.is_active ? 'Desativar tutor' : 'Ativar tutor',
    color: tutor.is_active ? 'warning' : 'success'
  })
  if (!confirmed) return
  try {
    const updated = tutor.is_active
      ? await deactivateSuperDirectorCompanyOperationalTutor(auth.state.accessToken, companyId.value, tutor.id)
      : await activateSuperDirectorCompanyOperationalTutor(auth.state.accessToken, companyId.value, tutor.id)
    tutors.value = tutors.value.map(item => item.id === updated.id ? updated : item)
    operationalSuccess.value = tutor.is_active ? 'Tutor desativado.' : 'Tutor ativado.'
    await Promise.all([loadCompany(), loadOperational(), loadCompanyAssignments()])
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível alterar o estado do tutor.')
  }
}

async function assignSelectedAssignmentToTutor() {
  if (!auth.state.accessToken || !selectedTutor.value || assignmentActionLoading.value) return
  if (!selectedTutorOpportunity.value || !selectedTutorStudentId.value) {
    operationalError.value = 'Selecione uma oportunidade e um aluno.'
    return
  }
  if (!selectedTutor.value.default_location) {
    operationalError.value = 'Este tutor não tem unidade associada.'
    return
  }
  assignmentActionLoading.value = true
  operationalError.value = ''
  operationalSuccess.value = ''
  try {
    const assignment = await assignSuperDirectorSchoolInternshipStudent(
      auth.state.accessToken,
      companyId.value,
      String(selectedTutorOpportunity.value.id),
      {
        student_id: selectedTutorStudentId.value,
        company_location: selectedTutor.value.default_location,
        note: `Atribuído diretamente ao tutor ${selectedTutor.value.name || ''}`.trim()
      }
    )
    await assignSuperDirectorAssignmentTutor(auth.state.accessToken, assignment.id, selectedTutor.value.id, {
      reason: 'Atribuição pela Supervisão Transversal'
    })
    tutorAssignOpen.value = false
    operationalSuccess.value = 'Estágio atribuído ao tutor.'
    await Promise.all([loadCompany(), loadOperational(), loadCompanyAssignments()])
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível atribuir o estágio ao tutor.')
  } finally {
    assignmentActionLoading.value = false
  }
}

async function resendInvite(invite: DirectorCompanyTutorInvite) {
  if (!auth.state.accessToken) return
  try {
    await withLoading('A reenviar convite de tutor...', async () => {
    const updated = await resendDirectorCompanyTutorInvite(auth.state.accessToken as string, invite.id)
    tutorInvites.value = tutorInvites.value.map(item => item.id === updated.id ? updated : item)
    operationalSuccess.value = 'Convite reenviado.'
    })
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível reenviar o convite.')
  }
}

async function revokeInvite(invite: DirectorCompanyTutorInvite) {
  if (!auth.state.accessToken) return
  const confirmed = await confirmAction({
    title: 'Revogar este convite?',
    description: 'A ligação enviada por correio eletrónico deixa de funcionar.',
    confirmLabel: 'Revogar convite',
    color: 'warning'
  })
  if (!confirmed) return
  try {
    const updated = await revokeDirectorCompanyTutorInvite(auth.state.accessToken, invite.id)
    tutorInvites.value = tutorInvites.value.map(item => item.id === updated.id ? updated : item)
    operationalSuccess.value = 'Convite revogado.'
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível revogar o convite.')
  }
}

async function createLocation() {
  if (!auth.state.accessToken || savingLocation.value) return
  savingLocation.value = true
  operationalError.value = ''
  operationalSuccess.value = ''
  locationFormError.value = ''
  locationFieldErrors.value = {}
  try {
    const created = await createSuperDirectorCompanyOperationalLocation(auth.state.accessToken, companyId.value, locationPayload())
    locations.value = [created, ...locations.value]
    closeLocationModal()
    operationalSuccess.value = 'Unidade criada.'
  } catch (caught) {
    applyLocationFormError(caught, 'Não foi possível criar a unidade.')
  } finally {
    savingLocation.value = false
  }
}

async function updateLocation() {
  if (!auth.state.accessToken || savingLocation.value || !selectedLocation.value) return
  savingLocation.value = true
  operationalError.value = ''
  operationalSuccess.value = ''
  locationFormError.value = ''
  locationFieldErrors.value = {}
  try {
    const updated = await updateSuperDirectorCompanyOperationalLocation(
      auth.state.accessToken,
      companyId.value,
      selectedLocation.value.id,
      locationPayload()
    )
    locations.value = locations.value.map(item => item.id === updated.id ? updated : item)
    closeLocationModal()
    operationalSuccess.value = 'Unidade atualizada.'
  } catch (caught) {
    applyLocationFormError(caught, 'Não foi possível atualizar a unidade.')
  } finally {
    savingLocation.value = false
  }
}

function submitLocationForm() {
  if (locationMode.value === 'edit') {
    void updateLocation()
    return
  }
  void createLocation()
}

async function toggleLocation(location: SuperDirectorCompanyLocation) {
  if (!auth.state.accessToken) return
  if (location.is_active && ((location.tutors_count || 0) > 0 || (location.assignments_count || 0) > 0)) {
    operationalError.value = 'Não é possível desativar uma unidade com tutores ou estágios ativos.'
    return
  }
  try {
    const updated = location.is_active
      ? await deactivateSuperDirectorCompanyOperationalLocation(auth.state.accessToken, companyId.value, location.id)
      : await activateSuperDirectorCompanyOperationalLocation(auth.state.accessToken, companyId.value, location.id)
    locations.value = locations.value.map(item => item.id === updated.id ? updated : item)
    operationalSuccess.value = location.is_active ? 'Unidade desativada.' : 'Unidade ativada.'
  } catch (caught) {
    operationalError.value = summarizeSuperDirectorError(caught, 'Não foi possível alterar o estado da unidade.')
  }
}

async function loadSupportData() {
  if (!auth.state.accessToken) return

  schoolYearsLoading.value = true

  try {
    const [context, years] = await Promise.all([
      fetchPlatformContext(auth.state.accessToken),
      fetchAvailableSchoolYears(auth.state.accessToken)
    ])

    activeSchoolYearCode.value = context.active_school_year?.code || ''
    schoolYears.value = years
    selectedSchoolYearCode.value = selectedSchoolYearCode.value || activeSchoolYearCode.value || years[0]?.code || ''
  } finally {
    schoolYearsLoading.value = false
  }
}

async function saveCourses() {
  if (!auth.state.accessToken || !companyId.value || !selectedSchoolYearCode.value || savingCourses.value) return false

  savingCourses.value = true
  coursesError.value = ''
  success.value = ''
  approvalError.value = ''

  try {
    await saveSuperDirectorCompanyCourses(auth.state.accessToken, companyId.value, {
      school_year: selectedSchoolYearCode.value,
      courses: selectedCourseIds.value.map(id => ({
        course_id: id,
        is_active: true
      }))
    })

    success.value = 'Cursos associados atualizados com sucesso.'
    await Promise.all([loadCompany(), loadCompanyCourses()])
    return true
  } catch (caught) {
    coursesError.value = summarizeSuperDirectorError(caught, 'Não foi possível guardar os cursos associados.')
    return false
  } finally {
    savingCourses.value = false
  }
}

function openCoursesModal() {
  draftCourseIds.value = [...selectedCourseIds.value]
  coursesError.value = ''
  coursesModalOpen.value = true
}

function closeCoursesModal() {
  coursesModalOpen.value = false
  draftCourseIds.value = []
}

function removeDraftCourse(courseId: number) {
  draftCourseIds.value = draftCourseIds.value.filter(id => id !== courseId)
}

async function saveCoursesFromModal() {
  selectedCourseIds.value = [...draftCourseIds.value]
  const saved = await saveCourses()
  if (saved) {
    closeCoursesModal()
  }
}

async function activateForActiveYear() {
  if (!auth.state.accessToken || !companyId.value || activating.value) return
  if (!activeSchoolYearCode.value) {
    activationError.value = 'Não existe um ano letivo ativo.'
    return
  }
  const confirmed = await confirmAction({
    title: `Ativar esta empresa para ${activeSchoolYearCode.value}?`,
    description: 'A empresa ficará disponível para participar no ano letivo ativo.',
    confirmLabel: 'Ativar empresa',
    color: 'success'
  })
  if (!confirmed) return

  activating.value = true
  activationError.value = ''
  success.value = ''
  approvalError.value = ''

  try {
    await activateSuperDirectorCompanyForActiveYear(auth.state.accessToken, companyId.value)
    success.value = 'Empresa ativada no ano letivo ativo.'
    await loadCompany()
  } catch (caught) {
    activationError.value = summarizeSuperDirectorError(caught, 'Não foi possível ativar a empresa no ano letivo ativo.')
  } finally {
    activating.value = false
  }
}

async function deactivateForActiveYear() {
  if (!auth.state.accessToken || !companyId.value || activating.value) return
  if (!activeSchoolYearCode.value) {
    activationError.value = 'Não existe um ano letivo ativo.'
    return
  }

  const confirmed = await confirmAction({
    title: `Desativar esta empresa para ${activeSchoolYearCode.value}?`,
    description: hasActiveAssignments.value
      ? `Existem ${activeAssignmentCount.value} estágios ainda em curso ou com pedido de interrupção pendente neste ano letivo. Resolva essas situações antes de desativar a empresa.`
      : 'A empresa deixa de ficar disponível para novas operações no ano letivo ativo.',
    confirmLabel: 'Desativar empresa',
    color: 'warning'
  })
  if (!confirmed) return

  activating.value = true
  activationError.value = ''
  success.value = ''
  approvalError.value = ''

  try {
    await deactivateSuperDirectorCompanyForActiveYear(auth.state.accessToken, companyId.value)
    success.value = 'Empresa desativada no ano letivo ativo.'
    await loadCompany()
  } catch (caught) {
    activationError.value = summarizeSuperDirectorError(caught, 'Não foi possível desativar a empresa no ano letivo ativo.')
  } finally {
    activating.value = false
  }
}

function openRejectModal() {
  if (!canRejectAccount.value) return
  rejectionReason.value = company.value?.rejection_reason || ''
  rejectModalError.value = ''
  rejectModalSuccess.value = ''
  rejectModalOpen.value = true
}

function closeRejectModal() {
  rejectModalOpen.value = false
  rejectModalError.value = ''
  rejectModalSuccess.value = ''
}

async function approveAccount() {
  if (!auth.state.accessToken || !companyId.value || reviewing.value) return

  reviewing.value = true
  approvalError.value = ''
  activationError.value = ''
  success.value = ''

  try {
    await reviewSuperDirectorCompanyAccount(auth.state.accessToken, companyId.value, {
      status: 'approved',
      rejection_reason: ''
    })
    success.value = 'Conta aprovada com sucesso.'
    await loadCompany()
  } catch (caught) {
    approvalError.value = summarizeSuperDirectorError(caught, 'Não foi possível aprovar a conta.')
  } finally {
    reviewing.value = false
  }
}

async function submitRejection() {
  if (!auth.state.accessToken || !companyId.value || reviewing.value) return

  reviewing.value = true
  rejectModalError.value = ''
  rejectModalSuccess.value = ''
  activationError.value = ''
  success.value = ''

  try {
    await reviewSuperDirectorCompanyAccount(auth.state.accessToken, companyId.value, {
      status: 'rejected',
      rejection_reason: rejectionReason.value.trim()
    })
    rejectModalSuccess.value = 'Rejeição registado com sucesso.'
    await loadCompany()
  } catch (caught) {
    rejectModalError.value = summarizeSuperDirectorError(caught, 'Não foi possível rejeitar a conta.')
  } finally {
    reviewing.value = false
  }
}

onMounted(async () => {
  if (route.query.tab === 'proposals') detailTab.value = 'proposals'
  if (typeof route.query.school_year === 'string') {
    selectedSchoolYearCode.value = route.query.school_year
  }
  await loadSupportData()
  await Promise.all([loadCourseOptions(), loadCompany()])
  await Promise.all([loadCompanyCourses(), loadOperational(), loadCompanyAssignments(), loadCompanyProposals()])
})

watch(
  () => selectedSchoolYearCode.value,
  async (value, previousValue) => {
    if (!value || value === previousValue) return
    await Promise.all([loadCourseOptions(), loadCompany()])
    await Promise.all([loadCompanyCourses(), loadOperational(), loadCompanyAssignments(), loadCompanyProposals()])
  }
)

watch(
  () => proposalForm.course,
  () => {
    if (!proposalCreateOpen.value) return
    proposalForm.student_id = undefined
    if (proposalForm.assign_student_now) {
      loadPlacementStudents()
    }
  }
)

watch(
  () => proposalForm.assign_student_now,
  (enabled) => {
    if (!proposalCreateOpen.value) return
    if (enabled) {
      loadPlacementStudents()
    } else {
      proposalForm.student_id = undefined
    }
  }
)

watch(
  () => selectedTutorOpportunity.value,
  (internship) => {
    selectedTutorStudentId.value = undefined
    if (tutorAssignOpen.value && internship) {
      loadAssignStudentCandidates(internship)
    } else if (tutorAssignOpen.value) {
      placementStudents.value = []
    }
  }
)

watch([historySearch, historyTypeFilter, historyPageSize], () => {
  historyPage.value = 1
})

watch(historyTotalPages, (total) => {
  if (historyPage.value > total) historyPage.value = total
})

watch([proposalTab, proposalSearch, proposalCourseFilter, proposalStatusFilter, proposalPageSize], () => {
  proposalPage.value = 1
})

watch(proposalTab, () => {
  proposalStatusFilter.value = 'all'
})

watch(proposalTotalPages, (total) => {
  if (proposalPage.value > total) proposalPage.value = total
})
</script>

<template>
  <UDashboardPanel id="super-director-company-detail">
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
            <h1 class="text-xl font-semibold text-highlighted">
              Detalhe da empresa
            </h1>
            <p class="text-sm text-toned">
              Gestão transversal da empresa, tutoria, área por curso e estado institucional.
            </p>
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

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
          A carregar empresa...
        </div>

        <div v-else-if="error && !company" class="rounded-xl border border-default px-4 py-6">
          <div class="space-y-4">
            <p class="text-sm text-toned">
              Não foi possível abrir este detalhe de empresa.
            </p>

            <div class="flex flex-wrap gap-2">
              <UButton
                label="Tentar novamente"
                color="neutral"
                variant="outline"
                @click="loadCompany"
              />
              <UButton label="Voltar às empresas" color="neutral" @click="router.push('/super-director/companies')" />
            </div>
          </div>
        </div>

        <template v-else-if="company">
          <UPageCard variant="subtle" :ui="fullWidthCardUi">
            <template #body>
              <div class="space-y-4">
                <div class="flex flex-wrap items-start justify-between gap-4">
                  <div class="min-w-0 space-y-2">
                    <div class="flex flex-wrap items-center gap-2">
                      <h2 class="truncate text-2xl font-semibold text-highlighted">
                        {{ companyDisplayName }}
                      </h2>
                      <UBadge :color="isAccountApproved ? 'success' : 'warning'" variant="subtle">
                        {{ accountStatusLabel }}
                      </UBadge>
                      <UBadge :color="isActiveInActiveSchoolYear ? 'success' : 'warning'" variant="subtle">
                        {{ annualActivationLabel }}
                      </UBadge>
                    </div>
                    <p class="text-sm text-toned">
                      Área de gestão transversal: validação global, ativação anual, área por curso, tutoria e dados institucionais.
                    </p>
                  </div>

                  <UButton
                    label="Voltar"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-arrow-left"
                    @click="router.push('/super-director/companies')"
                  />
                </div>

                <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Ano letivo
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ activeSchoolYearCode || '—' }}
                    </p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Cursos autorizados
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ selectedCourseIds.length }}
                    </p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Tutores ativos
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ activeTutorsCount }}
                    </p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Unidades ativas
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ activeLocationsCount }}
                    </p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Perfil
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ company.profile_completed ? 'Completo' : 'Incompleto' }}
                    </p>
                  </div>
                </div>

                <div class="grid gap-3 lg:grid-cols-2">
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <div class="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p class="text-sm font-medium text-highlighted">
                          Conta institucional
                        </p>
                        <p class="mt-1 text-sm text-toned">
                          Validação global da empresa na escola.
                        </p>
                      </div>
                      <div class="flex flex-wrap gap-2">
                        <UButton
                          size="sm"
                          label="Aprovar"
                          color="success"
                          :loading="reviewing"
                          :disabled="reviewing || isAccountApproved"
                          @click="approveAccount"
                        />
                        <UButton
                          v-if="canRejectAccount"
                          size="sm"
                          label="Rejeitar"
                          color="error"
                          variant="outline"
                          :loading="reviewing"
                          :disabled="reviewing"
                          @click="openRejectModal"
                        />
                      </div>
                    </div>
                  </div>

                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <div class="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p class="text-sm font-medium text-highlighted">
                          Participação anual
                        </p>
                        <p class="mt-1 text-sm text-toned">
                          {{ activeAssignmentCount }} estágios/estágios em curso.
                        </p>
                      </div>
                      <div class="flex flex-wrap gap-2">
                        <UButton
                          size="sm"
                          label="Ativar"
                          color="success"
                          :loading="activating"
                          :disabled="!canActivateAnnual"
                          @click="activateForActiveYear"
                        />
                        <UButton
                          size="sm"
                          label="Desativar"
                          color="error"
                          variant="outline"
                          :loading="activating"
                          :disabled="!canDeactivateAnnual"
                          @click="deactivateForActiveYear"
                        />
                      </div>
                    </div>
                  </div>
                </div>

                <div class="grid gap-3 md:grid-cols-2">
                  <UAlert
                    v-if="isAccountRejected"
                    color="warning"
                    variant="soft"
                    icon="i-lucide-triangle-alert"
                    title="Editar o perfil da empresa não volta automaticamente a conta para pendente."
                  />
                  <UAlert
                    v-if="!isAccountApproved"
                    color="warning"
                    variant="soft"
                    icon="i-lucide-triangle-alert"
                    title="A empresa tem de ter a conta aprovada antes da ativação anual."
                  />
                  <UAlert
                    v-else-if="company.profile_completed !== true"
                    color="warning"
                    variant="soft"
                    icon="i-lucide-triangle-alert"
                    title="Complete o perfil da empresa antes da ativação anual."
                  />
                  <UAlert
                    v-if="hasActiveAssignments"
                    color="warning"
                    variant="soft"
                    icon="i-lucide-triangle-alert"
                    :title="`Existem ${activeAssignmentCount} estágios/estágios ainda em curso ou com pedido de interrupção pendente no ano letivo ativo.`"
                    description="A empresa só pode ser desativada depois de essas situações ficarem resolvidas."
                  />
                  <UAlert
                    v-if="approvalError"
                    color="error"
                    variant="soft"
                    icon="i-lucide-circle-alert"
                    :title="approvalError"
                  />
                  <UAlert
                    v-if="activationError"
                    color="error"
                    variant="soft"
                    icon="i-lucide-circle-alert"
                    :title="activationError"
                  />
                  <UAlert
                    v-if="company.rejection_reason"
                    color="error"
                    variant="soft"
                    icon="i-lucide-circle-alert"
                    title="Motivo da rejeição"
                    :description="company.rejection_reason"
                  />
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

          <UPageCard
            v-if="detailTab === 'overview'"
            title="Requer atenção"
            icon="i-lucide-triangle-alert"
            variant="subtle"
            :ui="fullWidthCardUi"
          >
            <template #body>
              <div class="space-y-4">
                <div class="grid gap-3 md:grid-cols-3">
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Ativos sem tutor
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ assignmentsNeedingTutor.length }}
                    </p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Inconsistências
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ orphanedAssignments.length }}
                    </p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-xs font-medium uppercase text-muted">
                      Estágios ativos
                    </p>
                    <p class="mt-1 text-lg font-semibold text-highlighted">
                      {{ activeCompanyAssignments.length }}
                    </p>
                  </div>
                </div>

                <UAlert
                  v-if="assignmentsError"
                  color="error"
                  variant="soft"
                  icon="i-lucide-circle-alert"
                  :title="assignmentsError"
                />

                <div v-if="assignmentsLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
                  A carregar estágios da empresa...
                </div>
                <div v-else-if="!attentionAssignments.length" class="rounded-xl border border-dashed border-default px-4 py-6 text-center text-sm text-toned">
                  Sem estágios ativos a requerer atenção.
                </div>
                <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
                  <table class="w-full min-w-[600px] divide-y divide-default text-sm">
                    <thead class="bg-elevated/50">
                      <tr>
                        <th class="px-4 py-3 text-left font-medium text-toned">
                          Aluno
                        </th>
                        <th class="px-4 py-3 text-left font-medium text-toned">
                          Estágio
                        </th>
                        <th class="px-4 py-3 text-left font-medium text-toned">
                          Estado
                        </th>
                        <th class="px-4 py-3 text-left font-medium text-toned">
                          Tutor atual
                        </th>
                        <th class="px-4 py-3 text-left font-medium text-toned">
                          Ação
                        </th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                      <tr v-for="assignment in attentionAssignments" :key="assignment.id">
                        <td class="px-4 py-3 text-toned">
                          {{ assignment.student_label || assignment.student_email || '—' }}
                        </td>
                        <td class="px-4 py-3 text-toned">
                          {{ assignment.internship?.title || '—' }}
                        </td>
                        <td class="px-4 py-3">
                          <UBadge :color="assignmentOperationalStateColor(assignment.assignment_operational_state)" variant="subtle">
                            {{ assignmentOperationalStateLabel(assignment.assignment_operational_state) }}
                          </UBadge>
                        </td>
                        <td class="px-4 py-3 text-toned">
                          {{ assignment.company_tutor_name || '—' }}
                        </td>
                        <td class="px-4 py-3">
                          <TableActionButton
                            size="xs"
                            color="neutral"
                            variant="outline"
                            label="Abrir"
                            icon="i-lucide-arrow-up-right"
                            @click="openAssignment(assignment.id)"
                          />
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard
            v-if="detailTab === 'proposals'"
            title="Estágios e oportunidades"
            icon="i-lucide-briefcase-business"
            variant="subtle"
            :ui="fullWidthCardUi"
          >
            <template #body>
              <div class="space-y-6">
                <div class="flex flex-wrap items-start justify-between gap-3">
                  <div class="space-y-1">
                    <h2 class="text-base font-semibold text-highlighted">
                      Oportunidades e propostas
                    </h2>
                    <p class="text-sm text-toned">
                      A escola pode criar oportunidades diretas e atribuir alunos depois; as propostas externas mantêm o seu próprio fluxo.
                    </p>
                  </div>
                  <UButton
                    size="sm"
                    icon="i-lucide-plus"
                    label="Criar oportunidade de estágio"
                    :disabled="!proposalCourseOptions.length"
                    @click="openProposalModal"
                  />
                </div>

                <UAlert
                  v-if="proposalsError"
                  color="error"
                  variant="soft"
                  icon="i-lucide-circle-alert"
                  :title="proposalsError"
                />

                <div v-if="proposalsLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
                  A carregar propostas...
                </div>
                <template v-else>
                  <UTabs
                    v-model="proposalTab"
                    :items="proposalTabs"
                    :content="false"
                    :ui="detailTabsUi"
                    class="w-full"
                  />

                  <div class="grid gap-3 lg:grid-cols-[minmax(0,1fr)_220px_220px_160px]">
                    <UFormField label="Pesquisar">
                      <UInput
                        v-model="proposalSearch"
                        icon="i-lucide-search"
                        placeholder="Título, local ou curso"
                      />
                    </UFormField>
                    <UFormField label="Curso">
                      <USelect
                        v-model="proposalCourseFilter"
                        :items="proposalCourseFilterOptions"
                      />
                    </UFormField>
                    <UFormField label="Estado">
                      <USelect
                        v-model="proposalStatusFilter"
                        :items="proposalStatusFilterOptions"
                      />
                    </UFormField>
                    <UFormField label="Linhas por página">
                      <USelect
                        v-model="proposalPageSize"
                        :items="proposalPageSizeOptions"
                      />
                    </UFormField>
                  </div>

                  <section v-if="proposalTab === 'school'" class="space-y-2">
                    <div class="flex items-center gap-2">
                      <UIcon name="i-lucide-school" class="size-4 text-primary" />
                      <h3 class="text-sm font-semibold text-highlighted">
                        Propostas criadas pela escola
                      </h3>
                      <UBadge color="neutral" variant="subtle">
                        {{ filteredSchoolCreatedInternships.length }}
                      </UBadge>
                    </div>
                    <p class="text-xs text-toned">
                      Oportunidades disponíveis para estágio imediato, sem passar por rascunho ou aprovação.
                    </p>
                    <div v-if="!filteredSchoolCreatedInternships.length" class="rounded-xl border border-dashed border-default px-4 py-6 text-center text-sm text-toned">
                      {{ schoolCreatedInternships.length ? 'Não há propostas criadas pela escola com estes filtros.' : 'Ainda não existem oportunidades criadas pela escola para esta empresa.' }}
                    </div>
                    <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
                      <table class="w-full min-w-[600px] divide-y divide-default text-sm">
                        <thead class="bg-elevated/50">
                          <tr>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Oportunidade
                            </th>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Curso
                            </th>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Vagas (disp./total)
                            </th>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Estado
                            </th>
                            <th class="px-4 py-3 text-right font-medium text-toned">
                              Ações
                            </th>
                          </tr>
                        </thead>
                        <tbody class="divide-y divide-default">
                          <tr v-for="internship in paginatedSchoolCreatedInternships" :key="internship.id">
                            <td class="px-4 py-3">
                              <p class="font-medium text-highlighted">
                                {{ internship.title || '—' }}
                              </p>
                              <p class="text-xs text-muted">
                                {{ internship.location || 'Local a confirmar' }}
                              </p>
                            </td>
                            <td class="px-4 py-3 text-toned">
                              {{ internship.course_name || '—' }}
                            </td>
                            <td class="px-4 py-3 text-toned">
                              {{ internship.vagas_disponiveis ?? '—' }} / {{ internship.total_vagas ?? internship.slots ?? '—' }}
                            </td>
                            <td class="px-4 py-3">
                              <UBadge
                                :color="schoolInternshipAvailable(internship) ? 'success' : 'neutral'"
                                variant="subtle"
                              >
                                {{ schoolInternshipStatusLabel(internship) }}
                              </UBadge>
                            </td>
                            <td class="px-4 py-3 text-right">
                              <div class="flex justify-end gap-2">
                                <TableActionButton
                                  size="xs"
                                  color="neutral"
                                  variant="outline"
                                  icon="i-lucide-eye"
                                  label="Ver proposta"
                                  @click="viewProposalDetails(internship)"
                                />
                                <TableActionButton
                                  v-if="schoolInternshipAvailable(internship)"
                                  size="xs"
                                  color="neutral"
                                  variant="outline"
                                  icon="i-lucide-pencil"
                                  label="Editar"
                                  @click="openEditSchoolInternshipModal(internship)"
                                />
                                <TableActionButton
                                  v-if="schoolInternshipAvailable(internship)"
                                  size="xs"
                                  icon="i-lucide-user-plus"
                                  label="Atribuir aluno"
                                  @click="openAssignStudentModal(internship)"
                                />
                              </div>
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                    <div
                      v-if="filteredSchoolCreatedInternships.length"
                      class="flex flex-wrap items-center justify-between gap-3 pt-2 text-sm text-toned"
                    >
                      <span>{{ filteredSchoolCreatedInternships.length }} proposta(s)</span>
                      <UPagination
                        :page="proposalPage"
                        :items-per-page="proposalPageSize"
                        :total="filteredSchoolCreatedInternships.length"
                        :sibling-count="1"
                        show-edges
                        @update:page="proposalPage = Math.min($event, proposalTotalPages)"
                      />
                    </div>
                  </section>

                  <section v-else class="space-y-2">
                    <div class="flex items-center gap-2">
                      <UIcon name="i-lucide-building-2" class="size-4 text-primary" />
                      <h3 class="text-sm font-semibold text-highlighted">
                        Propostas enviadas pela empresa
                      </h3>
                      <UBadge color="neutral" variant="subtle">
                        {{ filteredExternalCompanyProposals.length }}
                      </UBadge>
                    </div>
                    <p class="text-xs text-toned">
                      Propostas submetidas pela empresa (fluxo draft → submetida → aprovada).
                    </p>
                    <div v-if="!filteredExternalCompanyProposals.length" class="rounded-xl border border-dashed border-default px-4 py-6 text-center text-sm text-toned">
                      {{ externalCompanyProposals.length ? 'Não há propostas enviadas pela empresa com estes filtros.' : 'Esta empresa ainda não tem propostas externas registadas.' }}
                    </div>
                    <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
                      <table class="w-full min-w-[600px] divide-y divide-default text-sm">
                        <thead class="bg-elevated/50">
                          <tr>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Proposta
                            </th>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Curso
                            </th>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Vagas (disp./total)
                            </th>
                            <th class="px-4 py-3 text-left font-medium text-toned">
                              Estado
                            </th>
                            <th class="px-4 py-3 text-right font-medium text-toned">
                              Ações
                            </th>
                          </tr>
                        </thead>
                        <tbody class="divide-y divide-default">
                          <tr v-for="proposal in paginatedExternalCompanyProposals" :key="proposal.id">
                            <td class="px-4 py-3">
                              <p class="font-medium text-highlighted">
                                {{ proposal.title || '—' }}
                              </p>
                              <p class="text-xs text-muted">
                                {{ proposal.location || 'Local a confirmar' }}
                              </p>
                            </td>
                            <td class="px-4 py-3 text-toned">
                              {{ proposal.course_name || '—' }}
                            </td>
                            <td class="px-4 py-3 text-toned">
                              {{ proposal.vagas_disponiveis ?? '—' }} / {{ proposal.total_vagas ?? proposal.slots ?? '—' }}
                            </td>
                            <td class="px-4 py-3">
                              <UBadge color="neutral" variant="subtle">
                                {{ companyProposalStatusLabel(proposal.status || 'draft') }}
                              </UBadge>
                            </td>
                            <td class="px-4 py-3 text-right">
                              <TableActionButton
                                size="xs"
                                color="neutral"
                                variant="outline"
                                icon="i-lucide-eye"
                                label="Ver proposta"
                                @click="viewProposalDetails(proposal)"
                              />
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                    <div
                      v-if="filteredExternalCompanyProposals.length"
                      class="flex flex-wrap items-center justify-between gap-3 pt-2 text-sm text-toned"
                    >
                      <span>{{ filteredExternalCompanyProposals.length }} proposta(s)</span>
                      <UPagination
                        :page="proposalPage"
                        :items-per-page="proposalPageSize"
                        :total="filteredExternalCompanyProposals.length"
                        :sibling-count="1"
                        show-edges
                        @update:page="proposalPage = Math.min($event, proposalTotalPages)"
                      />
                    </div>
                  </section>
                </template>
              </div>
            </template>
          </UPageCard>

          <UPageCard
            v-if="detailTab === 'tutoring'"
            title="Tutoria"
            icon="i-lucide-users"
            variant="subtle"
            :ui="fullWidthCardUi"
          >
            <template #body>
              <div class="space-y-4">
                <div class="flex flex-wrap items-center justify-between gap-3">
                  <div class="space-y-1">
                    <div class="flex flex-wrap items-center gap-2">
                      <h2 class="text-base font-semibold text-highlighted">
                        Tutoria
                      </h2>
                      <UBadge :color="company.uses_tutors ? 'success' : 'error'" variant="subtle">
                        {{ company.uses_tutors ? 'Ativa' : 'Inativa' }}
                      </UBadge>
                    </div>
                    <p class="text-sm text-toned">
                      Gerir tutores, convites e unidades sem sair do detalhe da empresa.
                    </p>
                  </div>
                  <UButton
                    size="sm"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-rotate-ccw"
                    :loading="operationalLoading"
                    label="Atualizar"
                    @click="loadOperational"
                  />
                </div>

                <UAlert
                  v-if="operationalError"
                  color="error"
                  variant="soft"
                  icon="i-lucide-circle-alert"
                  :title="operationalError"
                />
                <UAlert
                  v-if="operationalSuccess"
                  color="success"
                  variant="soft"
                  icon="i-lucide-circle-check"
                  :title="operationalSuccess"
                />

                <UTabs
                  v-model="operationalTab"
                  :items="operationalTabs"
                  :content="false"
                  :ui="operationalTabsUi"
                  class="w-full"
                />

                <div v-if="operationalTab === 'tutors'" class="space-y-4">
                  <div class="flex justify-end">
                    <UButton
                      size="sm"
                      icon="i-lucide-user-plus"
                      label="Criar tutor"
                      @click="openTutorModal"
                    />
                  </div>
                  <p v-if="!tutors.length" class="text-sm text-toned">
                    A empresa ainda não tem tutores registados.
                  </p>
                  <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
                    <table class="w-full min-w-[600px] divide-y divide-default text-sm">
                      <thead class="bg-elevated/50">
                        <tr>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Tutor
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Contacto
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Unidade
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Estado
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Estágios ativos
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Ações
                          </th>
                        </tr>
                      </thead>
                      <tbody class="divide-y divide-default">
                        <tr v-for="tutor in tutors" :key="tutor.id">
                          <td class="px-4 py-3">
                            <p class="font-medium text-highlighted">
                              {{ tutor.name || '—' }}
                            </p>
                            <p class="text-xs text-muted">
                              {{ tutor.position || '—' }}
                            </p>
                          </td>
                          <td class="px-4 py-3 text-toned">
                            <p>{{ tutor.email || '—' }}</p>
                            <p class="text-xs text-muted">
                              {{ tutor.phone || '—' }}
                            </p>
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ tutor.default_location_name || '—' }}
                          </td>
                          <td class="px-4 py-3">
                            <UBadge :color="tutor.is_active ? 'success' : 'error'" variant="subtle">
                              {{ tutor.is_active ? 'Ativo' : 'Inativo' }}
                            </UBadge>
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ tutor.active_assignments_count ?? 0 }}
                          </td>
                          <td class="px-4 py-3">
                            <div class="flex flex-wrap gap-1">
                              <TableActionButton
                                size="xs"
                                color="neutral"
                                variant="ghost"
                                icon="i-lucide-list"
                                label="Ver estágios"
                                @click="openTutorAssignments(tutor)"
                              />
                              <TableActionButton
                                size="xs"
                                color="primary"
                                variant="ghost"
                                icon="i-lucide-plus"
                                label="Atribuir estágio"
                                :disabled="tutor.is_active === false || !assignmentsNeedingTutor.length"
                                @click="openAssignAssignment(tutor)"
                              />
                              <TableActionButton
                                size="xs"
                                color="neutral"
                                variant="ghost"
                                :label="tutor.is_active ? 'Desativar' : 'Ativar'"
                                :icon="tutor.is_active ? 'i-lucide-user-x' : 'i-lucide-user-check'"
                                @click="toggleTutor(tutor)"
                              />
                            </div>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <div v-else-if="operationalTab === 'invites'" class="space-y-4">
                  <div class="flex justify-end">
                    <UButton
                      size="sm"
                      icon="i-lucide-mail-plus"
                      label="Convidar tutor"
                      @click="openInviteModal"
                    />
                  </div>
                  <p v-if="!tutorInvites.length" class="text-sm text-toned">
                    Sem convites registados.
                  </p>
                  <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
                    <table class="w-full min-w-[600px] divide-y divide-default text-sm">
                      <thead class="bg-elevated/50">
                        <tr>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Nome
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Correio eletrónico
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Cargo
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Unidade
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Estado
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Data
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Ações
                          </th>
                        </tr>
                      </thead>
                      <tbody class="divide-y divide-default">
                        <tr v-for="invite in tutorInvites" :key="invite.id">
                          <td class="px-4 py-3 text-toned">
                            {{ [invite.first_name, invite.last_name].filter(Boolean).join(' ') || '—' }}
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ invite.email }}
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ invite.position || '—' }}
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ invite.default_location_name || '—' }}
                          </td>
                          <td class="px-4 py-3">
                            <UBadge color="neutral" variant="subtle">
                              {{ tutorInviteStatusLabel(invite.status) }}
                            </UBadge>
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ formatSuperDirectorDateTime(invite.created_at) }}
                          </td>
                          <td class="px-4 py-3">
                            <div class="flex gap-1">
                              <TableActionButton
                                size="xs"
                                color="neutral"
                                variant="ghost"
                                label="Reenviar"
                                icon="i-lucide-refresh-cw"
                                :disabled="invite.status !== 'pending'"
                                @click="resendInvite(invite)"
                              />
                              <TableActionButton
                                size="xs"
                                color="error"
                                variant="ghost"
                                label="Revogar"
                                icon="i-lucide-ban"
                                :disabled="invite.status !== 'pending'"
                                @click="revokeInvite(invite)"
                              />
                            </div>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <div v-else class="space-y-4">
                  <div class="flex justify-end">
                    <UButton
                      size="sm"
                      icon="i-lucide-building-2"
                      label="Criar unidade"
                      @click="openLocationModal"
                    />
                  </div>
                  <p v-if="!locations.length" class="text-sm text-toned">
                    A empresa ainda não tem unidades registadas.
                  </p>
                  <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
                    <table class="w-full min-w-[600px] divide-y divide-default text-sm">
                      <thead class="bg-elevated/50">
                        <tr>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Unidade
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Contacto
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Tutores
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Estágios ativos
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Estado
                          </th>
                          <th class="px-4 py-3 text-left font-medium text-toned">
                            Ações
                          </th>
                        </tr>
                      </thead>
                      <tbody class="divide-y divide-default">
                        <tr v-for="location in locations" :key="location.id">
                          <td class="px-4 py-3">
                            <p class="font-medium text-highlighted">
                              {{ location.name }}
                            </p>
                            <p class="text-xs text-muted">
                              {{ location.city || '—' }}
                            </p>
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ location.email || location.phone || '—' }}
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ location.tutors_count ?? 0 }}
                          </td>
                          <td class="px-4 py-3 text-toned">
                            {{ location.assignments_count ?? 0 }}
                          </td>
                          <td class="px-4 py-3">
                            <UBadge :color="location.is_active ? 'success' : 'error'" variant="subtle">
                              {{ location.is_active ? 'Ativa' : 'Inativa' }}
                            </UBadge>
                          </td>
                          <td class="px-4 py-3">
                            <div class="flex flex-wrap gap-1">
                              <TableActionButton
                                size="xs"
                                color="neutral"
                                variant="ghost"
                                label="Editar"
                                icon="i-lucide-pencil"
                                @click="openLocationEditModal(location)"
                              />
                              <TableActionButton
                                size="xs"
                                color="neutral"
                                variant="ghost"
                                :label="location.is_active ? 'Desativar' : 'Ativar'"
                                :icon="location.is_active ? 'i-lucide-ban' : 'i-lucide-check'"
                                @click="toggleLocation(location)"
                              />
                            </div>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </template>
          </UPageCard>

          <div v-if="detailTab === 'overview'" class="grid gap-4 xl:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
            <UPageCard
              title="Preferências indicadas pela empresa"
              icon="i-lucide-clipboard-check"
              variant="subtle"
              :ui="fullWidthCardUi"
            >
              <template #body>
                <div class="space-y-4">
                  <div class="space-y-1">
                    <h2 class="text-base font-semibold text-highlighted">
                      Preferências indicadas
                    </h2>
                    <p class="text-sm text-toned">
                      Informação declarada pela empresa. Não representa aprovação automática.
                    </p>
                  </div>

                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-sm font-medium text-highlighted">
                      Cursos preferidos
                    </p>
                    <div v-if="company.requested_courses?.length" class="mt-2 flex flex-wrap gap-2">
                      <UBadge
                        v-for="course in company.requested_courses"
                        :key="course.id"
                        color="neutral"
                        variant="soft"
                        :label="course.code ? `${course.name} (${course.code})` : course.name"
                      />
                    </div>
                    <p v-else class="mt-2 text-sm text-toned">
                      Sem cursos preferidos indicados.
                    </p>
                  </div>

                  <div class="rounded-lg border border-default bg-default/40 p-3">
                    <p class="text-sm font-medium text-highlighted">
                      Áreas pretendidas
                    </p>
                    <p class="mt-2 text-sm text-toned whitespace-pre-line">
                      {{ company.requested_areas || 'Sem áreas pretendidas indicadas.' }}
                    </p>
                  </div>
                </div>
              </template>
            </UPageCard>

            <UPageCard
              title="Cursos autorizados neste ano letivo"
              icon="i-lucide-book-open-text"
              variant="subtle"
              :ui="fullWidthCardUi"
            >
              <template #body>
                <div class="space-y-4">
                  <div class="flex flex-wrap items-start justify-between gap-3">
                    <div class="space-y-3">
                      <UFormField label="Ano letivo" class="w-full sm:w-40">
                        <USelect v-model="selectedSchoolYearCode" :items="schoolYearOptions" :loading="schoolYearsLoading" />
                      </UFormField>
                      <p class="max-w-xl text-sm text-toned">
                        Defina os cursos em que a empresa pode operar neste ano letivo. A seleção completa abre num modal para evitar uma grelha extensa nesta vista.
                      </p>
                    </div>

                    <UButton
                      label="Gerir cursos"
                      icon="i-lucide-book-open-text"
                      :disabled="!selectedSchoolYearCode || courseOptionsLoading || coursesLoading"
                      @click="openCoursesModal"
                    />
                  </div>

                  <UAlert
                    v-if="showingRequestedCourseSuggestion"
                    color="info"
                    variant="soft"
                    icon="i-lucide-info"
                    title="Ainda não existe uma decisão anual guardada para este ano letivo. Os cursos preferidos da empresa aparecem pré-selecionados como sugestão inicial."
                  />

                  <div class="rounded-xl border border-default bg-default/40 p-4">
                    <div class="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p class="text-sm font-medium text-highlighted">
                          Cursos autorizados
                        </p>
                        <p class="mt-1 text-sm text-toned">
                          {{ selectedCoursesSummary }}
                        </p>
                      </div>
                      <UBadge color="neutral" variant="soft" :label="`${selectedCourseIds.length} selecionado${selectedCourseIds.length === 1 ? '' : 's'}`" />
                    </div>

                    <div v-if="selectedCourseBadges.length" class="mt-3 flex flex-wrap gap-2">
                      <UBadge
                        v-for="course in selectedCourseBadges"
                        :key="course.id"
                        color="info"
                        variant="soft"
                        :label="course.code ? `${course.label} (${course.code})` : course.label"
                      />
                    </div>
                    <p v-else class="mt-3 text-sm text-toned">
                      Ainda não há cursos autorizados neste ano letivo.
                    </p>
                  </div>

                  <UAlert
                    v-if="coursesError"
                    color="error"
                    variant="soft"
                    icon="i-lucide-circle-alert"
                    :title="coursesError"
                  />
                </div>
              </template>
            </UPageCard>
          </div>

          <UPageCard v-if="detailTab === 'overview'" variant="subtle" :ui="fullWidthCardUi">
            <template #body>
              <div class="space-y-4">
                <div class="space-y-1">
                  <h2 class="text-base font-semibold text-highlighted">
                    Informação institucional
                  </h2>
                  <p class="text-sm text-toned">
                    Dados de consulta menos frequente, agrupados para reduzir ruído na operação diária.
                  </p>
                </div>

                <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                  <button
                    type="button"
                    class="rounded-lg border border-default bg-default/40 p-4 text-left transition hover:border-primary hover:bg-primary/5"
                    @click="companyInfoOpen = true"
                  >
                    <div class="flex items-start justify-between gap-3">
                      <div class="min-w-0">
                        <p class="font-medium text-highlighted">
                          Dados da empresa
                        </p>
                        <p class="mt-1 truncate text-sm text-toned">
                          {{ company.legal_name || companyDisplayName }}
                        </p>
                      </div>
                      <UIcon name="i-lucide-building-2" class="size-5 shrink-0 text-primary" />
                    </div>
                  </button>

                  <button
                    type="button"
                    class="rounded-lg border border-default bg-default/40 p-4 text-left transition hover:border-primary hover:bg-primary/5"
                    @click="contactInfoOpen = true"
                  >
                    <div class="flex items-start justify-between gap-3">
                      <div class="min-w-0">
                        <p class="font-medium text-highlighted">
                          Contacto
                        </p>
                        <p class="mt-1 truncate text-sm text-toned">
                          {{ company.contact_name || company.contact_email || 'Sem contacto principal' }}
                        </p>
                      </div>
                      <UIcon name="i-lucide-phone" class="size-5 shrink-0 text-primary" />
                    </div>
                  </button>

                  <button
                    type="button"
                    class="rounded-lg border border-default bg-default/40 p-4 text-left transition hover:border-primary hover:bg-primary/5"
                    @click="operationalInfoOpen = true"
                  >
                    <div class="flex items-start justify-between gap-3">
                      <div class="min-w-0">
                        <p class="font-medium text-highlighted">
                          Estado
                        </p>
                        <p class="mt-1 truncate text-sm text-toned">
                          {{ accountStatusLabel }} · {{ annualActivationLabel }}
                        </p>
                      </div>
                      <UIcon name="i-lucide-shield-check" class="size-5 shrink-0 text-primary" />
                    </div>
                  </button>

                  <button
                    type="button"
                    class="rounded-lg border border-default bg-default/40 p-4 text-left transition hover:border-primary hover:bg-primary/5"
                    @click="locationInfoOpen = true"
                  >
                    <div class="flex items-start justify-between gap-3">
                      <div class="min-w-0">
                        <p class="font-medium text-highlighted">
                          Localização
                        </p>
                        <p class="mt-1 truncate text-sm text-toned">
                          {{ company.city || company.address_line || 'Sem localização' }}
                        </p>
                      </div>
                      <UIcon name="i-lucide-map-pinned" class="size-5 shrink-0 text-primary" />
                    </div>
                  </button>
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard
            v-if="detailTab === 'overview' && company.missing_fields?.length"
            title="Campos em falta"
            icon="i-lucide-triangle-alert"
            variant="subtle"
            :ui="fullWidthCardUi"
          >
            <template #body>
              <ul class="list-disc pl-5 text-sm text-toned">
                <li v-for="field in company.missing_fields" :key="field">
                  {{ field }}
                </li>
              </ul>
            </template>
          </UPageCard>

          <UPageCard
            v-if="detailTab === 'history'"
            title="Histórico da empresa"
            icon="i-lucide-history"
            variant="subtle"
            :ui="fullWidthCardUi"
          >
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
                      <td colspan="7" class="px-4 py-6 text-center text-toned">
                        Não existem ações para os filtros selecionados.
                      </td>
                    </tr>
                    <tr v-for="item in paginatedHistoryActions" :key="item.id">
                      <td class="px-4 py-3 text-toned">{{ item.dateLabel }}</td>
                      <td class="px-4 py-3 text-toned">{{ item.timeLabel }}</td>
                      <td class="px-4 py-3 text-toned">{{ item.type }}</td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.title" />
                      </td>
                      <td class="px-4 py-3 text-toned">{{ item.status }}</td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.actor" />
                      </td>
                      <td class="px-4 py-3">
                        <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openHistoryDetail(item)" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">
                  {{ filteredHistoryActions.length }} ação(ões) encontrada(s).
                </p>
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
        </template>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="historyDetailOpen"
    :title="selectedHistoryAction?.title || 'Detalhe do histórico'"
    :description="selectedHistoryAction ? `${selectedHistoryAction.type} · ${selectedHistoryAction.status}` : ''"
  >
    <template #body>
      <div v-if="selectedHistoryAction" class="space-y-4">
        <div class="grid gap-3 text-sm sm:grid-cols-2">
          <p><span class="font-medium text-highlighted">Data:</span> {{ selectedHistoryAction.dateLabel }}</p>
          <p><span class="font-medium text-highlighted">Hora:</span> {{ selectedHistoryAction.timeLabel }}</p>
          <p><span class="font-medium text-highlighted">Tipo:</span> {{ selectedHistoryAction.type }}</p>
          <p><span class="font-medium text-highlighted">Estado:</span> {{ selectedHistoryAction.status }}</p>
          <p class="sm:col-span-2">
            <span class="font-medium text-highlighted">Responsável:</span> {{ selectedHistoryAction.actor }}
          </p>
        </div>

        <div class="rounded-xl border border-default">
          <div
            v-for="row in selectedHistoryAction.details"
            :key="row.label"
            class="flex flex-wrap justify-between gap-3 border-b border-default px-4 py-3 text-sm last:border-b-0"
          >
            <span class="font-medium text-highlighted">{{ row.label }}</span>
            <span class="text-toned">{{ row.value || '—' }}</span>
          </div>
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="proposalCreateOpen"
    :title="proposalModalTitle"
    :description="proposalModalDescription"
    :ui="{ content: 'sm:max-w-4xl' }"
  >
    <template #body>
      <div class="-mx-6 -mb-6">
        <div class="max-h-[70vh] space-y-5 overflow-y-auto px-6 pb-5">
          <UAlert
            v-if="proposalsError"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="proposalsError"
          />

          <section v-if="proposalMode === 'create'" class="rounded-lg border border-default bg-default/30 p-4">
            <div class="mb-4 flex items-center gap-2">
              <UIcon name="i-lucide-briefcase-business" class="size-4 text-primary" />
              <h3 class="text-sm font-semibold text-highlighted">
                Dados da oportunidade
              </h3>
            </div>

            <div class="grid gap-4 md:grid-cols-4">
              <UFormField label="Curso" required class="md:col-span-2">
                <USelect
                  v-model="proposalForm.course"
                  :items="proposalCourseOptions"
                  placeholder="Selecionar curso"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Vagas" required class="md:col-span-2">
                <UInput
                  v-model.number="proposalForm.slots"
                  type="number"
                  min="1"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Título" required class="md:col-span-4">
                <UInput
                  v-model="proposalForm.title"
                  placeholder="Função ou área de estágio"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField
                label="Entidade recetora"
                help="A empresa mãe pode gerir o estágio diretamente, sem unidade específica."
                class="md:col-span-4"
              >
                <USelect
                  v-model="proposalForm.company_location"
                  :items="receiverEntityOptions"
                  placeholder="Selecionar entidade recetora"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Descrição" required class="md:col-span-4">
                <UTextarea
                  v-model="proposalForm.description"
                  :rows="3"
                  placeholder="Descrição da colocação"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
            </div>
          </section>

          <section class="rounded-lg border border-default bg-default/30 p-4">
            <div class="mb-4 flex items-center gap-2">
              <UIcon name="i-lucide-calendar-clock" class="size-4 text-primary" />
              <h3 class="text-sm font-semibold text-highlighted">
                Planeamento previsto
              </h3>
            </div>

            <div class="grid gap-4 md:grid-cols-2">
              <UFormField label="Início planeado" required>
                <UInput
                  v-model="proposalForm.final_start_date"
                  type="date"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Total obrigatório (horas)" required>
                <UInput
                  v-model.number="proposalForm.required_total_hours"
                  type="number"
                  min="0"
                  step="0.5"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Hora de início" required>
                <UInput
                  v-model="proposalForm.final_time_start"
                  type="time"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Hora de fim" required>
                <UInput
                  v-model="proposalForm.final_time_end"
                  type="time"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Pausa (min.)" required>
                <UInput
                  v-model.number="proposalForm.final_break_minutes"
                  type="number"
                  min="0"
                  step="5"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Total diário (min.)">
                <UInput
                  :model-value="proposalDailyMinutes"
                  type="number"
                  readonly
                  disabled
                  class="w-full"
                />
              </UFormField>
            </div>

            <UFormField label="Dias finais" required class="mt-4">
              <div class="flex flex-wrap gap-2">
                <UButton
                  v-for="day in weekdayOptions"
                  :key="day.value"
                  :label="day.label"
                  size="sm"
                  :color="proposalForm.final_weekdays.includes(day.value) ? 'primary' : 'neutral'"
                  :variant="proposalForm.final_weekdays.includes(day.value) ? 'solid' : 'outline'"
                  :disabled="proposalSaving"
                  @click="proposalForm.final_weekdays = proposalForm.final_weekdays.includes(day.value) ? proposalForm.final_weekdays.filter(item => item !== day.value) : [...proposalForm.final_weekdays, day.value]"
                />
              </div>
            </UFormField>

            <div class="mt-4 rounded-xl border border-default bg-elevated/30 px-4 py-3">
              <p class="text-sm font-medium text-highlighted">
                O sistema calcula automaticamente a duração necessária e a data final prevista a partir dos parâmetros definidos.
              </p>
              <div class="mt-3 grid gap-3 text-sm text-toned md:grid-cols-2 xl:grid-cols-3">
                <p>
                  <span class="font-medium text-highlighted">Início final:</span> {{ proposalForm.final_start_date || '—' }}
                </p>
                <p>
                  <span class="font-medium text-highlighted">Fim previsto:</span> {{ proposalComputedFinalEndDate || '—' }}
                </p>
                <p>
                  <span class="font-medium text-highlighted">Dias ativos por semana:</span> {{ proposalForm.final_weekdays.length || '—' }}
                </p>
                <p>
                  <span class="font-medium text-highlighted">Minutos por dia:</span> {{ proposalDailyMinutes || '—' }}
                </p>
                <p>
                  <span class="font-medium text-highlighted">Horas por dia:</span> {{ proposalDailyMinutes > 0 ? `${proposalDailyHours} h` : '—' }}
                </p>
                <p>
                  <span class="font-medium text-highlighted">Dias necessários:</span> {{ proposalRequiredWorkdays || '—' }}
                </p>
              </div>
            </div>
          </section>

          <section class="rounded-lg border border-default bg-default/30 p-4">
            <div class="mb-3 flex items-start gap-2">
              <UIcon name="i-lucide-user-check" class="mt-1 size-4 text-primary" />
              <div class="flex-1">
                <h3 class="text-sm font-semibold text-highlighted">
                  Atribuição de aluno (opcional)
                </h3>
                <p class="text-xs text-toned">
                  Pode criar a oportunidade agora e atribuir o aluno mais tarde, ou marcar a opção abaixo para atribuir no mesmo passo. O tutor é sempre tratado depois no gestão de tutoria.
                </p>
              </div>
            </div>

            <UCheckbox
              v-model="proposalForm.assign_student_now"
              label="Quero atribuir aluno agora"
              :disabled="proposalSaving"
            />

            <div v-if="proposalForm.assign_student_now" class="mt-4 grid gap-4 md:grid-cols-2">
              <UFormField label="Aluno" required>
                <USelect
                  v-model="proposalForm.student_id"
                  :items="placementStudentOptions"
                  :loading="placementStudentsLoading"
                  placeholder="Selecionar aluno"
                  :disabled="proposalSaving || placementStudentsLoading"
                  class="w-full"
                />
              </UFormField>
              <UFormField label="Observações">
                <UTextarea
                  v-model="proposalForm.note"
                  :rows="3"
                  placeholder="Observações internas"
                  :disabled="proposalSaving"
                  class="w-full"
                />
              </UFormField>
            </div>
          </section>
        </div>

        <div class="flex justify-end gap-2 border-t border-default bg-default/60 px-6 py-4">
          <UButton
            label="Cancelar"
            color="neutral"
            variant="outline"
            :disabled="proposalSaving"
            @click="proposalCreateOpen = false"
          />
          <UButton
            :label="proposalSubmitLabel"
            icon="i-lucide-plus"
            :loading="proposalSaving"
            @click="createProposal"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="assignStudentOpen"
    title="Atribuir aluno à oportunidade"
    description="Selecione o aluno a colocar nesta oportunidade. O tutor pode ser associado mais tarde através do fluxo de tutoria."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="assignStudentError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="assignStudentError"
        />
        <div v-if="selectedSchoolInternship" class="rounded-lg border border-default bg-default/30 p-3 text-sm">
          <p class="font-medium text-highlighted">
            {{ selectedSchoolInternship.title || 'Oportunidade' }}
          </p>
          <p class="text-xs text-toned">
            {{ selectedSchoolInternship.course_name || '—' }} · {{ selectedSchoolInternship.location || 'Local a confirmar' }}
          </p>
        </div>
        <UFormField label="Aluno" required>
          <USelect
            v-model="assignStudentForm.student_id"
            :items="placementStudentOptions"
            :loading="placementStudentsLoading"
            placeholder="Selecionar aluno"
            :disabled="assignStudentSaving || placementStudentsLoading"
            class="w-full"
          />
        </UFormField>
        <UFormField
          label="Entidade recetora"
          help="Sem unidade atribuída, a empresa assumirá diretamente a gestão institucional do estágio."
        >
          <USelect
            v-model="assignStudentForm.company_location"
            :items="receiverEntityOptions"
            placeholder="Selecionar entidade recetora"
            :disabled="assignStudentSaving"
            class="w-full"
          />
        </UFormField>
        <UFormField label="Observações">
          <UTextarea
            v-model="assignStudentForm.note"
            :rows="3"
            placeholder="Observações internas"
            :disabled="assignStudentSaving"
            class="w-full"
          />
        </UFormField>
        <div class="flex justify-end gap-2">
          <UButton
            label="Cancelar"
            color="neutral"
            variant="outline"
            :disabled="assignStudentSaving"
            @click="closeAssignStudentModal"
          />
          <UButton
            label="Atribuir aluno"
            icon="i-lucide-user-plus"
            :loading="assignStudentSaving"
            @click="submitAssignStudent"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="coursesModalOpen"
    title="Gerir cursos autorizados"
    description="Selecione os cursos em que a empresa pode operar neste ano letivo."
  >
    <template #body>
      <div class="space-y-4">
        <div class="grid gap-3 rounded-lg border border-default bg-default/40 p-4 text-sm md:grid-cols-2">
          <p><span class="font-medium text-highlighted">Empresa:</span> {{ companyDisplayName }}</p>
          <p><span class="font-medium text-highlighted">Ano letivo:</span> {{ selectedSchoolYearCode || '—' }}</p>
        </div>

        <UAlert
          v-if="showingRequestedCourseSuggestion"
          color="info"
          variant="soft"
          icon="i-lucide-info"
          title="Os cursos preferidos da empresa aparecem como sugestão inicial até existir uma decisão guardada."
        />

        <UFormField
          label="Cursos autorizados"
          :help="draftCourseIds.length ? 'Pode selecionar mais do que um curso.' : 'Selecione um ou mais cursos.'"
        >
          <USelectMenu
            v-model="draftCourseIds"
            :items="courseSelectItems"
            value-key="id"
            label-key="label"
            :filter-fields="['search', 'label', 'code']"
            :search-input="{ placeholder: 'Pesquisar curso ou sigla' }"
            multiple
            placeholder="Selecionar cursos"
            :virtualize="{ estimateSize: 44 }"
            class="w-full"
          >
            <template #default>
              <span class="block truncate text-left">{{ draftCoursesSummary }}</span>
            </template>

            <template #item-label="{ item }">
              <div class="flex min-w-0 items-center gap-2">
                <span class="truncate">{{ item.label }}</span>
                <span v-if="item.code" class="shrink-0 text-xs text-toned">({{ item.code }})</span>
              </div>
            </template>
          </USelectMenu>
        </UFormField>

        <div class="rounded-lg border border-default bg-default/40 p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-sm font-medium text-highlighted">
              Cursos selecionados
            </p>
            <UBadge color="neutral" variant="soft" :label="`${draftCourseIds.length} selecionado${draftCourseIds.length === 1 ? '' : 's'}`" />
          </div>

          <div v-if="draftCourseBadges.length" class="mt-3 flex flex-wrap gap-2">
            <UBadge
              v-for="course in draftCourseBadges"
              :key="course.id"
              color="info"
              variant="soft"
              class="gap-1"
            >
              <span>{{ course.code ? `${course.label} (${course.code})` : course.label }}</span>
              <UButton
                :aria-label="`Remover ${course.label}`"
                icon="i-lucide-x"
                size="xs"
                color="neutral"
                variant="ghost"
                class="-mr-1"
                @click="removeDraftCourse(course.id)"
              />
            </UBadge>
          </div>
          <p v-else class="mt-3 text-sm text-toned">
            Ainda não foi selecionado nenhum curso.
          </p>
        </div>

        <UAlert
          v-if="coursesError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="coursesError"
        />

        <div class="flex justify-end gap-2">
          <UButton
            label="Voltar"
            color="neutral"
            variant="subtle"
            :disabled="savingCourses"
            @click="closeCoursesModal"
          />
          <UButton
            label="Guardar cursos"
            :loading="savingCourses"
            :disabled="!selectedSchoolYearCode || courseOptionsLoading || coursesLoading"
            @click="saveCoursesFromModal"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="tutorCreateOpen"
    title="Criar tutor"
    description="Crie diretamente um tutor associado a esta empresa."
  >
    <template #body>
      <div class="space-y-4">
        <div class="grid gap-3 md:grid-cols-2">
          <UFormField label="Nome" required>
            <UInput v-model="tutorForm.first_name" placeholder="Nome" />
          </UFormField>
          <UFormField label="Apelido" required>
            <UInput v-model="tutorForm.last_name" placeholder="Apelido" />
          </UFormField>
          <UFormField label="Correio eletrónico" required>
            <UInput v-model="tutorForm.email" type="email" placeholder="tutor@empresa.pt" />
          </UFormField>
          <UFormField label="Telefone" required>
            <UInput v-model="tutorForm.phone" placeholder="+351 912 000 000" />
          </UFormField>
          <UFormField label="Cargo/Função" required>
            <UInput v-model="tutorForm.position" placeholder="Por exemplo, Chefe de unidade" />
          </UFormField>
          <UFormField label="Unidade" :required="Boolean(activeLocationOptions.length)">
            <USelect v-model="tutorForm.default_location" :items="activeLocationOptions" placeholder="Selecionar unidade" />
          </UFormField>
        </div>

        <UFormField label="Palavra-passe temporária">
          <UInput v-model="tutorForm.temporary_password" type="password" placeholder="Opcional" />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton
            label="Cancelar"
            color="neutral"
            variant="outline"
            :disabled="savingTutor"
            @click="tutorCreateOpen = false"
          />
          <UButton
            label="Criar tutor"
            icon="i-lucide-user-plus"
            :loading="savingTutor"
            @click="createTutor"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="inviteCreateOpen"
    title="Convidar tutor"
    description="Envie um convite por correio eletrónico para que o tutor crie a sua conta."
  >
    <template #body>
      <div class="space-y-4">
        <UFormField label="Correio eletrónico" required>
          <UInput v-model="inviteForm.email" type="email" placeholder="tutor@empresa.pt" />
        </UFormField>

        <div class="grid gap-3 md:grid-cols-2">
          <UFormField label="Primeiro nome" required>
            <UInput v-model="inviteForm.first_name" placeholder="Primeiro nome" />
          </UFormField>
          <UFormField label="Apelido" required>
            <UInput v-model="inviteForm.last_name" placeholder="Apelido" />
          </UFormField>
          <UFormField label="Telefone" required>
            <UInput v-model="inviteForm.phone" placeholder="+351 912 000 000" />
          </UFormField>
          <UFormField label="Cargo/Função" required>
            <UInput v-model="inviteForm.position" placeholder="Por exemplo, Chefe de unidade" />
          </UFormField>
        </div>

        <UFormField
          label="Unidade"
          :required="Boolean(activeLocationOptions.length)"
          :help="activeLocationOptions.length ? 'Obrigatória porque a empresa tem unidades ativas.' : 'Sem unidades ativas disponíveis.'"
        >
          <USelect
            v-model="inviteForm.default_location"
            :items="activeLocationOptions"
            :disabled="!activeLocationOptions.length"
            placeholder="Selecionar unidade"
          />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton
            label="Cancelar"
            color="neutral"
            variant="outline"
            :disabled="savingTutor"
            @click="inviteCreateOpen = false"
          />
          <UButton
            label="Enviar convite"
            icon="i-lucide-send"
            :loading="savingTutor"
            @click="createInvite"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="tutorAssignmentsOpen"
    :title="`Estágios de ${selectedTutor?.name || 'tutor'}`"
    description="Estágios ativos atribuídos a este tutor."
  >
    <template #body>
      <div class="space-y-4">
        <p v-if="!activeAssignmentsForTutor(selectedTutor).length" class="text-sm text-toned">
          Este tutor não tem estágios ativos atribuídos.
        </p>
        <div v-else class="max-h-[420px] overflow-auto rounded-xl border border-default">
          <table class="w-full min-w-[600px] divide-y divide-default text-sm">
            <thead class="bg-elevated/50">
              <tr>
                <th class="px-4 py-3 text-left font-medium text-toned">
                  Aluno
                </th>
                <th class="px-4 py-3 text-left font-medium text-toned">
                  Curso
                </th>
                <th class="px-4 py-3 text-left font-medium text-toned">
                  Estado
                </th>
                <th class="px-4 py-3 text-left font-medium text-toned">
                  Unidade
                </th>
                <th class="px-4 py-3 text-left font-medium text-toned">
                  Ação
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-default">
              <tr v-for="assignment in activeAssignmentsForTutor(selectedTutor)" :key="assignment.id">
                <td class="px-4 py-3 text-toned">
                  {{ assignmentStudentLabel(assignment) }}
                </td>
                <td class="px-4 py-3 text-toned">
                  {{ assignmentCourseLabel(assignment) }}
                </td>
                <td class="px-4 py-3">
                  <UBadge :color="assignmentStatusColor(assignment.status)" variant="subtle">
                    {{ assignmentStatusLabel(assignment.status) }}
                  </UBadge>
                </td>
                <td class="px-4 py-3 text-toned">
                  {{ assignment.company_location_name || '—' }}
                </td>
                <td class="px-4 py-3">
                  <TableActionButton
                    size="xs"
                    color="neutral"
                    variant="outline"
                    label="Abrir"
                    icon="i-lucide-arrow-up-right"
                    @click="openAssignment(assignment.id)"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="tutorAssignOpen"
    :title="`Atribuir estágio a ${selectedTutor?.name || 'tutor'}`"
    description="Escolha uma oportunidade disponível e um aluno para criar o estágio diretamente neste tutor."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="!availableSchoolInternshipOptions.length"
          color="info"
          variant="soft"
          icon="i-lucide-info"
          title="Não existem oportunidades disponíveis paro estágio."
        />
        <UAlert
          v-else-if="!selectedTutor?.default_location"
          color="warning"
          variant="soft"
          icon="i-lucide-triangle-alert"
          title="Este tutor não tem unidade associada."
        />
        <template v-else>
          <UFormField label="Oportunidade" required>
            <USelect v-model="selectedTutorOpportunityId" :items="availableSchoolInternshipOptions" placeholder="Selecionar oportunidade" />
          </UFormField>
          <UFormField label="Aluno" required>
            <USelect
              v-model="selectedTutorStudentId"
              :items="placementStudentOptions"
              :loading="placementStudentsLoading"
              placeholder="Selecionar aluno"
              :disabled="placementStudentsLoading"
            />
          </UFormField>
          <div class="rounded-lg border border-default bg-default/30 p-3 text-sm">
            <p class="font-medium text-highlighted">
              Entidade recetora
            </p>
            <p class="mt-1 text-toned">
              {{ selectedTutorLocationLabel || '—' }}
            </p>
          </div>
        </template>
        <div class="flex justify-end gap-2">
          <UButton
            label="Cancelar"
            color="neutral"
            variant="outline"
            :disabled="assignmentActionLoading"
            @click="tutorAssignOpen = false"
          />
          <UButton
            label="Atribuir a este tutor"
            icon="i-lucide-user-check"
            :loading="assignmentActionLoading"
            :disabled="!selectedTutorOpportunityId || !selectedTutorStudentId || !selectedTutor?.default_location || !availableSchoolInternshipOptions.length"
            @click="assignSelectedAssignmentToTutor"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="locationCreateOpen"
    :title="locationModalTitle"
    :description="locationModalDescription"
  >
    <template #body>
      <UAlert
        v-if="locationFormError"
        color="error"
        variant="soft"
        icon="i-lucide-circle-alert"
        :title="locationFormError"
        class="mb-4"
      />
      <CompanyLocationForm
        :model-value="locationForm"
        :errors="locationFieldErrors"
        :disabled="savingLocation"
        :submit-label="locationSubmitLabel"
        :submit-icon="locationMode === 'edit' ? 'i-lucide-save' : 'i-lucide-building-2'"
        :submit-loading="savingLocation"
        :warning="locationDependencyWarning"
        @update:model-value="Object.assign(locationForm, $event)"
        @submit="submitLocationForm"
        @cancel="closeLocationModal"
      />
    </template>
  </UModal>

  <UModal v-model:open="companyInfoOpen" title="Dados da empresa">
    <template #body>
      <div class="grid gap-3 text-sm">
        <p><span class="font-medium text-highlighted">Nome legal:</span> {{ company?.legal_name || '—' }}</p>
        <p><span class="font-medium text-highlighted">Nome comercial:</span> {{ company?.trade_name || '—' }}</p>
        <p><span class="font-medium text-highlighted">NIF:</span> {{ company?.vat_number || '—' }}</p>
        <p><span class="font-medium text-highlighted">Email institucional:</span> {{ company?.company_email || '—' }}</p>
        <p><span class="font-medium text-highlighted">Telefone:</span> {{ company?.phone || '—' }}</p>
        <p><span class="font-medium text-highlighted">Telemóvel:</span> {{ company?.mobile || '—' }}</p>
        <p><span class="font-medium text-highlighted">Site:</span> {{ company?.website || '—' }}</p>
      </div>
    </template>
  </UModal>

  <UModal v-model:open="contactInfoOpen" title="Contacto principal">
    <template #body>
      <div class="grid gap-3 text-sm">
        <p><span class="font-medium text-highlighted">Nome:</span> {{ company?.contact_name || '—' }}</p>
        <p><span class="font-medium text-highlighted">Cargo:</span> {{ company?.contact_role || '—' }}</p>
        <p><span class="font-medium text-highlighted">Email:</span> {{ company?.contact_email || '—' }}</p>
        <p><span class="font-medium text-highlighted">Telemóvel:</span> {{ company?.contact_mobile || '—' }}</p>
      </div>
    </template>
  </UModal>

  <UModal v-model:open="operationalInfoOpen" title="Estado">
    <template #body>
      <div class="grid gap-3 text-sm">
        <p><span class="font-medium text-highlighted">Estado da conta:</span> {{ accountStatusLabel }}</p>
        <p><span class="font-medium text-highlighted">Participação anual:</span> {{ annualActivationLabel }}</p>
        <p><span class="font-medium text-highlighted">Ano letivo ativo:</span> {{ company?.active_school_year_code || activeSchoolYearCode || '—' }}</p>
        <p><span class="font-medium text-highlighted">Estágios/estágios em curso:</span> {{ activeAssignmentCount }}</p>
        <p><span class="font-medium text-highlighted">Perfil completo:</span> {{ company?.profile_completed ? 'Sim' : 'Não' }}</p>
        <p v-if="company?.rejection_reason">
          <span class="font-medium text-highlighted">Motivo da rejeição:</span> {{ company.rejection_reason }}
        </p>
      </div>
    </template>
  </UModal>

  <UModal v-model:open="locationInfoOpen" title="Localização">
    <template #body>
      <div class="grid gap-3 text-sm">
        <p><span class="font-medium text-highlighted">Morada:</span> {{ company?.address_line || '—' }}</p>
        <p><span class="font-medium text-highlighted">Código postal:</span> {{ company?.postal_code || '—' }}</p>
        <p><span class="font-medium text-highlighted">Cidade:</span> {{ company?.city || '—' }}</p>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="rejectModalOpen"
    title="Rejeitar conta da empresa"
    description="Indique o motivo da rejeição antes de enviar a decisão."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="rejectModalError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="rejectModalError"
        />

        <UAlert
          v-if="rejectModalSuccess"
          color="success"
          variant="soft"
          icon="i-lucide-circle-check"
          :title="rejectModalSuccess"
        />

        <div class="space-y-3">
          <div class="grid gap-2 rounded-xl border border-default bg-elevated/20 p-4 text-sm">
            <p><span class="font-medium text-highlighted">Empresa:</span> {{ company?.legal_name || '—' }}</p>
            <p><span class="font-medium text-highlighted">Estado atual:</span> {{ accountStatusLabel }}</p>
          </div>

          <UFormField label="Motivo da rejeição">
            <UTextarea
              v-model="rejectionReason"
              :rows="4"
              placeholder="Explique porque motivo a conta é rejeitada."
              :disabled="reviewing || Boolean(rejectModalSuccess)"
            />
          </UFormField>
        </div>

        <div v-if="rejectModalSuccess" class="flex justify-end">
          <UButton
            label="Voltar"
            color="neutral"
            variant="outline"
            @click="closeRejectModal"
          />
        </div>

        <div v-else class="flex justify-end gap-2">
          <UButton
            label="Voltar"
            color="neutral"
            variant="outline"
            :disabled="reviewing"
            @click="closeRejectModal"
          />
          <UButton
            label="Enviar"
            color="error"
            :loading="reviewing"
            @click="submitRejection"
          />
        </div>
      </div>
    </template>
  </UModal>
</template>
