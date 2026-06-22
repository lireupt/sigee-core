import { httpRequest } from '../lib/http'
import type {
  CompanyInternshipDetail,
  CompanyPlanningDay,
  CompanyProposal,
  CompanyProposalOrigin,
  CompanyProposalWritePayload
} from './companyArea'

export type TutorAssignmentListItem = {
  id: string
  status: string
  student_name?: string
  student_email?: string
  student_number?: string
  course_name?: string
  class_group?: string
  school_year?: string
  internship_title?: string
  internship_status?: string
  internship_start_date?: string | null
  internship_end_date?: string | null
  company_tutor_id?: number | null
  company_tutor_name?: string
  company_tutor_email?: string
  company_location_id?: number | null
  company_location_name?: string
}

export type TutorAssignmentDetail = CompanyInternshipDetail

type PaginatedResponse<T> = {
  count?: number
  results?: T[]
}

export type TutorProposal = CompanyProposal
export type TutorProposalWritePayload = CompanyProposalWritePayload

export type TutorProposalContext = {
  company_id?: number
  company_uuid?: string
  company_name?: string
  company_status?: string
  active_in_active_school_year?: boolean
  active_school_year_code?: string
  can_submit_offers?: boolean
  courses?: Array<{
    id: number | string
    name: string
    code?: string
    is_active?: boolean
  }>
}

export async function fetchTutorAssignments(token: string | null, params: { school_year?: string } = {}) {
  const query = new URLSearchParams()
  if (params.school_year) query.set('school_year', params.school_year)
  const path = query.toString() ? `/api/tutor/assignments/?${query.toString()}` : '/api/tutor/assignments/'
  const data = await httpRequest<PaginatedResponse<TutorAssignmentListItem> | TutorAssignmentListItem[]>(
    path,
    { token }
  )
  if (Array.isArray(data)) return data
  return data.results ?? []
}

export async function fetchTutorAssignment(id: string, token: string | null) {
  return httpRequest<TutorAssignmentDetail>(`/api/tutor/assignments/${id}/`, { token })
}

export async function fetchTutorAssignmentDetail(token: string, id: string | number) {
  return httpRequest<TutorAssignmentDetail>(`/api/tutor/assignments/${id}/`, { token })
}

export type TutorAssignmentHistoryEntry = {
  id: number
  entry_date: string
  hours: number
  source_type: string
  extraordinary_reason?: string
  status: string
  activities_summary?: string
  observations_by_student?: string
  director_feedback?: string
  submitted_at?: string | null
  reviewed_at?: string | null
  evidence_count?: number
}

export type TutorAssignmentHistoryException = {
  id: string
  exception_type: string
  reason_code?: string
  status: string
  student_note?: string
  director_decision_note?: string
  requires_compensation?: boolean
  compensation_date?: string | null
  compensation_expected_day?: number | string | null
  submitted_at?: string | null
  reviewed_at?: string | null
  has_attachments?: boolean
}

export type TutorAssignmentHistoryItem = {
  key: string
  date: string
  type: 'planned' | 'compensation' | 'extraordinary' | string
  status: 'pending' | 'submitted' | 'approved' | 'needs_changes' | 'missing' | 'excused' | 'not_required' | string
  expected_day_id?: number | null
  expected_hours?: number | string | null
  hours?: number | string | null
  summary?: string
  observation?: string
  entry?: TutorAssignmentHistoryEntry | null
  exception?: TutorAssignmentHistoryException | null
  compensation_for_date?: string | null
}

export type TutorAssignmentHistoryResponse = {
  assignment: string
  results: TutorAssignmentHistoryItem[]
}

export async function fetchTutorAssignmentHistory(token: string | null, assignmentId: string | number) {
  const data = await httpRequest<TutorAssignmentHistoryResponse>(
    `/api/tutor/assignments/${assignmentId}/history/`,
    { token }
  )
  return data.results ?? []
}

export async function fetchTutorProposalContext(token: string | null) {
  return httpRequest<TutorProposalContext>('/api/internships/tutor-context/', { token })
}

export async function fetchTutorProposals(token: string | null, params: {
  page?: number
  page_size?: number
  status?: string
  origin?: CompanyProposalOrigin
} = {}) {
  const query = new URLSearchParams()
  if (params.page) query.set('page', String(params.page))
  if (params.page_size) query.set('page_size', String(params.page_size))
  if (params.status) query.set('status', params.status)
  if (params.origin && params.origin !== 'all') query.set('origin', params.origin)
  const path = query.toString() ? `/api/internships/?${query.toString()}` : '/api/internships/'
  const data = await httpRequest<PaginatedResponse<TutorProposal> | TutorProposal[]>(path, { token })
  return Array.isArray(data)
    ? { items: data, count: data.length }
    : { items: data.results ?? [], count: Number(data.count ?? 0) }
}

export function fetchTutorProposalDetail(token: string | null, id: string | number) {
  return httpRequest<TutorProposal>(`/api/internships/${id}/`, { token })
}

export function createTutorProposal(token: string | null, payload: TutorProposalWritePayload) {
  return httpRequest<TutorProposal>('/api/internships/', {
    method: 'POST',
    token,
    body: payload
  })
}

export function updateTutorProposal(token: string | null, id: string | number, payload: Partial<TutorProposalWritePayload>) {
  return httpRequest<TutorProposal>(`/api/internships/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export function submitTutorProposal(token: string | null, id: string | number) {
  return httpRequest<TutorProposal>(`/api/internships/${id}/submit/`, {
    method: 'POST',
    token
  })
}

export type { CompanyPlanningDay, CompanyProposalOrigin }

export type TutorDailyLogEntry = {
  id: number
  entry_date: string
  hours: number
  status: string
  activities_summary?: string
  observations_by_student?: string
  director_feedback?: string
  attendance_status?: 'pending' | 'present' | 'absent' | string
  attendance_confirmed_at?: string | null
  submitted_at?: string | null
  reviewed_at?: string | null
  reviewed_by?: number | null
  evidence_count?: number
  assignment?: number | string
  daily_log?: number | string
  student_name?: string
  student_email?: string
  internship_title?: string
}

export type TutorExceptionItem = {
  id: string
  exception_type: string
  status: string
  director_decision_note?: string
  reviewed_at?: string | null
  has_attachments?: boolean
  expected_day?: {
    id?: number
    expected_date?: string
    expected_hours?: string | number
  }
  assignment?: {
    id?: string
    student_name?: string
    student_email?: string
    internship_title?: string
  }
}

type PaginatedDailyLogs = { count?: number; results?: TutorDailyLogEntry[] }
type PaginatedExceptions = { count?: number; results?: TutorExceptionItem[] }

export async function fetchTutorPendingDailyLogs(
  token: string | null,
  options: { assignmentId?: string | number } = {}
) {
  const params = new URLSearchParams({ status: 'submitted' })
  if (options.assignmentId) {
    params.set('assignment', String(options.assignmentId))
  }
  const data = await httpRequest<PaginatedDailyLogs | TutorDailyLogEntry[]>(
    `/api/tutor/daily-log-entries/?${params.toString()}`,
    { token }
  )
  return Array.isArray(data) ? data : data.results ?? []
}

export async function reviewTutorDailyLogEntry(
  entryId: number,
  decision: 'approved' | 'needs_changes',
  feedback: string,
  token: string | null
) {
  return httpRequest<TutorDailyLogEntry>(
    `/api/tutor/daily-log-entries/${entryId}/review/`,
    {
      method: 'POST',
      token,
      body: { decision, director_feedback: feedback }
    }
  )
}

export async function confirmTutorDailyLogAttendance(
  entryId: number,
  attendance: 'present' | 'absent',
  note: string,
  token: string | null
) {
  return httpRequest<TutorDailyLogEntry>(
    `/api/tutor/daily-log-entries/${entryId}/confirm-attendance/`,
    {
      method: 'POST',
      token,
      body: { attendance, note }
    }
  )
}

export async function fetchTutorPendingExceptions(
  token: string | null,
  options: { assignmentId?: string | number } = {}
) {
  const params = new URLSearchParams({ status: 'pending' })
  if (options.assignmentId) {
    params.set('assignment', String(options.assignmentId))
  }
  const data = await httpRequest<PaginatedExceptions | TutorExceptionItem[]>(
    `/api/tutor/expected-day-exceptions/?${params.toString()}`,
    { token }
  )
  return Array.isArray(data) ? data : data.results ?? []
}

export async function reviewTutorException(
  exceptionId: string,
  decision: 'approved' | 'rejected',
  note: string,
  token: string | null
) {
  return httpRequest<TutorExceptionItem>(
    `/api/tutor/expected-day-exceptions/${exceptionId}/review/`,
    {
      method: 'POST',
      token,
      body: { decision, director_decision_note: note }
    }
  )
}

export type TutorFinalEvaluationPayload = {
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

export type TutorFinalEvaluation = TutorFinalEvaluationPayload & {
  id?: string
  status?: string
  attitudes_average?: string | number | null
  knowledge_capabilities_average?: string | number | null
  final_grade?: string | number | null
  company_submitted_at?: string | null
  finalized_at?: string | null
}

export async function fetchTutorFinalEvaluation(assignmentId: string, token: string | null) {
  try {
    return await httpRequest<TutorFinalEvaluation>(
      `/api/tutor/assignments/${assignmentId}/final-evaluation/`,
      { token }
    )
  } catch {
    return null
  }
}

export async function saveTutorFinalEvaluation(
  assignmentId: string,
  payload: TutorFinalEvaluationPayload,
  token: string | null
) {
  return httpRequest<TutorFinalEvaluation>(
    `/api/tutor/assignments/${assignmentId}/final-evaluation/`,
    { method: 'POST', token, body: payload }
  )
}

export async function submitTutorFinalEvaluation(assignmentId: string, token: string | null) {
  return httpRequest<TutorFinalEvaluation>(
    `/api/tutor/assignments/${assignmentId}/final-evaluation/submit/`,
    { method: 'POST', token, body: {} }
  )
}
