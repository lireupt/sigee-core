import { HttpError, httpRequest } from '../lib/http'
import { parseApiFormErrors } from './apiForm'
import type {
  CompanyProposal,
  CompanyProposalWritePayload,
  SchoolInternshipAssignStudentPayload,
  SchoolManagedAssignmentPayload,
  SchoolManagedAssignmentResponse
} from './companyArea'
import { cleanStudentDisplayName } from './studentNames'
import {
  applicationStatusLabel,
  assignmentStatusLabel,
  companyAccessStatusLabel,
  companyInviteStatusLabel,
  companyParticipationLabel,
  companyStatusLabel,
  enrollmentStatusLabel,
  enrollmentStatusSeverity,
  fetchAvailableSchoolYears,
  fetchOperationsDashboardSummary,
  formatSuperDirectorDate,
  formatSuperDirectorDateTime,
  internshipStatusLabel,
  summarizeSuperDirectorError,
  type OperationsSummary,
  type SuperDirectorAssignment,
  type SuperDirectorAssignmentDetail,
  type SuperDirectorCompany,
  type SuperDirectorCompanyCourse,
  type SuperDirectorCompanyDetail,
  type SuperDirectorCourse,
  type SuperDirectorInvite,
  type SuperDirectorPendingCompanyInvite,
  type SuperDirectorStudentDetail,
  type StudentAdministrativeUpdatePayload,
  type SuperDirectorTimesheetProgress
} from './superDirector'

type PaginatedResponse<T> = {
  count?: number
  results?: T[]
}

type ApiErrorPayload = {
  detail?: string
  error?: {
    fields?: Record<string, string[] | string>
  }
  application_id?: string[] | string
  student_id?: string[] | string
  school_year?: string[] | string
}

export type DirectorStudent = {
  id?: number | string
  full_name?: string
  display_name?: string
  email?: string
  student_number?: string
  course?: string
  school_year?: string
  class_group?: string
  curricular_year?: string | number
  status?: string
  internship_status?: 'no_internship' | 'proposal_pending' | 'assigned' | 'in_progress' | 'completed' | string
  internship_status_label?: string
  placement_context?: 'initial' | 'reassignment' | string
  last_interrupted_assignment?: {
    id?: number | string
    internship_title?: string
    company_name?: string
    interruption_reason?: string
    interruption_requested_at?: string | null
    interruption_decided_at?: string | null
    interruption_decision_note?: string
    approved_minutes?: number
    required_minutes?: number
    remaining_minutes?: number
    approved_hours?: number
    required_hours?: number
    remaining_hours?: number
  } | null
}

export type DirectorOffer = {
  id: number | string
  title?: string
  company_name?: string
  company?: {
    name?: string
  } | string
  company_id?: number | string
  company_uses_tutors?: boolean
  created_by_name?: string
  status?: string
  rejection_reason?: string
  school_year_code?: string
  course_name?: string
  course?: {
    name?: string
  }
  archived_at?: string | null
  description?: string
  location?: string
  required_skills?: string
  created_at?: string
  updated_at?: string
  submitted_at?: string | null
  reviewed_at?: string | null
  approved_at?: string | null
  rejected_at?: string | null
  planned_start_date?: string | null
  suggested_start_date?: string | null
  suggested_end_date?: string | null
  suggested_time_start?: string | null
  suggested_time_end?: string | null
  suggested_break_minutes?: number | null
  suggested_total_minutes?: number | null
  suggested_notes?: string
  suggested_weekdays?: string[]
  slots?: number | null
  total_vagas?: number | null
  vagas_ocupadas?: number | null
  vagas_disponiveis?: number | null
  final_start_date?: string | null
  final_end_date?: string | null
  final_weekdays?: string[]
  final_time_start?: string | null
  final_time_end?: string | null
  final_break_minutes?: number | null
  final_total_minutes?: number | null
  finalized_by?: number | string | null
  finalized_at?: string | null
  final_planning_locked?: boolean
  final_planning_approved_at?: string | null
  final_planning_approved_by?: number | string | null
  final_planning_approved_by_name?: string
  final_planning_last_changed_at?: string | null
  final_planning_last_changed_by?: number | string | null
  final_planning_last_changed_by_name?: string
  final_planning_revisions?: Array<{
    id: number
    revision_number: number
    changed_at?: string | null
    changed_by?: number | string | null
    changed_by_name?: string
    reason?: string
    previous_values?: Record<string, unknown>
    new_values?: Record<string, unknown>
    changed_fields?: string[]
  }>
  required_total_minutes?: number | null
  suggested_days?: Array<{
    weekday: string
    expected_hours?: number
    is_active?: boolean
  }>
  final_days?: Array<{
    weekday: string
    expected_hours?: number
    is_active?: boolean
  }>
  planning_readiness?: {
    status?: 'final_pending' | 'validated' | 'ready_for_daily_log' | string
    final_planning_complete?: boolean
    has_accepted_assignment?: boolean
    ready_for_daily_log?: boolean
    reasons?: string[]
  }
}

export type DirectorApplication = {
  id: number | string
  student?: number | string
  student_name?: string
  student_email?: string
  student_number?: string
  internship_offer?: number | string
  internship_offer_title?: string
  company_name?: string
  course_name?: string
  school_year_code?: string
  status?: string
  assignment_status?: string
  assignment_id?: number | string
  created_at?: string
}

export type DirectorAssignment = {
  id: number | string
  status?: string
}

export type DirectorAssignmentListItem = SuperDirectorAssignment & {
  student?: number | string
  approved_minutes?: number
  required_minutes?: number
  missing_expected_days_count?: number
  course_name?: string
  company_name?: string
  assignment_operational_state?: string
}
export type DirectorAssignmentDetail = SuperDirectorAssignmentDetail & {
  course_id?: number | string
  company_name?: string
  approved_minutes?: number
  required_minutes?: number
  missing_expected_days_count?: number
  closed_early_at?: string | null
  closed_early_reason?: string | null
}
export type DirectorDocumentTemplate = {
  id: number | string
  code?: string
  name?: string
  description?: string
  file?: string
  course?: number | null
  school_year?: number | null
  is_active?: boolean
  is_required?: boolean
  created_at?: string
}
export type DirectorAssignmentDocument = {
  id: number | string
  name?: string
  file?: string
  template?: number | null
  template_code?: string
  template_name?: string
  status?: 'uploaded' | 'validated' | 'rejected' | string
  uploaded_at?: string
  reviewed_at?: string | null
  review_comment?: string
  created_at?: string
  updated_at?: string
  uploaded_by?: string
}
export type DirectorAssignmentCompletionChecklistItem = {
  key: string
  label: string
  status: 'ok' | 'warning' | 'pending' | 'not_applicable' | string
  detail: string
  blocking: boolean
  required_total?: number
  present_required_count?: number
  missing_required_count?: number
  present_required?: Array<{ id: number | string, code?: string, name?: string }>
  missing_required?: Array<{ id: number | string, code?: string, name?: string }>
  document_status_summary?: Array<{
    id: number | string
    code?: string
    name?: string
    total?: number
    uploaded?: number
    validated?: number
    rejected?: number
  }>
}
export type DirectorAssignmentCompletionChecklist = {
  assignment_status?: string
  can_complete_now?: boolean
  items: DirectorAssignmentCompletionChecklistItem[]
}
export type DirectorAssignmentOverviewItem = {
  id: number | string
  status?: string
  student_name?: string
  student_email?: string
  company?: string
  internship_title?: string
  course?: string
  link?: string
}
export type DirectorAssignmentOverview = {
  ready_to_complete: DirectorAssignmentOverviewItem[]
  missing_logs: DirectorAssignmentOverviewItem[]
  pending_exceptions: DirectorAssignmentOverviewItem[]
  missing_documents: DirectorAssignmentOverviewItem[]
  pending_evaluation: DirectorAssignmentOverviewItem[]
  recently_completed: DirectorAssignmentOverviewItem[]
}
export type DirectorStudentDetail = SuperDirectorStudentDetail
export type DirectorInvite = SuperDirectorInvite
export type DirectorPendingCompanyInvite = SuperDirectorPendingCompanyInvite
export type DirectorCompany = SuperDirectorCompany
export type DirectorCompanyDetail = SuperDirectorCompanyDetail
export type DirectorCompanyCourse = SuperDirectorCompanyCourse
export type DirectorCourse = SuperDirectorCourse
export type DirectorOperationsSummary = OperationsSummary
export type DirectorTimesheetProgress = SuperDirectorTimesheetProgress
export type DirectorCompanyCatalogItem = {
  id: number
  uuid: string
  name: string
  legal_name?: string
  trade_name?: string
  nif: string
  locality?: string
  address_line?: string
  postal_code?: string
  city?: string
  phone?: string
  website?: string
  company_email?: string
  contact_name?: string
  contact_role?: string
  contact_email?: string
  contact_mobile?: string
  account_status?: string
  activation_status?: string
  active_school_year_code?: string
  annual_status?: 'active' | 'inactive' | string
  authorized_courses: Array<{
    id: number
    name: string
    code?: string
  }>
  is_associated_to_my_course: boolean
  has_pending_request_for_my_course: boolean
  target_course_id?: number | null
  my_course_state: 'associated' | 'pending' | 'available' | 'inactive' | string
  available_action: 'consult' | 'request_association' | 'already_associated' | 'pending_request' | 'inactive' | string
}
export type DirectorYearTransitionCandidate = {
  previous_enrollment_id: number
  student_id: number | string
  student_name?: string
  student_email?: string
  student_number?: string
  course_id?: number
  course_name?: string
  source_school_year?: string
  target_school_year?: string
  source_class_group_id?: number | null
  source_class_group?: string
  source_class_group_label?: string
  source_turma_id?: number | null
  target_class_group_id?: number | null
  target_class_group?: string
  suggested_target_class_group_id?: number | null
  suggested_target_class_group_label?: string
  source_curricular_year?: number
  target_curricular_year?: number | null
  final_curricular_year?: number
  suggested_action?: 'progress' | 'retain' | 'change_class' | 'complete' | 'transfer_out' | 'do_not_enroll' | string
  allowed_actions?: string[]
  eligible?: boolean
  reason?: string
}
export type DirectorYearTransitionPreview = {
  count: number
  eligible_count: number
  class_groups: string[]
  source_class_groups?: Array<{
    id: number
    code: string
    label?: string
    curricular_year: number
  }>
  target_class_groups?: Array<{
    id: number
    code: string
    label?: string
    curricular_year: number
  }>
  results: DirectorYearTransitionCandidate[]
}
export type DirectorYearTransitionConfirmResponse = {
  created_count: number
  completed_count?: number
  skipped_count: number
  created: Array<{
    previous_enrollment_id?: number
    next_enrollment?: unknown
    continuation_decision_id?: number | null
  }>
  skipped: Array<{
    previous_enrollment_id?: number
    reason?: string
  }>
  completed?: Array<{
    previous_enrollment_id?: number
    action?: string
  }>
}
export type DirectorDailyLogQueueItem = {
  id: number | string
  entry_date?: string
  hours?: number
  status?: string
  activities_summary?: string
  observations_by_student?: string
  director_feedback?: string
  updated_at?: string
  reviewed_at?: string | null
  evidence_count?: number
  has_director_feedback?: boolean
  student?: {
    id?: number | string
    full_name?: string
  }
  assignment?: {
    id?: number | string
    internship_title?: string
    company_name?: string
    course_name?: string
    school_year_code?: string
    missing_expected_days_count?: number
    escalation_threshold_reached?: boolean
  }
}
export type DirectorDailyLogDetail = DirectorDailyLogQueueItem & {
  submitted_at?: string | null
  reviewed_by?: {
    id?: number | string
    full_name?: string
  } | null
  student?: {
    id?: number | string
    full_name?: string
    email?: string
  }
  assignment?: {
    id?: number | string
    internship_title?: string
    company_name?: string
    course_name?: string
    school_year_code?: string
    missing_expected_days_count?: number
    escalation_threshold_reached?: boolean
    internship?: {
      id?: number | string
      title?: string
      location?: string
      start_date?: string | null
      end_date?: string | null
    }
  }
  daily_log?: {
    id?: number | string
    status?: string
    total_required_hours?: number
    submitted_hours?: number
    approved_hours?: number
    remaining_hours?: number
  }
  expected_days?: DirectorExpectedLogDay[]
  evidences?: DirectorDailyLogEvidence[]
  attendance_status?: 'pending' | 'present' | 'absent' | string
  attendance_confirmed_at?: string | null
  attendance_confirmed_by?: {
    id?: number | string
    full_name?: string
    role?: string
  } | null
  attendance_note?: string
  reopen_history?: Array<{
    id: string
    previous_status?: string
    new_status?: string
    reason?: string
    divergence_origin?: string
    created_at?: string | null
    reopened_by?: {
      id?: number | string
      full_name?: string
    } | null
  }>
}
export type DirectorDailyLogEvidence = {
  id: number | string
  file_url?: string
  file_name?: string
  file_type?: string
  caption?: string
  created_at?: string
  uploaded_by?: {
    id?: number | string
    full_name?: string
  } | null
}
export type DirectorDailyLogSummary = {
  submitted_count: number
  needs_changes_count?: number
  approved_recent_count?: number
  missing_expected_days_count?: number
  students_with_missing_days_count?: number
  students_with_3plus_missing_days_count?: number
}
export type DirectorExpectedDayExceptionListItem = {
  id: string
  status?: string
  exception_type?: string
  reason_code?: string
  student_note?: string
  director_decision_note?: string
  submitted_at?: string | null
  reviewed_at?: string | null
  has_attachments?: boolean
  expected_day?: {
    id?: number | string
    date?: string
    status?: string
  }
  assignment?: {
    id?: number | string
    student_name?: string
    company_name?: string
    internship_title?: string
  }
  attachments?: DirectorExpectedDayExceptionAttachment[]
}
export type DirectorExpectedDayExceptionAttachment = {
  id: number | string
  file?: string
  file_name?: string
  created_at?: string
}
export type DirectorExpectedLogDay = {
  id: number | string
  expected_date: string
  expected_hours?: number
  status?: string
  source_weekday?: string
  has_entry?: boolean
  entry_id?: number | string | null
  entry_status?: string | null
  entry?: {
    id?: number | string
    hours?: number
    status?: string
    submitted_at?: string | null
    reviewed_at?: string | null
    director_feedback?: string
    evidence_count?: number
  } | null
  exception?: DirectorExpectedDayExceptionListItem | null
}
export type DirectorAssignmentOperationalDetail = DirectorAssignmentDetail & {
  student_summary?: {
    id?: number | string
    full_name?: string
    email?: string
    student_number?: string
  } | null
  company_summary?: {
    id?: number | string | null
    name?: string
    email?: string
  } | null
  internship_summary?: {
    id?: number | string
    title?: string
    location?: string
    course_name?: string
    start_date?: string | null
    end_date?: string | null
    expected_end_date?: string | null
  } | null
  daily_log_summary?: {
    id?: number | string
    status?: string
    total_required_hours?: number
    submitted_hours?: number
    approved_hours?: number
    pending_hours?: number
    remaining_hours?: number
    execution_percentage?: number
    expected_days_count?: number
    submitted_expected_days_count?: number
    approved_expected_days_count?: number
    missing_expected_days_count?: number
  } | null
  final_evaluation_summary?: {
    status?: string
    final_grade?: string | number | null
    company_submitted_at?: string | null
    reviewed_at?: string | null
    finalized_at?: string | null
  } | null
  expected_days?: DirectorExpectedLogDay[]
}
export type DirectorFinalEvaluation = {
  id: number | string
  assignment?: number | string
  status?: string
  tutor_name?: string
  tutor_phone?: string
  orientador_name?: string
  attendance_punctuality?: number | null
  interpersonal_relationship?: number | null
  integration_company_culture?: number | null
  initiative?: number | null
  technical_domain?: number | null
  rigor_quality?: number | null
  safety_rules?: number | null
  technical_competences?: number | null
  report?: number | null
  observations?: string
  attitudes_average?: string | number | null
  knowledge_capabilities_average?: string | number | null
  final_grade?: string | number | null
  company_submitted_at?: string | null
  reviewed_at?: string | null
  finalized_at?: string | null
}
export type DirectorDailySummaryReportRow = {
  id: number | string
  status?: string
  submitted_at?: string | null
  reviewed_at?: string | null
  review_feedback?: string
  generated_pdf_at?: string | null
  pdf_url?: string
  source_entry_count?: number
  source_approved_hours?: number
  readiness?: {
    is_ready?: boolean
    reasons?: string[]
  }
  snapshot?: {
    totals?: {
      approved_hours?: number
      required_hours?: number
      entry_count?: number
    }
    rows?: Array<{
      entry_id?: number | string
      entry_date?: string
      hours?: number
      activities_summary?: string
      observations_by_student?: string
    }>
  }
  student?: {
    id?: number | string
    full_name?: string
    email?: string
  }
  assignment?: {
    id?: number | string
    internship_title?: string
    company_name?: string
    course_name?: string
    school_year_code?: string
  }
  reviewed_by?: {
    id?: number | string
    full_name?: string
  } | null
}
export type DirectorOperationalStatus =
  | 'without_assignment'
  | 'no_records'
  | 'in_progress'
  | 'near_complete'
  | 'completed'

export type DirectorStudentFollowUpRow = {
  student_id?: number | string
  student_label: string
  student_email?: string
  student_number?: string
  course_name?: string
  company_name?: string
  assignment_id?: number | string
  assignment_status?: string
  approved_minutes: number
  required_minutes: number
  progress_ratio: number
  missing_expected_days_count: number
  operational_status: DirectorOperationalStatus
}
export type DirectorAttentionAssignmentPreview = {
  assignment_id?: string | number
  student_label?: string
  student_email?: string
  course_name?: string
  internship_title?: string
  approved_minutes?: number
  required_minutes?: number
  progress_ratio?: number
}

export type DirectorOnboardingCourseOption = {
  id: number
  name?: string
  code?: string
}

export type DirectorOnboardingInterestStatus = {
  has_operational_scope?: boolean
  onboarding_interest_submitted?: boolean
  course_options?: DirectorOnboardingCourseOption[]
  preferred_course?: DirectorOnboardingCourseOption | null
  preferred_area_text?: string
  note?: string
  submitted_at?: string | null
}

export {
  applicationStatusLabel,
  assignmentStatusLabel,
  companyInviteStatusLabel,
  companyParticipationLabel,
  companyStatusLabel,
  companyAccessStatusLabel,
  enrollmentStatusLabel,
  enrollmentStatusSeverity,
  fetchAvailableSchoolYears,
  fetchOperationsDashboardSummary,
  formatSuperDirectorDate as formatDirectorDate,
  formatSuperDirectorDateTime as formatDirectorDateTime,
  summarizeSuperDirectorError
}

function getHttpErrorPayload(caught: HttpError): ApiErrorPayload {
  if (typeof caught.data === 'object' && caught.data !== null) {
    return caught.data as ApiErrorPayload
  }
  return {}
}

function getErrorTextField(payload: ApiErrorPayload, field: 'application_id' | 'student_id' | 'school_year') {
  const value = payload[field]
  if (Array.isArray(value)) {
    return value.filter((item): item is string => typeof item === 'string').join(' ')
  }
  return typeof value === 'string' ? value : ''
}

export function summarizeDirectorScopeError(caught: unknown, fallback = 'Ocorreu um erro ao carregar os dados.') {
  if (caught instanceof HttpError) {
    if (caught.status === 403) {
      return 'Este registo não está disponível nos seus cursos.'
    }
    if (caught.status === 404) {
      return 'Registo não encontrado.'
    }
  }

  return fallback
}

export function summarizeDirectorApplicationActionError(
  caught: unknown,
  fallback = 'Não foi possível atualizar a proposta.'
) {
  if (caught instanceof HttpError) {
    const payload = getHttpErrorPayload(caught)
    if (caught.status === 403) {
      return 'Esta proposta está fora dos seus cursos.'
    }
    if (caught.status === 404) {
      return 'Esta proposta já não está disponível.'
    }

    const detail = typeof payload.detail === 'string' ? payload.detail : ''
    const normalizedDetail = detail.toLowerCase()

    if (normalizedDetail.includes('transição inválida')) {
      return 'Esta proposta já não está num estado válido para esta ação.'
    }
    if (normalizedDetail.includes('apenas o estudante pode retirar')) {
      return 'Só o estudante pode retirar a própria proposta.'
    }
    if (normalizedDetail.includes('sem permissões')) {
      return 'Esta proposta está fora dos seus cursos.'
    }
  }

  return summarizeSuperDirectorError(caught, fallback)
}

export async function fetchDirectorOnboardingInterest(token: string) {
  return httpRequest<DirectorOnboardingInterestStatus>('/api/director/onboarding-interest/', {
    token,
    headers: {
      'X-Acting-Context': 'director'
    }
  })
}

export async function submitDirectorOnboardingInterest(
  token: string,
  payload: {
    preferred_course?: number | null
    preferred_area_text?: string
    note?: string
  }
) {
  return httpRequest<DirectorOnboardingInterestStatus>('/api/director/onboarding-interest/', {
    method: 'POST',
    token,
    headers: {
      'X-Acting-Context': 'director'
    },
    body: payload
  })
}

export function summarizeDirectorAssignmentCreateError(
  caught: unknown,
  fallback = 'Não foi possível propor o estágio.'
) {
  if (caught instanceof HttpError) {
    const payload = getHttpErrorPayload(caught)
    if (caught.status === 403) {
      return 'Este estágio ou estudante está fora dos seus cursos.'
    }
    if (caught.status === 404) {
      return 'O estágio ou o aluno selecionado já não está disponível.'
    }

    const detail = typeof payload.detail === 'string' ? payload.detail : ''
    const applicationMessage = getErrorTextField(payload, 'application_id')
    const studentMessage = getErrorTextField(payload, 'student_id')
    const schoolYearMessage = getErrorTextField(payload, 'school_year')

    const rawMessage = [applicationMessage, studentMessage, schoolYearMessage, detail]
      .filter(Boolean)
      .join(' ')
      .toLowerCase()

    if (rawMessage.includes('internship_id and student_id are required')) {
      return 'Selecione o aluno e o estágio antes de enviar a proposta.'
    }
    if (rawMessage.includes('shortlist') || rawMessage.includes('selecionado para proposta')) {
      return 'Só pode propor o estágio depois de a proposta estar enviada.'
    }
    if (rawMessage.includes('não pertence ao ano letivo')) {
      return 'Esta proposta já não pertence ao ano letivo em contexto.'
    }
    if (rawMessage.includes('pending or accepted assignment')) {
      return 'Já existe uma proposta enviada ou aceite para este estudante neste estágio.'
    }
    if (rawMessage.includes('active internship assignment')) {
      return 'O estudante já tem um estágio ativo.'
    }
    if (rawMessage.includes('slots')) {
      return 'Este estágio não tem vagas disponíveis.'
    }
    if (rawMessage.includes('archived')) {
      return 'Este estágio está arquivado e já não pode receber novos estudantes.'
    }
    if (rawMessage.includes('approved internships') || rawMessage.includes('must be approved') || rawMessage.includes('only approved internships') || rawMessage.includes('approved or active internships')) {
      return 'Só pode atribuir estudantes a propostas aprovadas ou ativas.'
    }
    if (rawMessage.includes('matrícula ativa')) {
      return 'O estudante não tem matrícula ativa no ano letivo em contexto.'
    }
    if (rawMessage.includes('não corresponde ao curso')) {
      return 'O estudante não está matriculado no curso deste estágio no ano letivo em contexto.'
    }
    if (rawMessage.includes('ano letivo fechado')) {
      return 'O ano letivo em contexto está fechado para novos estágios.'
    }
    if (rawMessage.includes('sem permissões') || rawMessage.includes('fora do âmbito')) {
      return 'Este estágio ou estudante está fora dos seus cursos.'
    }
  }

  return summarizeSuperDirectorError(caught, fallback)
}

function buildQuery(params: Record<string, string | number | undefined>) {
  const query = new URLSearchParams()

  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    query.set(key, String(value))
  }

  return query.toString()
}

function normalizePaginated<T>(data: PaginatedResponse<T> | T[]) {
  if (Array.isArray(data)) {
    return {
      items: data,
      count: data.length
    }
  }

  return {
    items: Array.isArray(data.results) ? data.results : [],
    count: Number.isFinite(data.count) ? Number(data.count) : 0
  }
}

export function directorStudentLabel(item: DirectorStudent) {
  const name = item.display_name || cleanStudentDisplayName(item.full_name, item.student_number, item.email)
  return name || item.email || 'Estudante'
}

export function directorOfferStatusLabel(value?: string | null) {
  return internshipStatusLabel(value) || 'Sem estado'
}

export function directorOfferStatusColor(value?: string | null) {
  if (value === 'submitted') return 'warning'
  if (value === 'approved' || value === 'active') return 'success'
  if (value === 'rejected') return 'error'
  return 'neutral'
}

export function directorApplicationStatusColor(value?: string | null) {
  if (value === 'applied') return 'neutral'
  if (value === 'shortlisted') return 'warning'
  if (value === 'rejected') return 'error'
  if (value === 'withdrawn') return 'neutral'
  return 'neutral'
}

export function directorAssignmentStatusColor(value?: string | null) {
  if (value === 'proposed') return 'warning'
  if (value === 'interruption_requested') return 'warning'
  if (value === 'accepted' || value === 'completed') return 'success'
  if (value === 'interrupted') return 'error'
  if (value === 'declined' || value === 'cancelled') return 'error'
  return 'neutral'
}

export function directorDailyLogStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'submitted') return 'Por validar'
  if (normalized === 'approved') return 'Aprovado'
  if (normalized === 'needs_changes') return 'Alterações pedidas'
  if (normalized === 'reopened') return 'Reaberto'
  if (normalized === 'draft') return 'Rascunho'
  return '—'
}

export function directorDailyLogStatusColor(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'submitted') return 'warning'
  if (normalized === 'approved') return 'success'
  if (normalized === 'needs_changes') return 'error'
  if (normalized === 'reopened') return 'warning'
  if (normalized === 'draft') return 'neutral'
  return 'neutral'
}

export function directorExpectedDayExceptionStatusLabel(
  status?: string | null,
  exceptionType?: string | null
) {
  const normalizedStatus = String(status || '').trim().toLowerCase()
  const normalizedType = String(exceptionType || '').trim().toLowerCase()
  if (normalizedStatus === 'pending') return 'Justificação pendente'
  if (normalizedStatus === 'rejected') return 'Justificação rejeitada'
  if (normalizedStatus === 'approved' && normalizedType === 'absence') return 'Falta justificada'
  if (normalizedStatus === 'approved' && normalizedType === 'non_required') return 'Dia não aplicável'
  return '—'
}

export function directorExpectedDayExceptionStatusColor(status?: string | null) {
  const normalized = String(status || '').trim().toLowerCase()
  if (normalized === 'pending') return 'warning'
  if (normalized === 'approved') return 'success'
  if (normalized === 'rejected') return 'error'
  return 'neutral'
}

export function directorExpectedDayExceptionTypeLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'absence') return 'Comunicar ausência'
  if (normalized === 'non_required') return 'Dia não aplicável'
  return '—'
}

export function directorExpectedDayExceptionReasonLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'medical') return 'Motivo médico'
  if (normalized === 'personal') return 'Motivo pessoal'
  if (normalized === 'family') return 'Motivo familiar'
  if (normalized === 'company') return 'Motivo da empresa'
  if (normalized === 'school') return 'Motivo da escola'
  if (normalized === 'other') return 'Outro motivo'
  return '—'
}

export function directorOperationalStatusLabel(value: DirectorOperationalStatus) {
  if (value === 'without_assignment') return 'Sem atribuição'
  if (value === 'no_records') return 'Sem registos'
  if (value === 'near_complete') return 'Quase concluído'
  if (value === 'completed') return 'Concluído'
  return 'Em progresso'
}

export function directorOperationalStatusColor(value: DirectorOperationalStatus) {
  if (value === 'without_assignment') return 'warning'
  if (value === 'no_records') return 'neutral'
  if (value === 'near_complete') return 'warning'
  if (value === 'completed') return 'success'
  return 'primary'
}

export async function fetchDirectorStudents(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  has_assignment?: string
  internship_status?: string
  school_year?: string
  course?: number | string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/students/?${query}` : '/api/students/'
  const data = await httpRequest<PaginatedResponse<DirectorStudent> | DirectorStudent[]>(path, {
    token,
    actingContext: 'director'
  })
  return normalizePaginated(data)
}

export async function fetchAllDirectorStudents(token: string, params: {
  search?: string
  has_assignment?: string
  internship_status?: string
  school_year?: string
}) {
  const pageSize = 100
  let page = 1
  let total = 0
  const items: DirectorStudent[] = []

  do {
    const response = await fetchDirectorStudents(token, {
      ...params,
      page,
      page_size: pageSize
    })
    items.push(...response.items)
    total = response.count
    page += 1
  } while (items.length < total)

  return items
}

export async function fetchDirectorCompanies(token: string, params: {
  page?: number
  page_size?: number
  status?: string
  active_in_active_school_year?: string
  search?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/companies/?${query}` : '/api/companies/'
  const data = await httpRequest<PaginatedResponse<DirectorCompany> | DirectorCompany[]>(path, { token })
  return normalizePaginated(data)
}

export async function fetchDirectorCompanyCatalog(token: string, params: {
  page?: number
  page_size?: number
  name?: string
  nif?: string
  course_id?: number | string
  authorized_course_id?: number | string
  operational_state?: string
  association_state?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/companies/catalog/?${query}` : '/api/companies/catalog/'
  const data = await httpRequest<PaginatedResponse<DirectorCompanyCatalogItem> | { results: DirectorCompanyCatalogItem[]; count?: number }>(path, {
    token,
    actingContext: 'director'
  })
  return normalizePaginated(data)
}

export async function fetchDirectorPendingCompanyInvites(token: string, params: {
  page?: number
  page_size?: number
}) {
  const query = buildQuery({
    ...params,
    target_role: 'company',
    status: 'pending'
  })
  const path = query ? `/api/invitations/?${query}` : '/api/invitations/'
  const data = await httpRequest<PaginatedResponse<DirectorPendingCompanyInvite> | DirectorPendingCompanyInvite[]>(path, { token })
  return normalizePaginated(data)
}

export async function createDirectorCompanyInvite(token: string, email: string) {
  return httpRequest<{ detail?: string, code?: string }>('/api/invitations/company/', {
    method: 'POST',
    token,
    body: { email }
  })
}

export type DirectorManagedCompanyPayload = {
  legal_name: string
  vat_number: string
  company_email: string
  phone?: string
  address_line?: string
  contact_name: string
  contact_email?: string
  contact_mobile?: string
  course_ids: number[]
  school_year?: string
  data_origin?: Record<string, string>
  lookup_meta?: Record<string, string>
}

export async function createDirectorManagedCompany(token: string, payload: DirectorManagedCompanyPayload) {
  return httpRequest<DirectorCompanyDetail>('/api/companies/', {
    method: 'POST',
    token,
    body: payload
  })
}

export type DirectorCompanyInternalLookupResponse =
  | { exists: false }
  | {
      exists: true
      company: {
        id: number
        uuid: string
        nif: string
        legal_name: string
        trade_name?: string
        status: string
        activation_status: string
      }
      active_courses_in_active_school_year: { id: number; name: string; school_year_code: string }[]
      pending_association_request_course_ids: number[]
      active_school_year_code: string
      already_active_for_my_course?: boolean
      has_pending_request_for_my_course?: boolean
    }

export async function lookupDirectorCompanyByNifInternal(token: string, nif: string) {
  const query = new URLSearchParams({ nif }).toString()
  return httpRequest<DirectorCompanyInternalLookupResponse>(`/api/companies/lookup-by-nif/?${query}`, {
    token,
    actingContext: 'director'
  })
}

export async function requestDirectorCompanyCourseAssociation(
  token: string,
  companyUuid: number | string,
  payload: { course_id: number; note?: string }
) {
  return httpRequest<{
    status: 'pending' | 'already_active' | 'already_pending'
    detail: string
    request_id?: number
    company_uuid?: string
    course_id?: number
    school_year_code?: string
  }>(`/api/companies/${companyUuid}/request-course-association/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export async function sendDirectorCompanyAccessActivation(token: string, id: number | string) {
  return httpRequest<DirectorCompanyDetail>(`/api/companies/${id}/send-access-activation/`, {
    method: 'POST',
    token
  })
}

export async function resendDirectorCompanyInvite(token: string, id: number | string) {
  return httpRequest(`/api/invitations/${id}/resend/`, {
    method: 'POST',
    token
  })
}

export async function fetchDirectorCompanyDetail(token: string, id: number | string, schoolYear?: string) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query ? `/api/companies/${id}/?${query}` : `/api/companies/${id}/`
  return httpRequest<DirectorCompanyDetail>(path, { token })
}

export async function fetchDirectorCompanyCourses(token: string, id: number | string, schoolYear: string) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query ? `/api/companies/${id}/courses/?${query}` : `/api/companies/${id}/courses/`
  const data = await httpRequest<DirectorCompanyCourse[] | DirectorCompanyCourse>(path, { token })
  return Array.isArray(data) ? data : []
}

export async function fetchDirectorCompanyProposals(token: string, id: number | string, params: {
  page?: number
  page_size?: number
  school_year?: string
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/companies/${id}/internship-proposals/?${query}` : `/api/companies/${id}/internship-proposals/`
  const data = await httpRequest<PaginatedResponse<CompanyProposal> | CompanyProposal[]>(path, { token })
  return normalizePaginated(data)
}

export async function createDirectorCompanyProposal(
  token: string,
  id: number | string,
  payload: CompanyProposalWritePayload
) {
  return httpRequest<CompanyProposal>(`/api/companies/${id}/internship-proposals/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export async function createDirectorSchoolManagedAssignment(
  token: string,
  id: number | string,
  payload: SchoolManagedAssignmentPayload
) {
  return httpRequest<SchoolManagedAssignmentResponse<CompanyProposal, DirectorAssignmentListItem>>(
    `/api/companies/${id}/school-managed-assignments/`,
    {
      method: 'POST',
      token,
      body: payload
    }
  )
}

export async function updateDirectorSchoolInternshipOpportunity(
  token: string,
  companyId: number | string,
  internshipId: string,
  payload: SchoolManagedAssignmentPayload
) {
  return httpRequest<CompanyProposal>(
    `/api/companies/${companyId}/school-internships/${internshipId}/`,
    {
      method: 'PATCH',
      token,
      body: payload
    }
  )
}

export async function assignDirectorSchoolInternshipStudent(
  token: string,
  companyId: number | string,
  internshipId: string,
  payload: SchoolInternshipAssignStudentPayload
) {
  return httpRequest<DirectorAssignmentListItem>(
    `/api/companies/${companyId}/school-internships/${internshipId}/assign-student/`,
    {
      method: 'POST',
      token,
      body: payload
    }
  )
}

export async function saveDirectorCompanyCourses(
  token: string,
  id: number | string,
  payload: {
    school_year: string
    courses: Array<{ course_id: number, is_active: boolean }>
  }
) {
  return httpRequest(`/api/companies/${id}/courses/`, {
    method: 'PUT',
    token,
    body: payload
  })
}

export type DirectorCompanyTutorInvite = {
  id: string
  email: string
  status: string
  first_name?: string
  last_name?: string
  phone?: string
  position?: string
  default_location?: number | null
  default_location_name?: string
  invited_by_role?: string
  invited_by_name?: string
  company_id?: number
  company_name?: string
  created_at?: string
  sent_at?: string | null
  accepted_at?: string | null
  expires_at?: string | null
  resend_count?: number
}

export type DirectorCompanyTutorInvitePayload = {
  company_id: number
  email: string
  first_name: string
  last_name: string
  phone: string
  position: string
  default_location?: number | null
  confirm_enable_tutors?: boolean
}

export type DirectorCompanyLocation = {
  id: number
  name: string
  address_line?: string
  postal_code?: string
  city?: string
  phone?: string
  email?: string
  notes?: string
  is_active?: boolean
  tutors_count?: number
  assignments_count?: number
}

export type DirectorCompanyTutor = {
  id: number
  user_id?: number | null
  name?: string
  email?: string
  phone?: string
  position?: string
  default_location?: number | null
  default_location_name?: string
  is_active?: boolean
  assigned_assignments_count?: number
  active_assignments_count?: number
}

export type DirectorCompanyTutorCreatePayload = {
  first_name: string
  last_name: string
  email: string
  phone: string
  position: string
  default_location?: number
  temporary_password?: string
}

export type DirectorCompanyLocationPayload = {
  name: string
  address_line?: string
  postal_code?: string
  city?: string
  phone?: string
  email?: string
  notes?: string
}

export type DirectorCompanySettings = {
  uses_tutors: boolean
}

export async function fetchDirectorCompanyTutorInvites(token: string, params: {
  status?: string
  company_id?: number
} = {}) {
  const query = buildQuery(params)
  const path = query
    ? `/api/director/company-tutor-invites/?${query}`
    : '/api/director/company-tutor-invites/'
  const data = await httpRequest<PaginatedResponse<DirectorCompanyTutorInvite> | DirectorCompanyTutorInvite[]>(path, { token })
  return Array.isArray(data) ? { items: data, count: data.length } : normalizePaginated(data)
}

export function createDirectorCompanyTutorInvite(
  token: string,
  payload: DirectorCompanyTutorInvitePayload
) {
  return httpRequest<DirectorCompanyTutorInvite>('/api/director/company-tutor-invites/', {
    method: 'POST',
    token,
    body: payload
  })
}

export function resendDirectorCompanyTutorInvite(token: string, id: string) {
  return httpRequest<DirectorCompanyTutorInvite>(
    `/api/director/company-tutor-invites/${id}/resend/`,
    { method: 'POST', token, body: {} }
  )
}

export function revokeDirectorCompanyTutorInvite(token: string, id: string) {
  return httpRequest<DirectorCompanyTutorInvite>(
    `/api/director/company-tutor-invites/${id}/revoke/`,
    { method: 'POST', token, body: {} }
  )
}

export async function fetchDirectorCompanyLocations(token: string, companyId: number) {
  const data = await httpRequest<DirectorCompanyLocation[]>(
    `/api/director/company-tutor-invites/companies/${companyId}/locations/`,
    { token }
  )
  return Array.isArray(data) ? data : []
}

export async function fetchDirectorCompanyOperationalTutors(token: string, companyUuid: number | string) {
  const data = await httpRequest<DirectorCompanyTutor[]>(
    `/api/companies/${companyUuid}/operational-tutors/`,
    { token }
  )
  return Array.isArray(data) ? data : []
}

export function createDirectorCompanyOperationalTutor(
  token: string,
  companyUuid: number | string,
  payload: DirectorCompanyTutorCreatePayload
) {
  return httpRequest<DirectorCompanyTutor>(`/api/companies/${companyUuid}/operational-tutors/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export function activateDirectorCompanyOperationalTutor(token: string, companyUuid: number | string, tutorId: number) {
  return httpRequest<DirectorCompanyTutor>(
    `/api/companies/${companyUuid}/operational-tutors/${tutorId}/activate/`,
    { method: 'POST', token, body: {} }
  )
}

export function deactivateDirectorCompanyOperationalTutor(token: string, companyUuid: number | string, tutorId: number) {
  return httpRequest<DirectorCompanyTutor>(
    `/api/companies/${companyUuid}/operational-tutors/${tutorId}/deactivate/`,
    { method: 'POST', token, body: {} }
  )
}

export type DirectorCompanyTutorUpdatePayload = {
  first_name?: string
  last_name?: string
  phone?: string
  position?: string
  default_location?: number | null
}

export function updateDirectorCompanyOperationalTutor(
  token: string,
  companyUuid: number | string,
  tutorId: number,
  payload: DirectorCompanyTutorUpdatePayload
) {
  return httpRequest<DirectorCompanyTutor>(
    `/api/companies/${companyUuid}/operational-tutors/${tutorId}/`,
    { method: 'PATCH', token, body: payload }
  )
}

export async function fetchDirectorCompanyOperationalLocations(token: string, companyUuid: number | string) {
  const data = await httpRequest<DirectorCompanyLocation[]>(
    `/api/companies/${companyUuid}/operational-locations/`,
    { token }
  )
  return Array.isArray(data) ? data : []
}

export function createDirectorCompanyOperationalLocation(
  token: string,
  companyUuid: number | string,
  payload: DirectorCompanyLocationPayload
) {
  return httpRequest<DirectorCompanyLocation>(`/api/companies/${companyUuid}/operational-locations/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export function updateDirectorCompanyOperationalLocation(
  token: string,
  companyUuid: number | string,
  locationId: number,
  payload: Partial<DirectorCompanyLocationPayload>
) {
  return httpRequest<DirectorCompanyLocation>(`/api/companies/${companyUuid}/operational-locations/${locationId}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export function activateDirectorCompanyOperationalLocation(token: string, companyUuid: number | string, locationId: number) {
  return httpRequest<DirectorCompanyLocation>(
    `/api/companies/${companyUuid}/operational-locations/${locationId}/activate/`,
    { method: 'POST', token, body: {} }
  )
}

export function deactivateDirectorCompanyOperationalLocation(token: string, companyUuid: number | string, locationId: number) {
  return httpRequest<DirectorCompanyLocation>(
    `/api/companies/${companyUuid}/operational-locations/${locationId}/deactivate/`,
    { method: 'POST', token, body: {} }
  )
}

export type DirectorTutorInviteCompany = {
  id: number
  legal_name: string
  trade_name: string
  company_email: string
  uses_tutors: boolean
}

export async function fetchDirectorTutorInviteCompanies(token: string, params: { search?: string } = {}) {
  const query = buildQuery(params)
  const path = query
    ? `/api/director/company-tutor-invites/companies/?${query}`
    : '/api/director/company-tutor-invites/companies/'
  const data = await httpRequest<DirectorTutorInviteCompany[]>(path, { token })
  return Array.isArray(data) ? data : []
}

export async function activateDirectorCompanyForActiveYear(token: string, id: number | string) {
  return httpRequest(`/api/companies/${id}/activate-active-school-year/`, {
    method: 'POST',
    token
  })
}

export async function fetchDirectorOffers(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  status?: string
  archived?: string | number
  available?: string | number
}) {
  const query = buildQuery(params)
  const path = query ? `/api/internships/?${query}` : '/api/internships/'
  const data = await httpRequest<PaginatedResponse<DirectorOffer> | DirectorOffer[]>(path, { token })
  return normalizePaginated(data)
}

export async function fetchAllDirectorOffers(token: string, params: {
  search?: string
  status?: string
  archived?: string | number
  available?: string | number
}) {
  const pageSize = 100
  let page = 1
  let total = 0
  const items: DirectorOffer[] = []

  do {
    const response = await fetchDirectorOffers(token, {
      ...params,
      page,
      page_size: pageSize
    })
    items.push(...response.items)
    total = response.count
    page += 1
  } while (items.length < total)

  return items
}

export async function fetchDirectorOfferDetail(token: string, id: number | string) {
  return httpRequest<DirectorOffer>(`/api/internships/${id}/`, { token })
}

export async function approveDirectorOffer(token: string, id: number | string) {
  return httpRequest<DirectorOffer>(`/api/internships/${id}/approve/`, {
    method: 'POST',
    token
  })
}

export async function rejectDirectorOffer(token: string, id: number | string, rejectionReason: string) {
  return httpRequest<DirectorOffer>(`/api/internships/${id}/reject/`, {
    method: 'POST',
    token,
    body: { rejection_reason: rejectionReason }
  })
}

export async function finalizeDirectorOfferPlanning(token: string, id: number | string, payload: Record<string, unknown>) {
  return httpRequest<DirectorOffer>(`/api/internships/${id}/finalize_schedule/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export async function fetchDirectorApplications(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  school_year?: string
  status?: string
  internship_offer?: string | number
}) {
  const query = buildQuery(params)
  const path = query ? `/api/applications/?${query}` : '/api/applications/'
  const data = await httpRequest<PaginatedResponse<DirectorApplication> | DirectorApplication[]>(path, { token })
  return normalizePaginated(data)
}

export async function fetchDirectorAssignments(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  course?: string
  company?: string
  status?: string
  student_id?: string | number
  school_year?: string
  progress?: 'low' | 'near_complete'
}) {
  const query = buildQuery(params)
  const path = query ? `/api/assignments/?${query}` : '/api/assignments/'
  const data = await httpRequest<PaginatedResponse<DirectorAssignmentListItem> | DirectorAssignmentListItem[]>(path, { token })
  return normalizePaginated(data)
}

export async function fetchAllDirectorAssignments(token: string, params: {
  search?: string
  course?: string
  status?: string
  student_id?: string | number
  school_year?: string
  progress?: 'low' | 'near_complete'
}) {
  const pageSize = 100
  let page = 1
  let total = 0
  const items: DirectorAssignmentListItem[] = []

  do {
    const response = await fetchDirectorAssignments(token, {
      ...params,
      page,
      page_size: pageSize
    })
    items.push(...response.items)
    total = response.count
    page += 1
  } while (items.length < total)

  return items
}

export async function fetchDirectorAssignmentOverview(token: string) {
  return httpRequest<DirectorAssignmentOverview>('/api/director/assignments/overview/', { token })
}

export async function fetchDirectorAssignmentDetail(token: string, id: number | string) {
  return httpRequest<DirectorAssignmentDetail>(`/api/assignments/${id}/`, { token })
}

export function assignDirectorAssignmentTutor(
  token: string,
  assignmentId: number | string,
  tutorId: number,
  payload: { reason?: string, note?: string } = {}
) {
  return httpRequest<DirectorAssignmentDetail>(`/api/assignments/${assignmentId}/assign-tutor/`, {
    method: 'POST',
    token,
    body: { company_tutor: tutorId, ...payload }
  })
}

export function removeDirectorAssignmentTutor(
  token: string,
  assignmentId: number | string,
  payload: { reason: string, note?: string }
) {
  return httpRequest<DirectorAssignmentDetail>(`/api/assignments/${assignmentId}/remove-tutor/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export async function fetchDirectorAssignmentDocuments(token: string, assignmentId: number | string) {
  return httpRequest<DirectorAssignmentDocument[]>(`/api/assignments/${assignmentId}/documents/`, { token })
}

export async function fetchDirectorDocumentTemplates(token: string, params: {
  course?: number | string | null
  school_year?: number | string | null
  is_active?: boolean
} = {}) {
  const query = buildQuery({
    course: params.course || undefined,
    school_year: params.school_year || undefined,
    is_active: typeof params.is_active === 'boolean' ? String(params.is_active) : undefined
  })
  const path = query ? `/api/document-templates/?${query}` : '/api/document-templates/'
  const data = await httpRequest<PaginatedResponse<DirectorDocumentTemplate> | DirectorDocumentTemplate[]>(path, { token })
  return normalizePaginated(data).items
}

export async function createDirectorAssignmentDocument(
  token: string,
  assignmentId: number | string,
  payload: {
    name: string
    file: File
    template?: number | string | null
  }
) {
  const formData = new FormData()
  formData.append('name', payload.name.trim())
  formData.append('file', payload.file)
  if (payload.template !== undefined && payload.template !== null && String(payload.template).trim()) {
    formData.append('template', String(payload.template))
  }

  return httpRequest<DirectorAssignmentDocument>(`/api/assignments/${assignmentId}/documents/`, {
    method: 'POST',
    token,
    body: formData
  })
}

export async function reviewDirectorAssignmentDocument(
  token: string,
  documentId: number | string,
  payload: {
    status: 'validated' | 'rejected'
    review_comment?: string
  }
) {
  return httpRequest<DirectorAssignmentDocument>(`/api/assignment-documents/${documentId}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export async function updateDirectorAssignmentDocument(
  token: string,
  documentId: number | string,
  payload: {
    name: string
    file?: File | null
    template?: number | string | null
  }
) {
  const formData = new FormData()
  formData.append('name', payload.name.trim())
  if (payload.template !== undefined && payload.template !== null && String(payload.template).trim()) {
    formData.append('template', String(payload.template))
  }
  if (payload.file) {
    formData.append('file', payload.file)
  }

  return httpRequest<DirectorAssignmentDocument>(`/api/assignment-documents/${documentId}/`, {
    method: 'PATCH',
    token,
    body: formData
  })
}

export async function deleteDirectorAssignmentDocument(token: string, documentId: number | string) {
  return httpRequest<void>(`/api/assignment-documents/${documentId}/`, {
    method: 'DELETE',
    token
  })
}

export async function fetchDirectorAssignmentOperationalDetail(token: string, id: number | string, options: {
  actingContext?: string | null
  schoolYear?: string
} = {}) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/assignments/${id}/operational/?${query}` : `/api/director/assignments/${id}/operational/`
  return httpRequest<DirectorAssignmentOperationalDetail>(path, {
    token,
    actingContext: options.actingContext
  })
}

export async function fetchDirectorFinalEvaluation(token: string, id: number | string, options: {
  actingContext?: string | null
  schoolYear?: string
} = {}) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/assignments/${id}/final-evaluation/?${query}` : `/api/director/assignments/${id}/final-evaluation/`
  return httpRequest<DirectorFinalEvaluation>(path, {
    token,
    actingContext: options.actingContext
  })
}

export async function validateDirectorFinalEvaluation(token: string, id: number | string, options: {
  actingContext?: string | null
  schoolYear?: string
} = {}) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/assignments/${id}/final-evaluation/validate/?${query}` : `/api/director/assignments/${id}/final-evaluation/validate/`
  return httpRequest<DirectorFinalEvaluation>(path, {
    method: 'POST',
    token,
    actingContext: options.actingContext,
    body: {}
  })
}

export async function updateDirectorAssignment(token: string, id: number | string, payload: Record<string, unknown>) {
  return httpRequest<DirectorAssignmentDetail>(`/api/assignments/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export async function completeDirectorAssignment(token: string, id: number | string) {
  return httpRequest<DirectorAssignmentDetail>(`/api/assignments/${id}/complete/`, {
    method: 'POST',
    token
  })
}

export async function closeEarlyDirectorAssignment(token: string, id: number | string, reason: string) {
  return httpRequest<DirectorAssignmentDetail>(`/api/assignments/${id}/close-early/`, {
    method: 'POST',
    token,
    body: { reason }
  })
}

export async function fetchDirectorAssignmentCompletionChecklist(token: string, id: number | string) {
  return httpRequest<DirectorAssignmentCompletionChecklist>(`/api/assignments/${id}/completion-checklist/`, {
    token
  })
}

export async function fetchDirectorStudentDetail(token: string, id: number | string, schoolYear?: string) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query ? `/api/students/${id}/?${query}` : `/api/students/${id}/`
  return httpRequest<DirectorStudentDetail>(path, {
    token,
    actingContext: 'director'
  })
}

export async function updateDirectorStudentAdministrativeData(token: string, id: number | string, payload: StudentAdministrativeUpdatePayload) {
  return httpRequest<DirectorStudentDetail>(`/api/students/${id}/`, {
    method: 'PATCH',
    token,
    actingContext: 'director',
    body: payload
  })
}

export async function fetchDirectorStudentAssignments(token: string, studentId: number | string, schoolYear?: string) {
  return fetchDirectorAssignments(token, {
    student_id: studentId,
    page_size: 100,
    school_year: schoolYear
  })
}

export async function fetchDirectorOfferApplications(token: string, offerId: number | string, params: {
  page?: number
  page_size?: number
  status?: string
  search?: string
  school_year?: string
} = {}) {
  return fetchDirectorApplications(token, {
    ...params,
    internship_offer: offerId
  })
}

export async function updateDirectorApplicationStatus(
  token: string,
  applicationId: number | string,
  status: 'shortlisted' | 'rejected'
) {
  return httpRequest<DirectorApplication>(`/api/applications/${applicationId}/`, {
    method: 'PATCH',
    token,
    body: { status }
  })
}

export async function createDirectorAssignmentFromApplication(token: string, applicationId: number | string) {
  return httpRequest<DirectorAssignment>('/api/assignments/', {
    method: 'POST',
    token,
    body: { application_id: applicationId }
  })
}

export async function createDirectorAssignmentDirect(
  token: string,
  payload: {
    internship_id: number | string
    student_id: number | string
    company_tutor?: number
    note?: string
  }
) {
  return httpRequest<DirectorAssignment>('/api/assignments/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function fetchDirectorCourses(token: string, schoolYear?: string) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query ? `/api/director-courses/me/?${query}` : '/api/director-courses/me/'
  const data = await httpRequest<DirectorCourse[] | DirectorCourse>(path, { token })
  return Array.isArray(data) ? data : []
}

export async function previewDirectorYearTransition(token: string, params: {
  source_school_year: string
  target_school_year: string
  course_id: number | string
  curricular_year: number | string
  source_class_group_id?: number | string
  class_group?: string
}) {
  const query = buildQuery(params)
  return httpRequest<DirectorYearTransitionPreview>(`/api/enrollments/transitions/?${query}`, { token })
}

export async function confirmDirectorYearTransition(token: string, payload: {
  source_school_year: string
  target_school_year: string
  course_id: number | string
  curricular_year: number | string
  source_class_group_id?: number | string
  class_group?: string
  target_class_group_id?: number | string
  previous_enrollment_ids?: number[]
  decisions?: Array<{
    enrollment_id: number
    action: 'progress' | 'retain' | 'change_class' | 'complete' | 'transfer_out' | 'do_not_enroll' | string
    target_class_group_id?: number | string
    note?: string
  }>
  transitions?: Array<{
    previous_enrollment_id: number
    action: 'progress' | 'retain' | 'change_class' | 'complete' | 'transfer_out' | 'do_not_enroll' | string
    target_class_group_id?: number | string
  }>
}) {
  return httpRequest<DirectorYearTransitionConfirmResponse>('/api/enrollments/transitions/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function fetchDirectorManageableCourses(token: string, params: {
  page?: number
  page_size?: number
  active?: string | number
}) {
  const query = buildQuery(params)
  const path = query ? `/api/courses/?${query}` : '/api/courses/'
  const data = await httpRequest<PaginatedResponse<DirectorCourse> | DirectorCourse[]>(path, { token })
  return normalizePaginated(data)
}

export async function createDirectorCourse(token: string, payload: Partial<DirectorCourse>) {
  return httpRequest<DirectorCourse>('/api/courses/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function updateDirectorCourse(token: string, id: number | string, payload: Partial<DirectorCourse>) {
  return httpRequest<DirectorCourse>(`/api/courses/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export async function deleteDirectorCourse(token: string, id: number | string) {
  return httpRequest(`/api/courses/${id}/`, {
    method: 'DELETE',
    token
  })
}

export async function fetchDirectorDailyLogs(token: string, params: {
  page?: number
  page_size?: number
  status?: string
  student?: string
  company?: string
  course?: string | number
  assignment?: string | number
  search?: string
  school_year?: string
}, options: {
  actingContext?: string | null
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/director/daily-log-entries/?${query}` : '/api/director/daily-log-entries/'
  const data = await httpRequest<PaginatedResponse<DirectorDailyLogQueueItem> | DirectorDailyLogQueueItem[]>(path, {
    token,
    actingContext: options.actingContext
  })
  return normalizePaginated(data)
}

export async function fetchAllDirectorDailyLogs(token: string, params: {
  status?: string
  student?: string
  company?: string
  course?: string | number
  assignment?: string | number
  search?: string
  school_year?: string
}, options: {
  actingContext?: string | null
} = {}) {
  const pageSize = 100
  let page = 1
  let total = 0
  const items: DirectorDailyLogQueueItem[] = []

  do {
    const response = await fetchDirectorDailyLogs(token, {
      ...params,
      page,
      page_size: pageSize
    }, options)
    items.push(...response.items)
    total = response.count
    page += 1
  } while (items.length < total)

  return items
}

export async function fetchDirectorDailyLogDetail(token: string, id: number | string, options: {
  actingContext?: string | null
  schoolYear?: string
} = {}) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/daily-log-entries/${id}/?${query}` : `/api/director/daily-log-entries/${id}/`
  return httpRequest<DirectorDailyLogDetail>(path, {
    token,
    actingContext: options.actingContext
  })
}

export async function fetchDirectorDailyLogSummary(token: string, params: {
  status?: string
  student?: string
  company?: string
  course?: string | number
  assignment?: string | number
  search?: string
  school_year?: string
} = {}, options: {
  actingContext?: string | null
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/director/daily-log-entries/summary/?${query}` : '/api/director/daily-log-entries/summary/'
  return httpRequest<DirectorDailyLogSummary>(path, {
    token,
    actingContext: options.actingContext
  })
}

export async function reviewDirectorDailyLogEntry(
  token: string,
  id: number | string,
  payload: {
    decision: 'approved' | 'needs_changes'
    director_feedback?: string
  },
  options: {
    actingContext?: string | null
    schoolYear?: string
  } = {}
) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/daily-log-entries/${id}/review/?${query}` : `/api/director/daily-log-entries/${id}/review/`
  return httpRequest<DirectorDailyLogDetail>(path, {
    method: 'POST',
    token,
    actingContext: options.actingContext,
    body: payload
  })
}

export async function bulkReviewDirectorDailyLogEntries(
  token: string,
  payload: {
    entry_ids: Array<number | string>
    decision: 'approved' | 'needs_changes'
    director_feedback?: string
  },
  options: {
    actingContext?: string | null
    schoolYear?: string
  } = {}
) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/daily-log-entries/bulk-review/?${query}` : '/api/director/daily-log-entries/bulk-review/'
  return httpRequest<{
    reviewed_count: number
    reviewed_ids: Array<number | string>
    decision: 'approved' | 'needs_changes'
  }>(path, {
    method: 'POST',
    token,
    actingContext: options.actingContext,
    body: payload
  })
}

export async function reopenDirectorDailyLogEntry(
  token: string,
  id: number | string,
  payload: {
    reason: string
    divergence_origin?: 'company_reported_absence' | 'director_correction' | 'other'
  },
  options: {
    actingContext?: string | null
    schoolYear?: string
  } = {}
) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/daily-log-entries/${id}/reopen/?${query}` : `/api/director/daily-log-entries/${id}/reopen/`
  return httpRequest<DirectorDailyLogDetail>(path, {
    method: 'POST',
    token,
    actingContext: options.actingContext,
    body: payload
  })
}

export async function fetchDirectorDailyLogEvidences(token: string, entryId: number | string, options: {
  actingContext?: string | null
  schoolYear?: string
} = {}) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/daily-log-entries/${entryId}/evidences/?${query}` : `/api/daily-log-entries/${entryId}/evidences/`
  const data = await httpRequest<DirectorDailyLogEvidence[] | DirectorDailyLogEvidence>(
    path,
    {
      token,
      actingContext: options.actingContext
    }
  )
  return Array.isArray(data) ? data : []
}

export async function fetchDirectorExpectedDayExceptions(token: string, params: {
  page?: number
  page_size?: number
  status?: string
  assignment?: string | number
  student?: string | number
  date_from?: string
  date_to?: string
  school_year?: string
}, options: {
  actingContext?: string | null
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/director/expected-day-exceptions/?${query}` : '/api/director/expected-day-exceptions/'
  const data = await httpRequest<PaginatedResponse<DirectorExpectedDayExceptionListItem> | DirectorExpectedDayExceptionListItem[]>(path, {
    token,
    actingContext: options.actingContext
  })
  return normalizePaginated(data)
}

export async function fetchAllDirectorExpectedDayExceptions(token: string, params: {
  status?: string
  assignment?: string | number
  student?: string | number
  date_from?: string
  date_to?: string
  school_year?: string
}, options: {
  actingContext?: string | null
} = {}) {
  const pageSize = 100
  let page = 1
  let total = 0
  const items: DirectorExpectedDayExceptionListItem[] = []

  do {
    const response = await fetchDirectorExpectedDayExceptions(token, {
      ...params,
      page,
      page_size: pageSize
    }, options)
    items.push(...response.items)
    total = response.count
    page += 1
  } while (items.length < total)

  return items
}

export async function reviewDirectorExpectedDayException(
  token: string,
  id: number | string,
  payload: {
    decision: 'approved' | 'rejected'
    director_decision_note?: string
  },
  options: {
    actingContext?: string | null
    schoolYear?: string
  } = {}
) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/expected-day-exceptions/${id}/review/?${query}` : `/api/director/expected-day-exceptions/${id}/review/`
  return httpRequest<DirectorExpectedDayExceptionListItem>(path, {
    method: 'POST',
    token,
    actingContext: options.actingContext,
    body: payload
  })
}

export async function fetchDirectorExpectedDayExceptionDetail(token: string, id: number | string, options: {
  actingContext?: string | null
  schoolYear?: string
} = {}) {
  const query = buildQuery({ school_year: options.schoolYear })
  const path = query ? `/api/director/expected-day-exceptions/${id}/?${query}` : `/api/director/expected-day-exceptions/${id}/`
  return httpRequest<DirectorExpectedDayExceptionListItem>(path, {
    token,
    actingContext: options.actingContext
  })
}

export async function fetchDirectorDailySummaryReports(token: string, params: {
  page?: number
  page_size?: number
  status?: string
  student?: string
  company?: string
  search?: string
}, options: {
  actingContext?: string | null
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/director/daily-summary-reports/?${query}` : '/api/director/daily-summary-reports/'
  const data = await httpRequest<PaginatedResponse<DirectorDailySummaryReportRow> | DirectorDailySummaryReportRow[]>(path, {
    token,
    actingContext: options.actingContext
  })
  return normalizePaginated(data)
}

export async function fetchDirectorDailySummaryReportDetail(token: string, id: number | string, options: {
  actingContext?: string | null
} = {}) {
  return httpRequest<DirectorDailySummaryReportRow>(`/api/director/daily-summary-reports/${id}/`, {
    token,
    actingContext: options.actingContext
  })
}

export async function reviewDirectorDailySummaryReport(
  token: string,
  id: number | string,
  payload: {
    decision: 'approved' | 'needs_changes'
    review_feedback?: string
  },
  options: {
    actingContext?: string | null
  } = {}
) {
  return httpRequest<DirectorDailySummaryReportRow>(`/api/director/daily-summary-reports/${id}/review/`, {
    method: 'POST',
    token,
    actingContext: options.actingContext,
    body: payload
  })
}

export async function fetchDirectorStudentTimesheetProgress(
  token: string,
  studentId: number | string,
  academicYear?: string
) {
  // Legacy endpoint name kept for compatibility; the underlying approved/logged
  // progress already prefers canonical daily-log data.
  const query = buildQuery({
    student_id: studentId,
    academic_year: academicYear
  })
  const path = query ? `/api/timesheets/progress/?${query}` : '/api/timesheets/progress/'
  return httpRequest<DirectorTimesheetProgress[]>(path, { token })
}

export function summarizeDirectorDailyLogError(caught: unknown, fallback = 'Não foi possível carregar os diário de estágio.') {
  if (caught instanceof HttpError) {
    if (caught.status === 403) {
      return 'Estes registos estão fora da área de responsabilidade atual.'
    }
    if (caught.status === 404) {
      return 'Registo diário não encontrado.'
    }

    const parsed = parseApiFormErrors(caught.data, fallback)
    const fieldMessages = Object.values(parsed.fieldErrors)
      .filter((value): value is string => typeof value === 'string')
      .join(' ')
    const combinedMessage = [parsed.formError, fieldMessages].filter(Boolean).join(' ').trim()
    const rawMessage = combinedMessage.toLowerCase()

    if (rawMessage.includes('only submitted entries can be reviewed')) {
      return 'Só é possível rever registos submetidos.'
    }
    if (rawMessage.includes('feedback do diretor é obrigatório')) {
      return 'Indique feedback do diretor para solicitar alterações.'
    }
    if (rawMessage.includes('fora do âmbito')) {
      return 'Este registo está fora dos seus cursos.'
    }
    if (rawMessage.includes('não encontrado')) {
      return 'Registo diário não encontrado.'
    }
    if (rawMessage.includes('já atingiu o total de horas previsto')) {
      return 'Este estágio já atingiu o total de horas previsto.'
    }
    if (rawMessage.includes('não podem exceder') && rawMessage.includes(' h')) {
      return fieldMessages || combinedMessage
    }

    if (fieldMessages) return fieldMessages
    if (combinedMessage && combinedMessage !== fallback) return combinedMessage
  }

  return summarizeSuperDirectorError(caught, fallback)
}

export function summarizeDirectorDailySummaryReportError(caught: unknown, fallback = 'Não foi possível carregar o mapa final dos sumários.') {
  if (caught instanceof HttpError) {
    const payload = getHttpErrorPayload(caught)
    if (caught.status === 403) return 'Este mapa final está fora da área de responsabilidade atual.'
    if (caught.status === 404) return 'Mapa final não encontrado.'

    const detail = typeof payload.detail === 'string' ? payload.detail : ''
    const fieldMessages = Object.values(payload.error?.fields || {})
      .flatMap((value) => Array.isArray(value) ? value : [value])
      .filter((value): value is string => typeof value === 'string')
      .join(' ')
    if (fieldMessages) return fieldMessages
    if (detail) return detail
  }
  return summarizeSuperDirectorError(caught, fallback)
}

export function summarizeDirectorExpectedDayExceptionError(caught: unknown, fallback = 'Não foi possível rever a justificação.') {
  if (caught instanceof HttpError) {
    const message = parseApiFormErrors(caught.data, fallback).formError.trim()
    const normalized = message.toLowerCase()

    if (normalized.includes('só é possível rever exceções pendentes')) {
      return 'Só é possível rever justificações pendentes.'
    }
    if (normalized.includes('fora do âmbito')) {
      return 'Esta justificação está fora da área de responsabilidade atual.'
    }
    if (message) return message
  }

  return summarizeSuperDirectorError(caught, fallback)
}

export function summarizeDirectorFinalEvaluationError(caught: unknown, fallback = 'Não foi possível carregar a avaliação final.') {
  if (caught instanceof HttpError) {
    if (caught.status === 403) return 'Esta avaliação final está fora da área de responsabilidade atual.'
    if (caught.status === 404) return 'Avaliação final não encontrada.'

    const parsed = parseApiFormErrors(caught.data, fallback)
    const fieldMessages = Object.values(parsed.fieldErrors)
      .filter((value): value is string => typeof value === 'string')
      .join(' ')
      .trim()
    const combinedMessage = [parsed.formError, fieldMessages].filter(Boolean).join(' ').trim()
    const normalized = combinedMessage.toLowerCase()

    if (normalized.includes('submitted_by_company')) {
      return 'Só é possível validar avaliações já submetidas pela empresa.'
    }
    if (normalized.includes('draft')) {
      return 'A avaliação final ainda não foi submetida pela empresa.'
    }
    if (normalized.includes('finalized')) {
      return 'A avaliação final já se encontra validada.'
    }
    if (normalized.includes('completed')) {
      return 'A avaliação final só está disponível para estágios concluídos.'
    }

    if (fieldMessages) return fieldMessages
    if (combinedMessage && combinedMessage !== fallback) return combinedMessage
  }

  return summarizeSuperDirectorError(caught, fallback)
}

export function directorAssignmentDocumentStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'uploaded') return 'Carregado'
  if (normalized === 'validated') return 'Validado'
  if (normalized === 'rejected') return 'Rejeitado'
  return 'Sem estado'
}

export function directorAssignmentDocumentStatusColor(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'validated') return 'success'
  if (normalized === 'rejected') return 'error'
  return 'warning'
}

export function directorAssignmentDocumentReviewSummary(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'validated') return 'Documento revisto e validado. Está bloqueado para novas alterações neste sprint.'
  if (normalized === 'rejected') return 'Documento revisto e rejeitado. Está bloqueado para novas alterações neste sprint.'
  return 'Documento carregado e pendente de revisão.'
}

export function summarizeDirectorAssignmentDocumentError(caught: unknown, fallback = 'Não foi possível atualizar os documentos.') {
  if (caught instanceof HttpError) {
    if (caught.status === 403) {
      return 'Este documento está fora da área de responsabilidade atual.'
    }
    if (caught.status === 404) {
      return 'Documento não encontrado.'
    }

    const parsed = parseApiFormErrors(caught.data, fallback)
    const fieldMessages = Object.values(parsed.fieldErrors)
      .filter((value): value is string => typeof value === 'string')
      .join(' ')
      .trim()
    const combined = [parsed.formError, fieldMessages].filter(Boolean).join(' ').trim()
    const normalized = combined.toLowerCase()

    if (normalized.includes('only directors can upload assignment documents')) {
      return 'Só a direção de curso pode carregar documentos neste sprint.'
    }
    if (normalized.includes('reviewed documents cannot be edited')) {
      return 'Os documentos já revistos estão bloqueados para edição.'
    }
    if (normalized.includes('invalid status transition')) {
      return 'Só é possível validar ou rejeitar documentos ainda carregados.'
    }

    if (fieldMessages) return fieldMessages
    if (combined && combined !== fallback) return combined
  }

  return summarizeSuperDirectorError(caught, fallback)
}

export async function fetchDirectorInvites(token: string, params: {
  page?: number
  page_size?: number
  target_role?: string
  status?: string
  batch_id?: string
  search?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/invites/?${query}` : '/api/invites/'
  const data = await httpRequest<PaginatedResponse<DirectorInvite> | DirectorInvite[]>(path, { token })
  return normalizePaginated(data)
}

export async function createDirectorInvite(token: string, payload: Record<string, unknown>) {
  return httpRequest<DirectorInvite>('/api/invites/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function resendDirectorInvite(token: string, id: number | string) {
  return httpRequest<DirectorInvite>(`/api/invites/${id}/resend/`, {
    method: 'POST',
    token
  })
}

export async function revokeDirectorInvite(token: string, id: number | string) {
  return httpRequest<DirectorInvite>(`/api/invites/${id}/revoke/`, {
    method: 'POST',
    token
  })
}

export async function deleteDirectorInvite(token: string, id: number | string) {
  return httpRequest<void>(`/api/invites/${id}/`, {
    method: 'DELETE',
    token
  })
}

export function directorFinalEvaluationStatusLabel(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'submitted_by_company') return 'Avaliação submetida'
  if (normalized === 'reviewed_by_director') return 'Avaliação revista'
  if (normalized === 'finalized') return 'Avaliação finalizada'
  return '—'
}

export function directorCompletionChecklistStatusLabel(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'ok') return 'OK'
  if (normalized === 'pending') return 'Pendente'
  if (normalized === 'warning') return 'Atenção'
  if (normalized === 'not_applicable') return 'Não aplicável'
  return '—'
}

export function directorCompletionChecklistStatusColor(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'ok') return 'success'
  if (normalized === 'pending') return 'warning'
  if (normalized === 'warning') return 'error'
  return 'neutral'
}
