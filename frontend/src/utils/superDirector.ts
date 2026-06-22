import { httpDownload, httpRequest, HttpError } from '../lib/http'
import { extractApiErrorMessage } from '../lib/apiError'
import { getCachedRequest, invalidateRequestCache } from './requestCache'
import type {
  CompanyProposal,
  CompanyProposalWritePayload,
  SchoolInternshipAssignStudentPayload,
  SchoolManagedAssignmentPayload,
  SchoolManagedAssignmentResponse
} from './companyArea'
import type { SchoolYear } from './platformAdmin'
import type { DirectorOffer } from './director'
import { cleanStudentDisplayName } from './studentNames'

const DEFAULT_API_BASE_URL = 'http://localhost:8000'
const AVAILABLE_SCHOOL_YEARS_TTL_MS = 15_000
const SUPER_DIRECTOR_COURSES_TTL_MS = 15_000
const GROUP_DIRECTOR_OPTIONS_TTL_MS = 15_000
const SUPER_DIRECTOR_ACTING_CONTEXT = 'super_director'

export type OperationsSummary = {
  requires_scope?: boolean
  message?: string
  scope?: {
    school_year?: string
    has_operational_scope?: boolean
    onboarding_interest?: {
      submitted?: boolean
      preferred_course?: {
        id?: number | string
        name?: string
        code?: string
      } | null
      preferred_area_text?: string
      note?: string
      submitted_at?: string | null
    } | null
  }
  students?: {
    total?: number
    without_assignment?: number
    with_active_assignment?: number
    with_completed_assignment?: number
  }
  applications?: {
    total?: number
    applied?: number
    shortlisted?: number
    rejected?: number
    withdrawn?: number
  }
  assignments?: {
    proposed?: number
    accepted?: number
    declined?: number
    cancelled?: number
    completed?: number
  }
  internships?: {
    total?: number
    with_candidates?: number
    with_assignments?: number
    active_companies_with_interns?: number
  }
  timesheets?: {
    assignments_with_pending_progress?: number
    assignments_near_completion?: number
    completed_with_company_evaluation?: number
  }
  attention?: {
    students_without_assignment_count?: number
    assignments_with_pending_progress_count?: number
    assignments_near_completion_count?: number
  }
}

export type SuperDirectorStudent = {
  student_id: number
  display_name?: string
  student_display_name?: string
  student_name?: string
  student_label?: string
  student_email?: string
  student_number?: string
  course_name?: string
  class_group?: string
  curricular_year?: string | number
  status?: string
}

export type SuperDirectorStudentHistoryListItem = {
  id: number
  name?: string
  student_number?: string
  email?: string
  nif?: string
  latest_course?: string
  latest_course_code?: string
  latest_school_year?: string
  latest_status?: string
}

export type SuperDirectorStudentHistoryDetail = {
  id: number
  student: {
    id: number
    user_id?: number
    name?: string
    email?: string
    student_number?: string
    nif?: string
    phone?: string
  }
  latest?: {
    course_name?: string
    course_code?: string
    school_year?: string
    status?: string
  }
  enrollments: Array<{
    id: number
    school_year?: string
    school_year_id?: number
    course?: {
      id?: number
      name?: string
      code?: string
    }
    curricular_year?: number | null
    class_group?: string
    class_group_label?: string
    status?: string
    enrolled_at?: string | null
    completed_at?: string | null
    created_at?: string | null
    updated_at?: string | null
    internship_assignments?: Array<{
      id: string
      status?: string
      proposed_at?: string | null
      responded_at?: string | null
      internship?: {
        id?: string
        title?: string
        status?: string
        start_date?: string | null
        end_date?: string | null
        required_minutes?: number | null
      }
      company?: {
        id?: number
        name?: string
      }
      progress?: {
        submitted_minutes?: number
        approved_minutes?: number
        required_minutes?: number
        source?: string
      }
      documents?: {
        total?: number
        uploaded?: number
        validated?: number
        rejected?: number
        items?: Array<{
          id?: number
          name?: string
          status?: string
          file_url?: string
        }>
      }
      final_evaluation?: {
        available?: boolean
        status?: string
        final_grade?: string | number | null
        finalized_at?: string | null
        pdf_url?: string
      }
      final_daily_log_map?: {
        available?: boolean
        generated_at?: string | null
        pdf_url?: string
      }
    }>
    transition_decisions?: Array<{
      id: number
      action?: string
      decided_at?: string | null
      note?: string
      source_school_year?: string
      target_school_year?: string
      source_class_group?: string
      target_class_group?: string
    }>
  }>
  generated_at?: string
}

export type SuperDirectorEnrollment = {
  id?: number
  student_number?: string
  school_year?: string
  school_year_id?: number
  course?: number
  course_name?: string
  class_group?: string
  class_group_ref_id?: number
  class_group_label?: string
  curricular_year?: string | number
  status?: string
  required_total_minutes?: number
}

export type SuperDirectorEnrollmentRenewalResponse = {
  enrollment: SuperDirectorEnrollment
  continuation_decision?: {
    id?: number
    status?: string
    decision_note?: string
    previous_enrollment_id?: number
    next_enrollment_id?: number
    previous_assignment_id?: number | string | null
    decided_at?: string | null
  } | null
}

export type SuperDirectorStudentInviteHistory = {
  id?: number | string
  created_at?: string
  scope_school_year?: string
  course_name?: string
  status?: string
}

export type SuperDirectorTimesheetProgress = {
  academic_year?: string
  total_minutes?: number
  required_minutes?: number
  remaining_minutes?: number
}

export type SuperDirectorStudentDetail = {
  full_name?: string
  display_name?: string
  email?: string
  student_number?: string
  nif?: string
  current_enrollment?: SuperDirectorEnrollment | null
  enrollment_history?: SuperDirectorEnrollment[]
  invite_history?: SuperDirectorStudentInviteHistory[]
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
  reassignment_context?: {
    assignment_id?: number | string
    internship_id?: number | string
    internship_title?: string
    company_id?: number | string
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
    progress_source?: string
  } | null
}

export type StudentAdministrativeUpdatePayload = {
  full_name?: string
  student_number?: string
  nif?: string
}

export type SuperDirectorCompany = {
  id: string | number
  legal_name?: string
  trade_name?: string
  company_email?: string
  contact_email?: string
  status?: string
  access_status?: string
  has_account?: boolean
  profile_completed?: boolean
  active_in_active_school_year?: boolean
}

export type SuperDirectorCompanyCourse = {
  id: number
  name: string
  code?: string
  is_active?: boolean
}

export type SuperDirectorCompanyDetail = {
  id: number | string
  numeric_id?: number
  legal_name?: string
  trade_name?: string
  vat_number?: string
  company_email?: string
  phone?: string
  mobile?: string
  website?: string
  contact_name?: string
  contact_role?: string
  contact_email?: string
  contact_mobile?: string
  status?: string
  activation_status?: string
  access_status?: string
  managed_by?: number | string | null
  managed_by_name?: string
  has_account?: boolean
  access_activated_at?: string | null
  profile_completed?: boolean
  rejection_reason?: string
  reviewed_at?: string | null
  reviewed_by?: number | string | null
  address_line?: string
  postal_code?: string
  city?: string
  active_in_active_school_year?: boolean
  active_school_year_code?: string
  active_assignment_count_in_active_school_year?: number
  has_active_assignments_in_active_school_year?: boolean
  uses_tutors?: boolean
  tutors_summary?: Array<{
    id: number | string
    user_id?: number | string
    name?: string
    email?: string
    phone?: string
    position?: string
    default_location?: number | null
    default_location_name?: string
    is_active?: boolean
    active_assignments_count?: number
  }>
  authorized_courses_with_directors?: Array<{
    id: number
    name: string
    code?: string
    is_active?: boolean
    directors?: Array<{
      id: number | string
      name?: string
      email?: string
    }>
  }>
  missing_fields?: string[]
  requested_areas?: string
  requested_courses?: Array<{
    id: number
    name: string
    code?: string
    active?: boolean
  }>
}

export type SuperDirectorPendingCompanyInvite = {
  id: number | string
  email?: string
  status?: string
  created_at?: string
  expires_at?: string
}

export type SuperDirectorCompanyLocation = {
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

export type SuperDirectorCompanyTutor = {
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

export type SuperDirectorCompanyTutorCreatePayload = {
  first_name: string
  last_name: string
  email: string
  phone: string
  position: string
  default_location?: number
  temporary_password?: string
}

export type SuperDirectorCompanyLocationPayload = {
  name: string
  address_line?: string
  postal_code?: string
  city?: string
  phone?: string
  email?: string
  notes?: string
}

export type SuperDirectorApplication = {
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

export type SuperDirectorAssignment = {
  id: number | string
  student_full_name?: string
  student_label?: string
  student_email?: string
  status?: string
  assignment_operational_state?: string
  company_uses_tutors?: boolean
  proposed_at?: string
  responded_at?: string
  interruption_requested_at?: string | null
  interruption_requested_by?: number | string | null
  interruption_reason?: string | null
  interruption_decided_at?: string | null
  interruption_decided_by?: number | string | null
  interruption_decision_note?: string | null
  company_tutor_id?: number | null
  company_tutor_name?: string
  company_tutor_email?: string
  company_tutor_phone?: string
  company_tutor_position?: string
  company_location_name?: string
  company_id?: number | string
  internship?: {
    id?: number | string
    title?: string
    company_name?: string
    course_name?: string
    source?: string
    status?: string
    company?: {
      name?: string
    }
    course?: {
      name?: string
    }
  }
}

export type SuperDirectorAssignmentDetail = SuperDirectorAssignment & {
  academic_year?: string
  student?: number | string
  student_full_name?: string
  student_number?: string
  approved_minutes?: number
  required_minutes?: number
  completion_ready?: boolean
  note?: string
  internship?: {
    title?: string
    start_date?: string
    end_date?: string
    company_name?: string
    course_name?: string
    company?: {
      name?: string
    }
    course?: {
      name?: string
    }
  }
}

export type SuperDirectorTimesheet = {
  id: number | string
  date?: string
  student?: number | string
  student_label?: string
  student_email?: string
  internship?: number | string
  company_name?: string
  course_name?: string
  total_minutes?: number
  status?: string
  notes?: string
}

export type SuperDirectorCourse = {
  id: number
  name: string
  code?: string
  active?: boolean
  curricular_year_scope_unrestricted?: boolean
  curricular_years?: Array<{
    id?: number
    value: number
    label?: string
    ordering?: number
  }>
}

export type CurricularYearOption = {
  id?: number
  value: number
  label?: string
  ordering?: number
}

export type SuperDirectorClassGroup = {
  id: number
  school_year?: number
  school_year_code?: string
  course?: number
  course_name?: string
  course_code?: string
  turma?: number | null
  turma_code?: string
  turma_label?: string
  curricular_year: number
  code: string
  label?: string
  is_active?: boolean
  student_count?: number
  current_director?: {
    id: number
    email: string
    full_name?: string
    assignment_id?: number
  } | null
  previous_placement_id?: number | null
  next_placement_id?: number | null
  created_at?: string
  updated_at?: string
}

export type SuperDirectorTurma = {
  id: number
  course: number
  course_name?: string
  course_code?: string
  code: string
  label?: string
  is_active?: boolean
  occurrence_count?: number
  last_school_year_code?: string | null
  can_delete?: boolean
  created_at?: string
  updated_at?: string
}

export type SuperDirectorTurmaOccurrence = {
  id: number
  school_year?: number
  school_year_code?: string
  school_year_starts_on?: string
  school_year_status?: string
  course?: number
  course_name?: string
  course_code?: string
  curricular_year: number
  code: string
  label?: string
  is_active?: boolean
}

export type SuperDirectorPlacementSuggestion = {
  source_placement_id: number
  source_school_year_code: string
  source_curricular_year: number
  source_code: string
  source_label?: string
  source_student_count?: number
  course_id: number
  course_name?: string
  course_code?: string
  turma_id: number
  turma_code?: string
  turma_label?: string
  terminal: boolean
  suggested_curricular_year: number | null
  suggested_code: string
  suggested_label: string
  existing_target_placement_id: number | null
}

export type SuperDirectorPlacementPreparationPreview = {
  source_school_year: { id: number, code: string }
  target_school_year: { id: number, code: string, status?: string }
  suggestions: SuperDirectorPlacementSuggestion[]
  suggestion_count: number
  actionable_count: number
}

export type SuperDirectorPlacementPreparationResult = {
  target_school_year: { id: number, code: string }
  created: SuperDirectorClassGroup[]
  created_count: number
  skipped: Array<{ turma_id: number, existing_placement_id?: number, reason?: string }>
  skipped_count: number
  errors: Array<Record<string, unknown>>
  error_count: number
}

export type SuperDirectorAnnualClassGroupSchoolYear = {
  id: number
  code: string
  status?: string
  starts_on?: string
  ends_on?: string
  active_class_group_count?: number
  covered_course_count?: number
  student_count?: number
  assigned_director_count?: number
  missing_director_count?: number
}

export type SuperDirectorAnnualClassGroupDetail = {
  school_year: {
    id: number
    code: string
    status?: string
    starts_on?: string
    ends_on?: string
  }
  class_groups: SuperDirectorClassGroup[]
}

export type SuperDirectorCourseScopePayload = {
  course_id: number
  curricular_years: number[]
}

export type SuperDirectorCourseYearDirectorPayload = {
  course_id: number
  curricular_year: number
  class_group_id?: number | null
  class_group_code?: string
  director_ids: number[]
}

export type SuperDirectorFinalEvaluationPolicy = {
  id?: number
  school_year?: number
  school_year_code?: string
  course?: number
  course_name?: string
  course_code?: string
  attitudes_weight?: string | number
  knowledge_capabilities_weight?: string | number
  is_active?: boolean
  created_at?: string
  updated_at?: string
}

export type SuperDirectorDirector = {
  id: number
  email: string
  full_name?: string
  is_active?: boolean
  user_is_active?: boolean
  deactivated_at?: string | null
  deactivation_reason?: string
  deactivation_note?: string
  onboarding_interest_submitted?: boolean
  preferred_course?: { id?: number, name?: string, code?: string } | null
  preferred_area_text?: string
  onboarding_note?: string
  onboarding_submitted_at?: string | null
  courses?: Array<{
    id: number
    name: string
    code?: string
    is_active?: boolean
  }>
}

export type SuperDirectorInvite = {
  id: number | string
  email?: string
  role?: string
  target_role?: string
  status?: string
  created_at?: string
  expires_at?: string
  sent_at?: string
  last_sent_at?: string
  batch_id?: string
  scope_school_year?: string
  scope_course?: number | string
  meta?: Record<string, unknown>
  course_ids?: number[]
}

export type SuperDirectorInvitePreview = {
  valid_rows?: Array<Record<string, unknown>>
  invalid_rows?: Array<Record<string, unknown>>
  duplicates?: Array<Record<string, unknown>>
}

export type SuperDirectorOperationalGroup = {
  id: number
  name: string
  description?: string
  is_active?: boolean
  director_count?: number
  course_count?: number
  directors?: Array<{
    id: number
    email?: string
    full_name?: string
  }>
  courses?: Array<{
    id: number
    name?: string
    code?: string
    active?: boolean
    curricular_years?: CurricularYearOption[]
    year_director_assignments?: Array<{
      curricular_year: number
      curricular_year_id?: number
      label?: string
      class_group_id?: number | null
      class_group_code?: string
      class_group_label?: string
      status?: string
      state?: 'never_assigned' | 'active' | 'unassigned_standby'
      active_since?: string | null
      has_history?: boolean
      requires_director_replacement?: boolean
      director_ids?: number[]
      directors?: Array<{
        id: number
        email?: string
        full_name?: string
      }>
    }>
  }>
}

export type SuperDirectorDocumentTemplate = {
  id: number
  code?: string
  name?: string
  description?: string
  file?: string
  course?: number | null
  school_year?: number | null
  is_active?: boolean
  is_required?: boolean
  created_at?: string
  updated_at?: string
}

type PaginatedResponse<T> = {
  count?: number
  next?: string | null
  previous?: string | null
  results?: T[]
}

export type PaginatedList<T> = {
  items: T[]
  count: number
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

function buildQuery(params: Record<string, string | number | undefined>) {
  const query = new URLSearchParams()

  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    query.set(key, String(value))
  }

  return query.toString()
}

function buildApiUrl(path: string) {
  const baseUrl = import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL
  return new URL(path, baseUrl).toString()
}

export async function fetchOperationsDashboardSummary(
  token: string,
  params: Record<string, string | number | undefined> = {}
) {
  const query = buildQuery(params)
  const path = query ? `/api/dashboard/operations/?${query}` : '/api/dashboard/operations/'
  return httpRequest<OperationsSummary>(path, { token })
}

export async function fetchAvailableSchoolYears(token: string) {
  const data = await getCachedRequest(
    `available-school-years:${token}`,
    () => httpRequest<SchoolYear[]>('/api/school-years/', { token }),
    AVAILABLE_SCHOOL_YEARS_TTL_MS
  )
  return Array.isArray(data) ? data : []
}

export async function fetchSuperDirectorCourses(token: string, params: {
  page?: number
  page_size?: number
  active?: string
  managed?: string | number
  search?: string
  school_year?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/courses/?${query}` : '/api/courses/'
  const actingContext = SUPER_DIRECTOR_ACTING_CONTEXT
  const data = await getCachedRequest(
    `super-director-courses:${token}:${actingContext}:${path}`,
    () => httpRequest<PaginatedResponse<SuperDirectorCourse> | SuperDirectorCourse[]>(path, {
      token,
      actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
    }),
    SUPER_DIRECTOR_COURSES_TTL_MS
  )
  return normalizePaginated(data)
}

export async function fetchSuperDirectorDocumentTemplates(token: string, params: {
  page?: number
  page_size?: number
  course?: number | string
  school_year?: number | string
  is_active?: 'true' | 'false'
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/document-templates/?${query}` : '/api/document-templates/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorDocumentTemplate> | SuperDirectorDocumentTemplate[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function createSuperDirectorDocumentTemplate(
  token: string,
  payload: {
    code: string
    name: string
    description?: string
    file: File
    course?: number | string | null
    school_year?: number | string | null
    is_active?: boolean
    is_required?: boolean
  }
) {
  const formData = new FormData()
  formData.append('code', payload.code.trim())
  formData.append('name', payload.name.trim())
  formData.append('description', String(payload.description || '').trim())
  formData.append('file', payload.file)
  formData.append('is_active', String(payload.is_active !== false))
  formData.append('is_required', String(payload.is_required === true))

  if (payload.course !== undefined && payload.course !== null && String(payload.course).trim()) {
    formData.append('course', String(payload.course))
  }
  if (payload.school_year !== undefined && payload.school_year !== null && String(payload.school_year).trim()) {
    formData.append('school_year', String(payload.school_year))
  }

  return httpRequest<SuperDirectorDocumentTemplate>('/api/document-templates/', {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: formData
  })
}

export async function updateSuperDirectorDocumentTemplate(
  token: string,
  id: number | string,
  payload: {
    code?: string
    name?: string
    description?: string
    file?: File | null
    course?: number | string | null
    school_year?: number | string | null
    is_active?: boolean
    is_required?: boolean
  }
) {
  const formData = new FormData()

  if (payload.code !== undefined) {
    formData.append('code', payload.code.trim())
  }
  if (payload.name !== undefined) {
    formData.append('name', payload.name.trim())
  }
  if (payload.description !== undefined) {
    formData.append('description', payload.description.trim())
  }
  if (payload.file) {
    formData.append('file', payload.file)
  }
  if (payload.course !== undefined) {
    formData.append('course', payload.course === null || String(payload.course).trim() === '' ? '' : String(payload.course))
  }
  if (payload.school_year !== undefined) {
    formData.append('school_year', payload.school_year === null || String(payload.school_year).trim() === '' ? '' : String(payload.school_year))
  }
  if (payload.is_active !== undefined) {
    formData.append('is_active', String(payload.is_active))
  }
  if (payload.is_required !== undefined) {
    formData.append('is_required', String(payload.is_required))
  }

  return httpRequest<SuperDirectorDocumentTemplate>(`/api/document-templates/${id}/`, {
    method: 'PATCH',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: formData
  })
}

export async function fetchAllSuperDirectorCourses(token: string, params: {
  active?: string
  managed?: string | number
  search?: string
  school_year?: string
}) {
  const items: SuperDirectorCourse[] = []
  const seen = new Set<number>()
  let page = 1
  let count = 0

  do {
    const response = await fetchSuperDirectorCourses(token, {
      ...params,
      page,
      page_size: 200
    })

    count = response.count
    for (const course of response.items) {
      if (seen.has(course.id)) continue
      seen.add(course.id)
      items.push(course)
    }

    page += 1
  } while (items.length < count)

  return items
}

export async function createSuperDirectorCourse(token: string, payload: Partial<SuperDirectorCourse>) {
  const response = await httpRequest<SuperDirectorCourse>('/api/courses/', {
    method: 'POST',
    token,
    body: payload
  })

  invalidateRequestCache('super-director-courses:')
  return response
}

export async function updateSuperDirectorCourse(token: string, id: number, payload: Partial<SuperDirectorCourse>) {
  const response = await httpRequest<SuperDirectorCourse>(`/api/courses/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })

  invalidateRequestCache('super-director-courses:')
  return response
}

export async function deleteSuperDirectorCourse(token: string, id: number) {
  const response = await httpRequest(`/api/courses/${id}/`, {
    method: 'DELETE',
    token
  })

  invalidateRequestCache('super-director-courses:')
  return response
}

export async function fetchSuperDirectorFinalEvaluationPolicy(
  token: string,
  courseId: number,
  schoolYear: string
) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query
    ? `/api/courses/${courseId}/final-evaluation-policy/?${query}`
    : `/api/courses/${courseId}/final-evaluation-policy/`
  return httpRequest<SuperDirectorFinalEvaluationPolicy | null>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function saveSuperDirectorFinalEvaluationPolicy(
  token: string,
  courseId: number,
  schoolYear: string,
  payload: {
    attitudes_weight: string
    knowledge_capabilities_weight: string
  }
) {
  return httpRequest<SuperDirectorFinalEvaluationPolicy>(
    `/api/courses/${courseId}/final-evaluation-policy/?${buildQuery({ school_year: schoolYear })}`,
    {
      method: 'PUT',
      token,
      actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
      body: payload
    }
  )
}

export async function deactivateSuperDirectorFinalEvaluationPolicy(
  token: string,
  courseId: number,
  schoolYear: string
) {
  return httpRequest<SuperDirectorFinalEvaluationPolicy>(
    `/api/courses/${courseId}/final-evaluation-policy/?${buildQuery({ school_year: schoolYear })}`,
    {
      method: 'DELETE',
      token,
      actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
    }
  )
}

export async function fetchSuperDirectorDirectors(token: string, params: {
  page?: number
  page_size?: number
  school_year?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/directors/?${query}` : '/api/directors/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorDirector> | SuperDirectorDirector[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorDirectorCourses(token: string, directorId: number) {
  const data = await httpRequest<Array<{ id: number, name: string, code?: string, is_active?: boolean }>>(
    `/api/directors/${directorId}/courses/`,
    { token, actingContext: SUPER_DIRECTOR_ACTING_CONTEXT }
  )
  return Array.isArray(data) ? data : []
}

export async function saveSuperDirectorDirectorCourses(
  token: string,
  directorId: number,
  payload: { school_year?: string, courses: Array<{ course_id: number, is_active: boolean }> }
) {
  const query = buildQuery({ school_year: payload.school_year })
  return httpRequest(`/api/directors/${directorId}/courses/${query ? `?${query}` : ''}`, {
    method: 'PUT',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: { courses: payload.courses }
  })
}

export async function deactivateSuperDirectorDirector(
  token: string,
  directorId: number,
  payload: { confirmation_email: string, reason?: string, note?: string }
) {
  return httpRequest<SuperDirectorDirector>(`/api/super-director/directors/${directorId}/deactivate/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function reactivateSuperDirectorDirector(token: string, directorId: number) {
  return httpRequest<SuperDirectorDirector>(`/api/super-director/directors/${directorId}/reactivate/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: {}
  })
}

export async function fetchSuperDirectorInvites(token: string, params: {
  page?: number
  page_size?: number
  target_role?: string
  status?: string
  batch_id?: string
  search?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/invites/?${query}` : '/api/invites/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorInvite> | SuperDirectorInvite[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function createSuperDirectorInvite(token: string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorInvite>('/api/invites/', {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function resendSuperDirectorInvite(token: string, id: number | string) {
  return httpRequest<SuperDirectorInvite>(`/api/invites/${id}/resend/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function revokeSuperDirectorInvite(token: string, id: number | string) {
  return httpRequest<SuperDirectorInvite>(`/api/invites/${id}/revoke/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function deleteSuperDirectorInvite(token: string, id: number | string) {
  return httpRequest<void>(`/api/invites/${id}/`, {
    method: 'DELETE',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function previewSuperDirectorBulkInvites(token: string, file: File) {
  const headers = new Headers()
  headers.set('Authorization', `Bearer ${token}`)
  headers.set('X-Acting-Context', SUPER_DIRECTOR_ACTING_CONTEXT)

  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch(buildApiUrl('/api/invites/bulk/preview'), {
    method: 'POST',
    credentials: 'include',
    headers,
    body: formData
  })

  const data = await response.json()

  if (!response.ok) {
    const message = typeof data?.detail === 'string' ? data.detail : `HTTP ${response.status}`
    throw new HttpError(message, response.status, data)
  }

  return data as SuperDirectorInvitePreview
}

export async function sendSuperDirectorBulkInvites(token: string, rows: Array<Record<string, unknown>>) {
  return httpRequest<{ created?: number }>('/api/invites/bulk/send', {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: { rows }
  })
}

export async function fetchSuperDirectorGroups(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  active?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/super-director/groups/?${query}` : '/api/super-director/groups/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorOperationalGroup> | SuperDirectorOperationalGroup[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorGroup(token: string, id: number | string) {
  return httpRequest<SuperDirectorOperationalGroup>(`/api/super-director/groups/${id}/`, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function fetchAllSuperDirectorGroups(token: string, params: {
  search?: string
  active?: string
}) {
  const items: SuperDirectorOperationalGroup[] = []
  let page = 1
  let count = 0

  do {
    const response = await fetchSuperDirectorGroups(token, {
      ...params,
      page,
      page_size: 200
    })

    count = response.count
    items.push(...response.items)
    page += 1
  } while (items.length < count)

  return items
}

export async function fetchSuperDirectorGroupDirectorOptions(token: string, params: {
  course_id?: number | string
  school_year?: string
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/super-director/groups/director-options/?${query}` : '/api/super-director/groups/director-options/'
  const cacheKey = query ? `group-director-options:${token}:${query}` : `group-director-options:${token}`
  const data = await getCachedRequest(
    cacheKey,
    () => httpRequest<Array<{
      id: number
      email?: string
      full_name?: string
      onboarding_interest_submitted?: boolean
      preferred_course?: { id?: number, name?: string, code?: string } | null
      preferred_area_text?: string
      onboarding_note?: string
    }>>(path, { token }),
    GROUP_DIRECTOR_OPTIONS_TTL_MS
  )
  return Array.isArray(data) ? data : []
}

export async function createSuperDirectorGroup(token: string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorOperationalGroup>('/api/super-director/groups/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function updateSuperDirectorGroup(token: string, id: number, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorOperationalGroup>(`/api/super-director/groups/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export async function saveSuperDirectorGroupMembers(token: string, id: number, directorIds: number[]) {
  return httpRequest<SuperDirectorOperationalGroup>(`/api/super-director/groups/${id}/members/`, {
    method: 'POST',
    token,
    body: { director_ids: directorIds }
  })
}

export async function saveSuperDirectorGroupCourses(
  token: string,
  id: number,
  courseScopes: SuperDirectorCourseScopePayload[] | SuperDirectorCourseYearDirectorPayload[]
) {
  const explicitAssignments = courseScopes.some(item => 'director_ids' in item)
  return httpRequest<SuperDirectorOperationalGroup>(`/api/super-director/groups/${id}/courses/`, {
    method: 'POST',
    token,
    body: explicitAssignments ? { course_year_directors: courseScopes } : { course_scopes: courseScopes }
  })
}

export async function changeSuperDirectorGroupClassDirector(
  token: string,
  id: number,
  payload: {
    action: 'assign' | 'replace' | 'clear' | 'reactivate'
    class_group_id: number
    current_director_id?: number | null
    new_director_id?: number | null
    reason: string
    note: string
    effective_from: string
    temporary_supervision?: boolean
  }
) {
  return httpRequest<SuperDirectorOperationalGroup>(`/api/super-director/groups/${id}/replace-director/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export type SuperDirectorClassGroupDirectorHistoryItem = {
  id: number
  status?: string
  director?: {
    id?: number
    email?: string
    full_name?: string
  }
  assigned_at?: string | null
  ended_at?: string | null
  effective_from?: string | null
  replacement_reason?: string
  replacement_note?: string
  end_reason?: string
  end_note?: string
  changed_at?: string | null
  changed_by?: {
    id?: number
    email?: string
    full_name?: string
  } | null
}

export async function fetchSuperDirectorClassGroupDirectorHistory(token: string, classGroupId: number | string) {
  return httpRequest<{ class_group_id: number, results: SuperDirectorClassGroupDirectorHistoryItem[] }>(
    `/api/super-director/class-groups/${classGroupId}/director-history/`,
    { token }
  )
}

export async function fetchSuperDirectorStudents(token: string, params: {
  page?: number
  page_size?: number
  status?: string
  search?: string
  has_assignment?: string
  school_year?: string
  course?: number | string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/enrollments/?${query}` : '/api/enrollments/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorStudent> | SuperDirectorStudent[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorStudentDetail(token: string, id: number | string, schoolYear?: string) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query ? `/api/students/${id}/?${query}` : `/api/students/${id}/`
  return httpRequest<SuperDirectorStudentDetail>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function updateSuperDirectorStudentAdministrativeData(token: string, id: number | string, payload: StudentAdministrativeUpdatePayload) {
  return httpRequest<SuperDirectorStudentDetail>(`/api/students/${id}/`, {
    method: 'PATCH',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function fetchSuperDirectorStudentAssignments(token: string, studentId: number | string, schoolYear?: string) {
  const query = buildQuery({
    student_id: studentId,
    page_size: 100,
    school_year: schoolYear
  })
  const path = query ? `/api/assignments/?${query}` : '/api/assignments/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorAssignment> | SuperDirectorAssignment[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorStudentTimesheetProgress(token: string, studentId: number | string) {
  const query = buildQuery({ student_id: studentId })
  const path = query ? `/api/timesheets/progress/?${query}` : '/api/timesheets/progress/'
  const data = await httpRequest<SuperDirectorTimesheetProgress[] | SuperDirectorTimesheetProgress>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return Array.isArray(data) ? data : []
}

export async function fetchSuperDirectorStudentHistory(token: string, params: {
  page?: number
  page_size?: number
  search?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/super-director/student-history/?${query}` : '/api/super-director/student-history/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorStudentHistoryListItem> | SuperDirectorStudentHistoryListItem[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorStudentHistoryDetail(token: string, id: number | string) {
  return httpRequest<SuperDirectorStudentHistoryDetail>(`/api/super-director/student-history/${id}/`, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function downloadSuperDirectorStudentHistoryPdf(token: string, id: number | string) {
  return httpDownload(`/api/super-director/student-history/${id}/pdf/`, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function createSuperDirectorEnrollment(token: string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorEnrollment>('/api/enrollments/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function renewSuperDirectorEnrollment(token: string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorEnrollmentRenewalResponse>('/api/enrollments/renew/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function updateSuperDirectorEnrollment(token: string, id: number | string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorEnrollment>(`/api/enrollments/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export async function fetchSuperDirectorCompanies(token: string, params: {
  page?: number
  page_size?: number
  status?: string
  active_in_active_school_year?: string
  validation_ready?: string
  search?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/companies/?${query}` : '/api/companies/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorCompany> | SuperDirectorCompany[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export type SuperDirectorManagedCompanyPayload = {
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
  activate_now?: boolean
}

export async function createSuperDirectorManagedCompany(token: string, payload: SuperDirectorManagedCompanyPayload) {
  return httpRequest<SuperDirectorCompanyDetail>('/api/companies/', {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export type CompanyInternalLookupActiveCourse = {
  id: number
  name: string
  school_year_code: string
}

export type CompanyInternalLookupResponse =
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
      active_courses_in_active_school_year: CompanyInternalLookupActiveCourse[]
      pending_association_request_course_ids: number[]
      active_school_year_code: string
      already_active_for_my_course?: boolean
      has_pending_request_for_my_course?: boolean
    }

export async function lookupCompanyByNifInternal(
  token: string,
  nif: string,
  actingContext: 'super_director' | 'director' = SUPER_DIRECTOR_ACTING_CONTEXT
) {
  const query = buildQuery({ nif })
  return httpRequest<CompanyInternalLookupResponse>(`/api/companies/lookup-by-nif/?${query}`, {
    token,
    actingContext
  })
}

export type CompanyAssociationRequest = {
  id: number
  status: 'pending' | 'approved' | 'rejected'
  note: string
  rejection_reason: string
  created_at: string
  reviewed_at: string | null
  company: {
    id: number
    uuid: string
    legal_name: string
    nif: string
    status: string
    activation_status: string
  }
  course: { id: number; name: string }
  school_year: { id: number; code: string }
  requested_by: { id: number; name: string; email: string } | null
  reviewed_by: { id: number; name: string; email: string } | null
}

export async function fetchPendingCompanyAssociationRequests(
  token: string,
  params?: { status?: 'pending' | 'approved' | 'rejected' }
) {
  const query = buildQuery({ status: params?.status })
  const path = query
    ? `/api/companies/association-requests/?${query}`
    : '/api/companies/association-requests/'
  return httpRequest<{ results: CompanyAssociationRequest[] }>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function approveCompanyAssociationRequest(token: string, requestId: number) {
  return httpRequest<{
    status: string
    request_id: number
    company_uuid: string
    course_id: number
    school_year_code: string
  }>(`/api/companies/association-requests/${requestId}/approve/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function rejectCompanyAssociationRequest(
  token: string,
  requestId: number,
  rejectionReason?: string
) {
  return httpRequest<{ status: string; request_id: number; rejection_reason: string }>(
    `/api/companies/association-requests/${requestId}/reject/`,
    {
      method: 'POST',
      token,
      actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
      body: { rejection_reason: rejectionReason || '' }
    }
  )
}

export async function requestCompanyCourseAssociation(
  token: string,
  companyUuid: number | string,
  payload: { course_id: number; note?: string },
  actingContext: 'super_director' | 'director' = SUPER_DIRECTOR_ACTING_CONTEXT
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
    actingContext,
    body: payload
  })
}

export async function fetchSuperDirectorCompanyDetail(token: string, id: number | string, schoolYear?: string) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query ? `/api/companies/${id}/?${query}` : `/api/companies/${id}/`
  return httpRequest<SuperDirectorCompanyDetail>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function fetchSuperDirectorCompanyOperationalTutors(token: string, companyUuid: number | string) {
  const data = await httpRequest<SuperDirectorCompanyTutor[]>(
    `/api/companies/${companyUuid}/operational-tutors/`,
    { token, actingContext: SUPER_DIRECTOR_ACTING_CONTEXT }
  )
  return Array.isArray(data) ? data : []
}

export function createSuperDirectorCompanyOperationalTutor(
  token: string,
  companyUuid: number | string,
  payload: SuperDirectorCompanyTutorCreatePayload
) {
  return httpRequest<SuperDirectorCompanyTutor>(`/api/companies/${companyUuid}/operational-tutors/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export function activateSuperDirectorCompanyOperationalTutor(token: string, companyUuid: number | string, tutorId: number) {
  return httpRequest<SuperDirectorCompanyTutor>(
    `/api/companies/${companyUuid}/operational-tutors/${tutorId}/activate/`,
    { method: 'POST', token, actingContext: SUPER_DIRECTOR_ACTING_CONTEXT, body: {} }
  )
}

export function deactivateSuperDirectorCompanyOperationalTutor(token: string, companyUuid: number | string, tutorId: number) {
  return httpRequest<SuperDirectorCompanyTutor>(
    `/api/companies/${companyUuid}/operational-tutors/${tutorId}/deactivate/`,
    { method: 'POST', token, actingContext: SUPER_DIRECTOR_ACTING_CONTEXT, body: {} }
  )
}

export async function fetchSuperDirectorCompanyOperationalLocations(token: string, companyUuid: number | string) {
  const data = await httpRequest<SuperDirectorCompanyLocation[]>(
    `/api/companies/${companyUuid}/operational-locations/`,
    { token, actingContext: SUPER_DIRECTOR_ACTING_CONTEXT }
  )
  return Array.isArray(data) ? data : []
}

export function createSuperDirectorCompanyOperationalLocation(
  token: string,
  companyUuid: number | string,
  payload: SuperDirectorCompanyLocationPayload
) {
  return httpRequest<SuperDirectorCompanyLocation>(`/api/companies/${companyUuid}/operational-locations/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export function updateSuperDirectorCompanyOperationalLocation(
  token: string,
  companyUuid: number | string,
  locationId: number,
  payload: Partial<SuperDirectorCompanyLocationPayload>
) {
  return httpRequest<SuperDirectorCompanyLocation>(`/api/companies/${companyUuid}/operational-locations/${locationId}/`, {
    method: 'PATCH',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export function activateSuperDirectorCompanyOperationalLocation(token: string, companyUuid: number | string, locationId: number) {
  return httpRequest<SuperDirectorCompanyLocation>(
    `/api/companies/${companyUuid}/operational-locations/${locationId}/activate/`,
    { method: 'POST', token, actingContext: SUPER_DIRECTOR_ACTING_CONTEXT, body: {} }
  )
}

export function deactivateSuperDirectorCompanyOperationalLocation(token: string, companyUuid: number | string, locationId: number) {
  return httpRequest<SuperDirectorCompanyLocation>(
    `/api/companies/${companyUuid}/operational-locations/${locationId}/deactivate/`,
    { method: 'POST', token, actingContext: SUPER_DIRECTOR_ACTING_CONTEXT, body: {} }
  )
}

export async function fetchSuperDirectorCompanyCourses(token: string, id: number | string, schoolYear: string) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query ? `/api/companies/${id}/courses/?${query}` : `/api/companies/${id}/courses/`
  const data = await httpRequest<SuperDirectorCompanyCourse[] | SuperDirectorCompanyCourse>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return Array.isArray(data) ? data : []
}

export async function fetchSuperDirectorCompanyProposals(token: string, id: number | string, params: {
  page?: number
  page_size?: number
  school_year?: string
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/companies/${id}/internship-proposals/?${query}` : `/api/companies/${id}/internship-proposals/`
  const data = await httpRequest<PaginatedResponse<CompanyProposal> | CompanyProposal[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorProposalDetail(
  token: string,
  id: number | string,
  schoolYear?: string
) {
  const query = buildQuery({ school_year: schoolYear })
  const path = query
    ? `/api/super-director/internships/${id}/?${query}`
    : `/api/super-director/internships/${id}/`
  return httpRequest<DirectorOffer>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function createSuperDirectorCompanyProposal(
  token: string,
  id: number | string,
  payload: CompanyProposalWritePayload
) {
  return httpRequest<CompanyProposal>(`/api/companies/${id}/internship-proposals/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function createSuperDirectorSchoolManagedAssignment(
  token: string,
  id: number | string,
  payload: SchoolManagedAssignmentPayload
) {
  return httpRequest<SchoolManagedAssignmentResponse<CompanyProposal, SuperDirectorAssignment>>(
    `/api/companies/${id}/school-managed-assignments/`,
    {
      method: 'POST',
      token,
      actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
      body: payload
    }
  )
}

export async function updateSuperDirectorSchoolInternshipOpportunity(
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
      actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
      body: payload
    }
  )
}

export async function assignSuperDirectorSchoolInternshipStudent(
  token: string,
  companyId: number | string,
  internshipId: string,
  payload: SchoolInternshipAssignStudentPayload
) {
  return httpRequest<SuperDirectorAssignment>(
    `/api/companies/${companyId}/school-internships/${internshipId}/assign-student/`,
    {
      method: 'POST',
      token,
      actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
      body: payload
    }
  )
}

export async function saveSuperDirectorCompanyCourses(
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
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function activateSuperDirectorCompanyForActiveYear(token: string, id: number | string) {
  return httpRequest(`/api/companies/${id}/activate-active-school-year/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function deactivateSuperDirectorCompanyForActiveYear(token: string, id: number | string) {
  return httpRequest(`/api/companies/${id}/deactivate-active-school-year/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function reviewSuperDirectorCompanyAccount(
  token: string,
  id: number | string,
  payload: {
    status: 'approved' | 'rejected'
    rejection_reason?: string
  }
) {
  return httpRequest<SuperDirectorCompanyDetail>(`/api/companies/${id}/review/`, {
    method: 'PATCH',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function fetchSuperDirectorPendingCompanyInvites(token: string, params: {
  page?: number
  page_size?: number
}) {
  const query = buildQuery({
    ...params,
    target_role: 'company',
    status: 'pending'
  })
  const path = query ? `/api/invitations/?${query}` : '/api/invitations/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorPendingCompanyInvite> | SuperDirectorPendingCompanyInvite[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function createSuperDirectorCompanyInvite(token: string, email: string) {
  return httpRequest<{ detail?: string, code?: string }>('/api/invitations/company/', {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: { email }
  })
}

export async function resendSuperDirectorCompanyInvite(token: string, id: number | string) {
  return httpRequest(`/api/invitations/${id}/resend/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function fetchSuperDirectorApplications(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  school_year?: string
  course?: string
  status?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/applications/?${query}` : '/api/applications/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorApplication> | SuperDirectorApplication[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorAssignments(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  course?: string
  company?: string
  school_year?: string
  status?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/assignments/?${query}` : '/api/assignments/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorAssignment> | SuperDirectorAssignment[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function fetchSuperDirectorAssignmentDetail(token: string, id: number | string) {
  return httpRequest<SuperDirectorAssignmentDetail>(`/api/assignments/${id}/`, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export function assignSuperDirectorAssignmentTutor(
  token: string,
  assignmentId: number | string,
  tutorId: number,
  payload: { reason?: string, note?: string } = {}
) {
  return httpRequest<SuperDirectorAssignmentDetail>(`/api/assignments/${assignmentId}/assign-tutor/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: { company_tutor: tutorId, ...payload }
  })
}

export function removeSuperDirectorAssignmentTutor(
  token: string,
  assignmentId: number | string,
  payload: { reason: string, note?: string }
) {
  return httpRequest<SuperDirectorAssignmentDetail>(`/api/assignments/${assignmentId}/remove-tutor/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function fetchSuperDirectorTimesheets(token: string, params: {
  page?: number
  page_size?: number
  search?: string
  school_year?: string
  course?: string
  company?: string
  status?: string
}) {
  const query = buildQuery(params)
  const path = query ? `/api/timesheets/?${query}` : '/api/timesheets/'
  const data = await httpRequest<PaginatedResponse<SuperDirectorTimesheet> | SuperDirectorTimesheet[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return normalizePaginated(data)
}

export async function approveSuperDirectorTimesheet(token: string, id: number | string) {
  return httpRequest(`/api/timesheets/${id}/approve/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function rejectSuperDirectorTimesheet(token: string, id: number | string, rejectionReason = '') {
  return httpRequest(`/api/timesheets/${id}/reject/`, {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: { rejection_reason: rejectionReason }
  })
}

async function parseJsonSafe(response: Response) {
  try {
    return await response.json()
  } catch {
    return null
  }
}

export async function exportSuperDirectorAssignmentsCsv(
  token: string,
  params: Record<string, string | number | undefined>
) {
  const query = buildQuery({ ...params, export: 'csv' })
  const path = query ? `/api/assignments/?${query}` : '/api/assignments/?export=csv'
  const response = await fetch(buildApiUrl(path), {
    method: 'GET',
    credentials: 'include',
    headers: {
      Authorization: `Bearer ${token}`,
      'X-Acting-Context': SUPER_DIRECTOR_ACTING_CONTEXT
    }
  })

  if (!response.ok) {
    const data = await parseJsonSafe(response)
    const message = typeof data?.detail === 'string' ? data.detail : `HTTP ${response.status}`
    throw new HttpError(message, response.status, data)
  }

  return response.blob()
}

export async function downloadSuperDirectorStudentImportTemplate(token: string, format: 'csv' | 'xlsx') {
  const response = await fetch(buildApiUrl(`/api/student-imports/template/?file_format=${format}`), {
    method: 'GET',
    credentials: 'include',
    headers: {
      Authorization: `Bearer ${token}`,
      'X-Acting-Context': SUPER_DIRECTOR_ACTING_CONTEXT
    }
  })

  if (!response.ok) {
    const data = await parseJsonSafe(response)
    const message = typeof data?.detail === 'string' ? data.detail : `HTTP ${response.status}`
    throw new HttpError(message, response.status, data)
  }

  return response.blob()
}

export async function fetchCurricularYears(token: string) {
  return httpRequest<CurricularYearOption[]>('/api/curricular-years/', {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
}

export async function fetchSuperDirectorClassGroups(token: string, params: {
  school_year?: string
  school_year_id?: number | string
  course_id?: number | string
  curricular_year?: number | string
  turma_id?: number | string
  active?: string | number
  page?: number
  page_size?: number
  search?: string
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/class-groups/?${query}` : '/api/class-groups/'
  const response = await httpRequest<PaginatedResponse<SuperDirectorClassGroup> | SuperDirectorClassGroup[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return Array.isArray(response)
    ? { items: response, count: response.length }
    : { items: response.results || [], count: response.count || 0 }
}

export async function createSuperDirectorClassGroup(token: string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorClassGroup>('/api/class-groups/', {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function updateSuperDirectorClassGroup(token: string, id: number | string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorClassGroup>(`/api/class-groups/${id}/`, {
    method: 'PATCH',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function fetchSuperDirectorTurmas(token: string, params: {
  course_id?: number | string
  active?: string | number
  search?: string
  page?: number
  page_size?: number
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/super-director/turmas/?${query}` : '/api/super-director/turmas/'
  const response = await httpRequest<PaginatedResponse<SuperDirectorTurma> | SuperDirectorTurma[]>(path, {
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT
  })
  return Array.isArray(response)
    ? { items: response, count: response.length }
    : { items: response.results || [], count: response.count || 0 }
}

export async function createSuperDirectorTurma(token: string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorTurma>('/api/super-director/turmas/', {
    method: 'POST',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function updateSuperDirectorTurma(token: string, id: number | string, payload: Record<string, unknown>) {
  return httpRequest<SuperDirectorTurma>(`/api/super-director/turmas/${id}/`, {
    method: 'PATCH',
    token,
    actingContext: SUPER_DIRECTOR_ACTING_CONTEXT,
    body: payload
  })
}

export async function deleteSuperDirectorTurma(token: string, id: number | string) {
  return httpRequest<void>(`/api/super-director/turmas/${id}/`, {
    method: 'DELETE',
    token
  })
}

export async function fetchSuperDirectorTurmaHistory(token: string, id: number | string) {
  return httpRequest<{ turma: SuperDirectorTurma, occurrences: SuperDirectorTurmaOccurrence[] }>(
    `/api/super-director/turmas/${id}/history/`,
    { token }
  )
}

export async function fetchSuperDirectorAnnualClassGroupSchoolYears(token: string) {
  const response = await httpRequest<
    { results?: SuperDirectorAnnualClassGroupSchoolYear[], count?: number } | SuperDirectorAnnualClassGroupSchoolYear[]
  >('/api/super-director/annual-class-groups/school-years/', { token })
  return Array.isArray(response)
    ? { items: response, count: response.length }
    : { items: response.results || [], count: response.count || 0 }
}

export async function fetchSuperDirectorAnnualClassGroupSchoolYear(
  token: string,
  schoolYearId: number | string,
  params: {
    course_id?: number | string
    curricular_year?: number | string
    active?: string | number
    search?: string
  } = {}
) {
  const query = buildQuery(params)
  const suffix = query ? `?${query}` : ''
  return httpRequest<SuperDirectorAnnualClassGroupDetail>(
    `/api/super-director/annual-class-groups/school-years/${schoolYearId}/${suffix}`,
    { token }
  )
}

export async function previewSuperDirectorPlacementPreparation(
  token: string,
  params: { source_school_year: string, target_school_year: string }
) {
  const query = buildQuery(params)
  return httpRequest<SuperDirectorPlacementPreparationPreview>(
    `/api/super-director/placement-preparation/?${query}`,
    { token }
  )
}

export async function previewSuperDirectorAnnualClassGroupPreparation(
  token: string,
  payload: { source_school_year_id?: number | string, target_school_year_id?: number | string, source_school_year?: string, target_school_year?: string }
) {
  return httpRequest<SuperDirectorPlacementPreparationPreview>(
    '/api/super-director/annual-class-groups/prepare-next-year/preview/',
    { method: 'POST', token, body: payload }
  )
}

export async function confirmSuperDirectorAnnualClassGroupPreparation(
  token: string,
  payload: {
    source_school_year_id?: number | string
    target_school_year_id?: number | string
    source_school_year?: string
    target_school_year?: string
    placements: Array<{
      turma_id: number
      course_id?: number
      curricular_year: number
      code?: string
      label?: string
      is_active?: boolean
    }>
  }
) {
  return httpRequest<SuperDirectorPlacementPreparationResult>(
    '/api/super-director/annual-class-groups/prepare-next-year/confirm/',
    { method: 'POST', token, body: payload }
  )
}

export async function confirmSuperDirectorPlacementPreparation(
  token: string,
  payload: {
    target_school_year: string
    placements: Array<{
      turma_id: number
      course_id?: number
      curricular_year: number
      code?: string
      label?: string
      is_active?: boolean
    }>
  }
) {
  return httpRequest<SuperDirectorPlacementPreparationResult>(
    '/api/super-director/placement-preparation/',
    { method: 'POST', token, body: payload }
  )
}

export function summarizeSuperDirectorError(caught: unknown, fallback: string) {
  return extractApiErrorMessage(caught, fallback)
}

export function superDirectorStudentLabel(item: SuperDirectorStudent) {
  const labelName = item.student_label?.split('—')[0]?.trim()
  const name = item.display_name
    || item.student_display_name
    || item.student_name
    || cleanStudentDisplayName(labelName, item.student_number, item.student_email)
  return name || item.student_email || 'Estudante'
}

export function enrollmentStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'enrolled') return 'Ativo'
  if (normalized === 'suspended') return 'Suspenso'
  if (normalized === 'completed') return 'Concluído'
  if (normalized === 'transferred_out') return 'Transferido'
  if (normalized === 'dropped_out') return 'Desistente'
  return '—'
}

export function enrollmentStatusSeverity(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'enrolled') return 'success'
  if (normalized === 'suspended') return 'warning'
  if (normalized === 'completed') return 'info'
  if (normalized === 'transferred_out') return 'neutral'
  if (normalized === 'dropped_out') return 'error'
  return 'neutral'
}

export function companyStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'approved') return 'Conta aprovada'
  if (normalized === 'pending' || normalized === 'pending_review') return 'Conta pendente de validação'
  if (normalized === 'rejected') return 'Conta rejeitada'
  return '—'
}

export function companyAccessStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'managed_by_school') return 'Gerida pela escola'
  if (normalized === 'activation_pending') return 'Acesso pendente'
  if (normalized === 'active_with_account') return 'Conta ativa'
  if (normalized === 'disabled') return 'Acesso desativado'
  return value || 'Sem acesso ativo'
}

export function companyParticipationLabel(item: SuperDirectorCompany) {
  return item.active_in_active_school_year ? 'Ativa no ano letivo ativo' : 'Por ativar no ano letivo ativo'
}

export function companyInviteStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'pending') return 'Pendente'
  if (normalized === 'accepted') return 'Aceite'
  if (normalized === 'revoked') return 'Revogado'
  if (normalized === 'expired') return 'Expirado'
  if (normalized === 'failed') return 'Falhado'
  return '—'
}

export function internshipStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'pending_review') return 'Em análise'
  if (normalized === 'submitted') return 'Submetida'
  if (normalized === 'approved') return 'Aprovada'
  if (normalized === 'published') return 'Publicada'
  if (normalized === 'closed') return 'Fechada'
  if (normalized === 'rejected') return 'Rejeitada'
  if (normalized === 'active') return 'Ativa'
  if (normalized === 'completed') return 'Concluída'
  if (normalized === 'cancelled') return 'Cancelada'
  return '—'
}

export function applicationStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'applied') return 'Interesse registado'
  if (normalized === 'shortlisted') return 'Selecionado para proposta'
  if (normalized === 'rejected') return 'Rejeitada'
  if (normalized === 'withdrawn') return 'Retirada'
  return '—'
}

export function assignmentStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  // "Por aceitar" (not "Proposta enviada") so the assignment lifecycle never
  // reuses the word "proposta", which already names the candidature stage.
  if (normalized === 'proposed') return 'Por aceitar'
  if (normalized === 'accepted') return 'Aceite'
  if (normalized === 'interruption_requested') return 'Interrupção pedida'
  if (normalized === 'interrupted') return 'Interrompido'
  if (normalized === 'closed_early') return 'Encerrado antecipadamente'
  if (normalized === 'declined') return 'Recusada'
  if (normalized === 'cancelled') return 'Cancelada'
  if (normalized === 'completed') return 'Concluída'
  return '—'
}

export function timesheetStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'submitted') return 'Submetido'
  if (normalized === 'approved') return 'Aprovado'
  if (normalized === 'rejected') return 'Rejeitado'
  return '—'
}

export function formatSuperDirectorDateTime(value?: string | null) {
  if (!value) return '—'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleString('pt-PT')
}

export function formatSuperDirectorDate(value?: string | null) {
  if (!value) return '—'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleDateString('pt-PT')
}
