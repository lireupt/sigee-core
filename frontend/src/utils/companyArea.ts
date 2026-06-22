import { httpRequest } from '../lib/http'
import { getCachedRequest } from './requestCache'

const COMPANY_STATUS_TTL_MS = 10_000

export type CompanyStatusPayload = {
  status?: string
  activation_status?: string
  active_in_active_school_year?: boolean
  active_school_year_code?: string
  active_in_active_school_year_activated_at?: string | null
  profile_completed?: boolean
  validation_ready?: boolean
  missing_fields?: string[]
  authorized_course_count?: number
  has_authorized_courses_in_active_school_year?: boolean
  can_submit_offers?: boolean
  rejection_reason?: string
  onboarding_submitted_at?: string | null
  onboarding_submission_notified?: boolean
}

export type CompanyProfilePayload = {
  logo_url?: string
  vat_number?: string
  legal_name?: string
  trade_name?: string
  company_email?: string
  phone?: string
  mobile?: string
  website?: string
  address_line?: string
  postal_code?: string
  city?: string
  contact_name?: string
  contact_role?: string
  contact_email?: string
  contact_mobile?: string
  description?: string
  requested_areas?: string
  requested_courses?: Array<{ id: number | string, name: string, code?: string }>
  courses?: Array<{ id: number | string, name: string }>
}

export type CompanyProfileForm = {
  vat_number: string
  legal_name: string
  trade_name: string
  company_email: string
  phone: string
  mobile: string
  website: string
  address_line: string
  postal_code: string
  city: string
  contact_name: string
  contact_role: string
  contact_email: string
  contact_mobile: string
  description: string
  requested_course_ids: number[]
  requested_areas: string
}

type PaginatedResponse<T> = {
  count?: number
  results?: T[]
}

type PlanningReadiness = {
  status?: 'final_pending' | 'validated' | 'ready_for_daily_log' | string
  final_planning_complete?: boolean
  has_accepted_assignment?: boolean
  ready_for_daily_log?: boolean
  reasons?: string[]
}

export type CompanyPlanningDay = {
  weekday: string
  expected_hours?: number
  is_active?: boolean
}

export type CompanyProposal = {
  id: number | string
  company?: string
  company_name?: string
  company_legal_name?: string
  title?: string
  description?: string
  location?: string
  slots?: number | null
  total_vagas?: number | null
  vagas_ocupadas?: number | null
  vagas_disponiveis?: number | null
  status?: string
  rejection_reason?: string | null
  school_year_code?: string
  course?: number | string
  course_name?: string
  required_skills?: string
  suggested_start_date?: string | null
  suggested_end_date?: string | null
  suggested_time_start?: string | null
  suggested_time_end?: string | null
  suggested_break_minutes?: number | null
  suggested_total_minutes?: number | null
  suggested_notes?: string
  suggested_days?: CompanyPlanningDay[]
  suggested_weekdays?: string[]
  final_start_date?: string | null
  final_end_date?: string | null
  final_time_start?: string | null
  final_time_end?: string | null
  final_break_minutes?: number | null
  final_total_minutes?: number | null
  final_days?: CompanyPlanningDay[]
  final_weekdays?: string[]
  planned_start_date?: string | null
  required_total_minutes?: number | null
  finalized_at?: string | null
  planning_readiness?: PlanningReadiness
  created_by?: number | string | null
  created_by_name?: string
  created_by_email?: string
  created_by_role?: string
  created_by_me?: boolean
  created_on_behalf_of_company?: boolean
  created_by_context?: string
  source?: 'company_created' | 'company_tutor_created' | 'director_created' | 'super_director_created' | string
  can_edit?: boolean
  can_submit?: boolean
  created_at?: string
  updated_at?: string
}

export type CompanyProposalOrigin = 'all' | 'company' | 'tutor'

export type CompanyInternshipListItem = {
  id: number | string
  student_name?: string
  student_email?: string
  student_number?: string
  course_name?: string
  class_group?: string
  curricular_year?: number | string | null
  school_year?: string
  status?: string
  interruption_requested_at?: string | null
  interruption_reason?: string | null
  interruption_decided_at?: string | null
  interruption_decision_note?: string | null
  internship_id?: number | string
  internship_title?: string
  internship_status?: string
  internship_start_date?: string | null
  internship_end_date?: string | null
  daily_summary_report?: {
    id?: number | string
    status?: string
    submitted_at?: string | null
    reviewed_at?: string | null
    generated_pdf_at?: string | null
    source_entry_count?: number
    source_approved_hours?: number
    pdf_url?: string
  } | null
  company_tutor_id?: number | null
  company_tutor_name?: string
  company_tutor_email?: string
  assignment_operational_state?: string
  company_uses_tutors?: boolean
  company_location_id?: number | null
  company_location_name?: string
}

export type CompanyInternshipDetail = {
  id: number | string
  assignment_status?: string
  school_year?: string
  proposed_at?: string | null
  responded_at?: string | null
  interruption_requested_at?: string | null
  interruption_reason?: string | null
  interruption_decided_at?: string | null
  interruption_decision_note?: string | null
  internship?: CompanyProposal & {
    company_name?: string
    company_legal_name?: string
  }
  student_profile?: {
    id?: number | string | null
    full_name?: string
    email?: string
    student_number?: string
    class_group?: string
    curricular_year?: number | string | null
  } | null
  planning_summary?: {
    title?: string
    role?: string
    start_date?: string | null
    end_date?: string | null
    final_time_start?: string | null
    final_time_end?: string | null
    final_break_minutes?: number | null
    final_total_minutes?: number | null
    required_total_minutes?: number | null
    required_total_hours?: number | null
    final_days?: CompanyPlanningDay[]
    planning_readiness?: PlanningReadiness
    expected_days_count?: number
  } | null
  daily_log_summary?: {
    status?: string
    total_required_hours?: number
    approved_hours?: number
    submitted_hours?: number
    pending_hours?: number
    remaining_hours?: number
    execution_percentage?: number
    expected_days_count?: number
    submitted_expected_days_count?: number
    approved_expected_days_count?: number
    missing_expected_days_count?: number
  } | null
  daily_log_entries?: Array<{
    id: number | string
    entry_date?: string
    hours?: number
    status?: string
    activities_summary?: string
    observations_by_student?: string
    director_feedback?: string
    has_director_feedback?: boolean
    submitted_at?: string | null
    reviewed_at?: string | null
    reviewed_by?: {
      id?: number | string
      full_name?: string
    } | null
    reviewed_by_role?: string | null
    validation_type?: string | null
    attendance_status?: 'pending' | 'present' | 'absent' | string
    attendance_confirmed_at?: string | null
    attendance_confirmed_by?: {
      id?: number | string
      full_name?: string
      role?: string
    } | null
    attendance_note?: string
    updated_at?: string | null
    evidence_count?: number
  }>
  daily_summary_report?: CompanyInternshipListItem['daily_summary_report']
  final_evaluation_summary?: {
    status?: string
    final_grade?: string | number | null
    company_submitted_at?: string | null
    finalized_at?: string | null
  } | null
  company_tutor_id?: number | null
  company_tutor_name?: string
  company_tutor_email?: string
  assignment_operational_state?: string
  company_uses_tutors?: boolean
  permissions?: {
    can_view_daily_logs?: boolean
    can_validate_daily_logs?: boolean
    can_validate_attendance?: boolean
    can_review_daily_summary_report?: boolean
    can_review_pedagogical_summary?: boolean
    operational_validator_role?: string
  }
  operational_responsibility_history?: CompanyOperationalResponsibilityHistory[]
  company_location_id?: number | null
  company_location_name?: string
}

export type CompanyOperationalResponsibilityHistory = {
  id: string
  previous_company_tutor?: number | null
  previous_company_tutor_name?: string
  previous_company_tutor_email?: string
  new_company_tutor?: number | null
  new_company_tutor_name?: string
  new_company_tutor_email?: string
  previous_actor_role?: string
  new_actor_role?: string
  changed_by?: number | null
  changed_by_name?: string
  changed_by_email?: string
  reason?: string
  note?: string
  effective_at?: string
  created_at?: string
}

export type CompanyTutorSummary = {
  id: number
  user_id?: number | null
  name?: string
  email?: string
  phone?: string
  position?: string
  is_active?: boolean
  default_location?: number | null
  default_location_name?: string
  assigned_assignments_count?: number
  active_assignments_count?: number
  invited_by_role?: string
  invited_by_name?: string
  created_at?: string
  updated_at?: string
}

export type CompanyLocationSummary = {
  id: number
  name: string
  address_line?: string
  postal_code?: string
  city?: string
  phone?: string
  email?: string
  is_active?: boolean
  tutors_count?: number
  assignments_count?: number
  created_at?: string
  updated_at?: string
}

export type CompanyLocationPayload = {
  name: string
  address_line?: string
  postal_code?: string
  city?: string
  phone?: string
  email?: string
}

export type CompanyTutorUpdatePayload = {
  first_name?: string
  last_name?: string
  phone?: string
  position?: string
  default_location?: number | null
}

export type CompanySettingsPayload = {
  uses_tutors: boolean
}

export async function fetchCompanyTutorsList(token: string | null) {
  const data = await httpRequest<{ results?: CompanyTutorSummary[] } | CompanyTutorSummary[]>(
    '/api/company/tutors/',
    { token }
  )
  return Array.isArray(data) ? data : data.results ?? []
}

export async function fetchCompanyLocationsList(token: string | null) {
  const data = await httpRequest<{ results?: CompanyLocationSummary[] } | CompanyLocationSummary[]>(
    '/api/company/locations/',
    { token }
  )
  return Array.isArray(data) ? data : data.results ?? []
}

export function createCompanyLocation(payload: CompanyLocationPayload, token: string | null) {
  return httpRequest<CompanyLocationSummary>('/api/company/locations/', {
    method: 'POST',
    token,
    body: payload
  })
}

export function updateCompanyLocation(id: number, payload: Partial<CompanyLocationPayload>, token: string | null) {
  return httpRequest<CompanyLocationSummary>(`/api/company/locations/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export function deactivateCompanyLocation(id: number, token: string | null) {
  return httpRequest<CompanyLocationSummary>(`/api/company/locations/${id}/deactivate/`, {
    method: 'POST',
    token,
    body: {}
  })
}

export function activateCompanyLocation(id: number, token: string | null) {
  return httpRequest<CompanyLocationSummary>(`/api/company/locations/${id}/activate/`, {
    method: 'POST',
    token,
    body: {}
  })
}

export function updateCompanyTutor(id: number, payload: CompanyTutorUpdatePayload, token: string | null) {
  return httpRequest<CompanyTutorSummary>(`/api/company/tutors/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export function deactivateCompanyTutor(id: number, token: string | null) {
  return httpRequest<CompanyTutorSummary>(`/api/company/tutors/${id}/deactivate/`, {
    method: 'POST',
    token,
    body: {}
  })
}

export function activateCompanyTutor(id: number, token: string | null) {
  return httpRequest<CompanyTutorSummary>(`/api/company/tutors/${id}/activate/`, {
    method: 'POST',
    token,
    body: {}
  })
}

export function fetchCompanySettings(token: string | null) {
  return httpRequest<CompanySettingsPayload>('/api/company/settings/current/', { token })
}

export function updateCompanySettings(payload: CompanySettingsPayload, token: string | null) {
  return httpRequest<CompanySettingsPayload>('/api/company/settings/current/', {
    method: 'PATCH',
    token,
    body: payload
  })
}

export function assignAssignmentTutor(
  id: string,
  tutorId: number,
  token: string | null,
  payload: { reason?: string, note?: string } = {}
) {
  return httpRequest<CompanyInternshipDetail>(
    `/api/company/internships/${id}/assign-tutor/`,
    { method: 'POST', token, body: { company_tutor: tutorId, ...payload } }
  )
}

export function removeAssignmentTutor(
  id: string,
  token: string | null,
  payload: { reason: string, note?: string }
) {
  return httpRequest<CompanyInternshipDetail>(
    `/api/company/internships/${id}/remove-tutor/`,
    { method: 'POST', token, body: payload }
  )
}

export function assignAssignmentLocation(id: string, locationId: number, token: string | null) {
  return httpRequest<CompanyInternshipDetail>(
    `/api/company/internships/${id}/assign-location/`,
    { method: 'POST', token, body: { company_location: locationId } }
  )
}

export function removeAssignmentLocation(id: string, token: string | null) {
  return httpRequest<CompanyInternshipDetail>(
    `/api/company/internships/${id}/remove-location/`,
    { method: 'POST', token, body: {} }
  )
}

export type CompanyTutorInvite = {
  id: string
  email: string
  first_name?: string
  last_name?: string
  phone?: string
  position?: string
  default_location?: number | null
  default_location_name?: string
  status: string
  target_role?: string
  invited_by_role?: string
  invited_by_name?: string
  company_id?: number
  company_name?: string
  created_at?: string
  sent_at?: string | null
  accepted_at?: string | null
  expires_at?: string | null
  resend_count?: number
  meta?: Record<string, unknown> & {
    default_location_id?: number | null
    first_name?: string
    last_name?: string
    phone?: string
    position?: string
    invited_by_role?: string
    invited_by_name?: string
  }
}

export function invitedByLabel(invite: { invited_by_role?: string, invited_by_name?: string }) {
  const role = (invite.invited_by_role || '').toLowerCase()
  const name = (invite.invited_by_name || '').trim()
  if (role === 'company_director' || role === 'director') {
    return name ? `Diretor de Curso — ${name}` : 'Diretor de Curso'
  }
  if (role === 'super_director') {
    return name ? `Super Diretor — ${name}` : 'Super Diretor'
  }
  return name || 'Empresa'
}

export function tutorInviteStatusLabel(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'pending') return 'Pendente'
  if (normalized === 'accepted') return 'Aceite'
  if (normalized === 'expired') return 'Expirado'
  if (normalized === 'revoked') return 'Revogado'
  return '—'
}

export function tutorInviteStatusColor(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'pending') return 'warning'
  if (normalized === 'accepted') return 'success'
  if (normalized === 'expired') return 'neutral'
  if (normalized === 'revoked') return 'error'
  return 'neutral'
}

export async function fetchCompanyTutorInvites(token: string | null) {
  const data = await httpRequest<{ results?: CompanyTutorInvite[] } | CompanyTutorInvite[]>(
    '/api/company/tutor-invites/',
    { token }
  )
  return Array.isArray(data) ? data : data.results ?? []
}

export type CompanyTutorInvitePayload = {
  email: string
  first_name: string
  last_name: string
  phone: string
  position: string
  default_location?: number
}

export function createCompanyTutorInvite(payload: CompanyTutorInvitePayload, token: string | null) {
  return httpRequest<CompanyTutorInvite>(
    '/api/company/tutor-invites/',
    { method: 'POST', token, body: payload }
  )
}

export function resendCompanyTutorInvite(id: string, token: string | null) {
  return httpRequest<CompanyTutorInvite>(
    `/api/company/tutor-invites/${id}/resend/`,
    { method: 'POST', token, body: {} }
  )
}

export function revokeCompanyTutorInvite(id: string, token: string | null) {
  return httpRequest<CompanyTutorInvite>(
    `/api/company/tutor-invites/${id}/revoke/`,
    { method: 'POST', token, body: {} }
  )
}

export function acceptTutorInvite(payload: {
  token: string
  password: string
  password_confirm?: string
  first_name?: string
  last_name?: string
}) {
  return httpRequest<{ detail: string; email: string }>(
    '/api/tutor-invites/accept/',
    { method: 'POST', body: payload }
  )
}

export type TutorInviteAcceptInfo = {
  email: string
  company_name?: string
  first_name?: string
  last_name?: string
  first_name_locked?: boolean
  last_name_locked?: boolean
  phone?: string
  position?: string
  default_location?: number | null
  default_location_name?: string
}

export function fetchTutorInviteAcceptInfo(token: string) {
  return httpRequest<TutorInviteAcceptInfo>(
    `/api/tutor-invites/accept/?token=${encodeURIComponent(token)}`
  )
}

export type CompanyDailyLogHistoryEntry = NonNullable<CompanyInternshipDetail['daily_log_entries']>[number]

export type CompanyFinalEvaluation = {
  id: string
  assignment?: string | number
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

export type CompanyFinalEvaluationPayload = {
  tutor_name: string
  tutor_phone?: string
  orientador_name: string
  attendance_punctuality: number
  interpersonal_relationship: number
  integration_company_culture: number
  initiative: number
  technical_domain: number
  rigor_quality: number
  safety_rules: number
  technical_competences: number
  report: number
  observations?: string
}

export type CompanyProposalWritePayload = {
  course: number | string
  title: string
  description: string
  location: string
  slots: number
  required_skills?: string
  suggested_time_start: string
  suggested_time_end: string
  suggested_break_minutes: number
  suggested_total_minutes?: number
  suggested_notes?: string
  suggested_days: CompanyPlanningDay[]
}

export type SchoolManagedAssignmentPayload = {
  course: number | string
  student_id?: number | string | null
  title: string
  description: string
  location?: string
  company_location?: number | string | null
  slots: number
  final_start_date: string
  final_end_date: string
  final_weekdays: string[]
  final_time_start: string
  final_time_end: string
  final_break_minutes: number
  required_total_minutes?: number | null
  final_days: CompanyPlanningDay[]
  note?: string
}

export type SchoolInternshipAssignStudentPayload = {
  student_id: number | string
  company_location?: number | string | null
  note?: string
}

export type SchoolManagedAssignmentResponse<TInternship = unknown, TAssignment = unknown> = {
  internship: TInternship
  assignment: TAssignment | null
}

export function createCompanyProfileForm(
  overrides: Partial<CompanyProfileForm> = {}
): CompanyProfileForm {
  return {
    vat_number: '',
    legal_name: '',
    trade_name: '',
    company_email: '',
    phone: '',
    mobile: '',
    website: '',
    address_line: '',
    postal_code: '',
    city: '',
    contact_name: '',
    contact_role: '',
    contact_email: '',
    contact_mobile: '',
    description: '',
    requested_course_ids: [],
    requested_areas: '',
    ...overrides
  }
}

export function normalizeCompanyProfileForm(payload: CompanyProfilePayload = {}) {
  return createCompanyProfileForm({
    vat_number: payload.vat_number || '',
    legal_name: payload.legal_name || '',
    trade_name: payload.trade_name || '',
    company_email: payload.company_email || '',
    phone: payload.phone || '',
    mobile: payload.mobile || '',
    website: payload.website || '',
    address_line: payload.address_line || '',
    postal_code: payload.postal_code || '',
    city: payload.city || '',
    contact_name: payload.contact_name || '',
    contact_role: payload.contact_role || '',
    contact_email: payload.contact_email || '',
    contact_mobile: payload.contact_mobile || '',
    description: payload.description || '',
    requested_course_ids: Array.isArray(payload.requested_courses)
      ? payload.requested_courses
        .map(course => Number(course.id))
        .filter(value => Number.isInteger(value))
      : [],
    requested_areas: payload.requested_areas || ''
  })
}

export async function fetchCompanyStatus(token: string) {
  return getCachedRequest(
    `company-status:${token}`,
    () => httpRequest<CompanyStatusPayload>('/api/companies/me/status/', { token }),
    COMPANY_STATUS_TTL_MS
  )
}

export async function fetchCompanyProfile(token: string, schoolYear?: string) {
  const suffix = schoolYear ? `?school_year=${encodeURIComponent(schoolYear)}` : ''
  return httpRequest<CompanyProfilePayload>(`/api/companies/me/${suffix}`, { token })
}

export async function fetchCompanyInternships(token: string, params: {
  page?: number
  page_size?: number
  school_year?: string
} = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    query.set(key, String(value))
  }
  const path = query.toString() ? `/api/company/internships/?${query.toString()}` : '/api/company/internships/'
  const data = await httpRequest<PaginatedResponse<CompanyInternshipListItem> | CompanyInternshipListItem[]>(path, { token })
  if (Array.isArray(data)) {
    return { items: data, count: data.length }
  }
  return {
    items: Array.isArray(data.results) ? data.results : [],
    count: Number.isFinite(data.count) ? Number(data.count) : 0
  }
}

export async function requestCompanyInternshipInterruption(
  token: string,
  id: string | number,
  payload: { reason: string }
) {
  return httpRequest(`/api/company/internships/${id}/request-interruption/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export async function fetchCompanyInternshipDetail(token: string, id: string | number) {
  return httpRequest<CompanyInternshipDetail>(`/api/company/internships/${id}/`, { token })
}

export async function fetchCompanyFinalEvaluation(token: string, id: string | number) {
  return httpRequest<CompanyFinalEvaluation>(`/api/company/internships/${id}/final-evaluation/`, { token })
}

export async function saveCompanyFinalEvaluation(
  token: string,
  id: string | number,
  payload: CompanyFinalEvaluationPayload
) {
  return httpRequest<CompanyFinalEvaluation>(`/api/company/internships/${id}/final-evaluation/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export async function submitCompanyFinalEvaluation(token: string, id: string | number) {
  return httpRequest<CompanyFinalEvaluation>(`/api/company/internships/${id}/final-evaluation/submit/`, {
    method: 'POST',
    token,
    body: {}
  })
}

export async function fetchCompanyInternshipDailyLogEntries(token: string, id: string | number, params: {
  page?: number
  page_size?: number
  status?: string
  search?: string
} = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    query.set(key, String(value))
  }
  const path = query.toString()
    ? `/api/company/internships/${id}/daily-log-entries/?${query.toString()}`
    : `/api/company/internships/${id}/daily-log-entries/`
  const data = await httpRequest<PaginatedResponse<CompanyDailyLogHistoryEntry> | CompanyDailyLogHistoryEntry[]>(path, { token })
  return Array.isArray(data)
    ? { items: data, count: data.length }
    : {
        items: Array.isArray(data.results) ? data.results : [],
        count: Number.isFinite(data.count) ? Number(data.count) : 0
      }
}

export async function reviewCompanyInternshipDailyLogEntry(
  token: string,
  assignmentId: string | number,
  entryId: string | number,
  payload: { decision: 'approved' | 'needs_changes', director_feedback?: string }
) {
  return httpRequest<CompanyDailyLogHistoryEntry>(
    `/api/company/internships/${assignmentId}/daily-log-entries/${entryId}/review/`,
    {
      method: 'POST',
      token,
      body: payload
    }
  )
}

export async function confirmCompanyInternshipDailyLogAttendance(
  token: string,
  assignmentId: string | number,
  entryId: string | number,
  payload: { attendance: 'present' | 'absent', note?: string }
) {
  return httpRequest<CompanyDailyLogHistoryEntry>(
    `/api/company/internships/${assignmentId}/daily-log-entries/${entryId}/confirm-attendance/`,
    {
      method: 'POST',
      token,
      body: payload
    }
  )
}

export async function fetchCompanyProposals(token: string, params: {
  page?: number
  page_size?: number
  status?: string
  origin?: CompanyProposalOrigin
  search?: string
  archived?: string | number
} = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    query.set(key, String(value))
  }
  const path = query.toString() ? `/api/internships/?${query.toString()}` : '/api/internships/'
  const data = await httpRequest<PaginatedResponse<CompanyProposal> | CompanyProposal[]>(path, { token })
  return Array.isArray(data)
    ? { items: data, count: data.length }
    : {
        items: Array.isArray(data.results) ? data.results : [],
        count: Number.isFinite(data.count) ? Number(data.count) : 0
      }
}

export async function fetchCompanyProposalDetail(token: string, id: string | number) {
  return httpRequest<CompanyProposal>(`/api/internships/${id}/`, { token })
}

export async function createCompanyProposal(token: string, payload: CompanyProposalWritePayload) {
  return httpRequest<CompanyProposal>('/api/internships/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function updateCompanyProposal(token: string, id: string | number, payload: Partial<CompanyProposalWritePayload>) {
  return httpRequest<CompanyProposal>(`/api/internships/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export async function submitCompanyProposal(token: string, id: string | number) {
  return httpRequest<CompanyProposal>(`/api/internships/${id}/submit/`, {
    method: 'POST',
    token
  })
}

export function mapCompanyFieldErrors(data: unknown) {
  if (typeof data !== 'object' || data === null) {
    return {} as Record<string, string>
  }

  const fieldErrors: Record<string, string> = {}

  for (const [key, value] of Object.entries(data as Record<string, unknown>)) {
    const message = Array.isArray(value)
      ? value.filter(item => typeof item === 'string').join(' ')
      : typeof value === 'string'
        ? value
        : ''

    if (!message) {
      continue
    }

    fieldErrors[key === 'nif' ? 'vat_number' : key] = message
  }

  return fieldErrors
}

export function summarizeCompanyResponseError(data: unknown, fallback: string) {
  if (typeof data !== 'object' || data === null) {
    return fallback
  }

  const record = data as Record<string, unknown>
  const wrappedError = typeof record.error === 'object' && record.error !== null
    ? record.error as Record<string, unknown>
    : null
  const wrappedDetail = wrappedError && typeof wrappedError.detail === 'string' ? wrappedError.detail : ''
  if (wrappedDetail) {
    return wrappedDetail
  }

  const detail = typeof record.detail === 'string' ? record.detail : ''
  if (detail) {
    return detail
  }

  if (wrappedError) {
    const wrappedFieldMessage = Object.values(mapCompanyFieldErrors(wrappedError.fields)).find(Boolean)
    if (wrappedFieldMessage) {
      return wrappedFieldMessage
    }
  }

  const nonFieldErrors = Array.isArray(record.non_field_errors)
    ? record.non_field_errors.filter(item => typeof item === 'string').join(' ')
    : ''

  if (nonFieldErrors) {
    return nonFieldErrors
  }

  return Object.values(mapCompanyFieldErrors(record)).find(Boolean) || fallback
}

export function companyStatusLabel(status: string | null | undefined) {
  if (!status) return 'Sem perfil'
  if (status === 'pending_review') return 'Conta pendente de validação'
  if (status === 'approved') return 'Conta aprovada'
  if (status === 'rejected') return 'Conta rejeitada'
  return status
}

export function companyActivationLabel(status: string | null | undefined) {
  if (!status) return 'Por ativar no ano letivo ativo'
  if (status === 'active') return 'Ativa no ano letivo ativo'
  if (status === 'onboarding_required') return 'Por ativar no ano letivo ativo'
  return status
}

export function companyProposalStatusLabel(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'submitted') return 'Submetida'
  if (normalized === 'approved') return 'Aprovada'
  if (normalized === 'rejected') return 'Rejeitada'
  if (normalized === 'active') return 'Ativa'
  if (normalized === 'completed') return 'Concluída'
  return '—'
}

export function companyAssignmentStatusLabel(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'proposed') return 'Proposta enviada'
  if (normalized === 'accepted') return 'Em curso'
  if (normalized === 'interruption_requested') return 'Interrupção pendente'
  if (normalized === 'interrupted') return 'Interrompido'
  if (normalized === 'completed') return 'Concluído'
  if (normalized === 'declined') return 'Recusado'
  if (normalized === 'cancelled') return 'Cancelado'
  return '—'
}

export function assignmentOperationalStateLabel(state: string | null | undefined) {
  const normalized = (state || '').trim().toLowerCase()
  if (normalized === 'institutional_company') return 'Responsabilidade da empresa'
  if (normalized === 'assigned_to_tutor') return 'Tutor atribuído'
  if (normalized === 'needs_reassignment') return 'Sem tutor atribuído'
  if (normalized === 'orphaned') return 'Inconsistência'
  return 'Responsabilidade da empresa'
}

export function assignmentOperationalStateColor(state: string | null | undefined) {
  const normalized = (state || '').trim().toLowerCase()
  if (normalized === 'assigned_to_tutor') return 'success'
  if (normalized === 'needs_reassignment') return 'warning'
  if (normalized === 'orphaned') return 'error'
  return 'info'
}

export function assignmentOperationalStateDescription(state: string | null | undefined) {
  const normalized = (state || '').trim().toLowerCase()
  if (normalized === 'assigned_to_tutor') return 'Existe um tutor atual para este estágio.'
  if (normalized === 'needs_reassignment') return 'A empresa mantém a responsabilidade institucional, mas deve atribuir um tutor.'
  if (normalized === 'orphaned') return 'Existe uma inconsistência no estágio que deve ser revista pela escola.'
  return 'A empresa acompanha diretamente este estágio.'
}

export function companyDailyLogStatusLabel(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'submitted') return 'Submetido'
  if (normalized === 'approved') return 'Aprovado'
  if (normalized === 'needs_changes') return 'Com pedido de alterações'
  if (normalized === 'reopened') return 'Reaberto'
  if (normalized === 'active') return 'Ativo'
  if (normalized === 'completed') return 'Completo'
  if (normalized === 'closed') return 'Fechado'
  return '—'
}

export function companyFinalEvaluationStatusLabel(status: string | null | undefined) {
  const normalized = (status || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'submitted_by_company') return 'Avaliação submetida'
  if (normalized === 'reviewed_by_director') return 'Avaliação revista'
  if (normalized === 'finalized') return 'Avaliação finalizada'
  return '—'
}

export function planningStatusLabel(value?: string | null) {
  const normalized = (value || '').trim().toLowerCase()
  if (normalized === 'final_pending') return 'Planeamento final por fechar'
  if (normalized === 'validated') return 'Planeamento validado'
  if (normalized === 'ready_for_daily_log') return 'Pronto para diário'
  return 'Planeamento final por fechar'
}

export function planningStatusColor(value?: string | null) {
  const normalized = (value || '').trim().toLowerCase()
  if (normalized === 'ready_for_daily_log') return 'success'
  if (normalized === 'validated') return 'primary'
  return 'warning'
}

export function companyFieldLabel(field: string) {
  const labels: Record<string, string> = {
    vat_number: 'NIF',
    legal_name: 'Nome legal da empresa',
    company_email: 'Email institucional',
    contact_name: 'Nome do responsável',
    contact_email: 'Email do responsável',
    address_line: 'Morada',
    city: 'Localidade',
    phone: 'Telefone',
    mobile: 'Telemóvel',
    contact_mobile: 'Telemóvel do responsável',
    requested_course_ids: 'Cursos preferidos',
    requested_areas: 'Áreas de interesse'
  }

  return labels[field] || field
}

export function normalizeCompanyStatus(value: string | null | undefined) {
  return (value || '').trim().toLowerCase().replace(/\s+/g, '_')
}
