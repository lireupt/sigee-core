import { httpDownload, httpRequest, HttpError } from '../lib/http'
import { extractApiErrorMessage } from '../lib/apiError'
import { parseApiFormErrors } from './apiForm'

type PaginatedResponse<T> = {
  count?: number
  results?: T[]
}

export type StudentAssignment = {
  id: number | string
  status?: string
  archived_at?: string | null
  proposed_at?: string
  responded_at?: string
  academic_year?: string
  note?: string
  internship?: {
    id?: number | string
    title?: string
    description?: string
    company_name?: string
    location?: string
    planned_start_date?: string
    estimated_end_date?: string
    required_total_minutes?: number
    planning_readiness?: {
      status?: 'final_pending' | 'validated' | 'ready_for_daily_log' | string
      final_planning_complete?: boolean
      has_accepted_assignment?: boolean
      ready_for_daily_log?: boolean
      reasons?: string[]
    }
    company?: {
      name?: string
    }
  }
}

export type StudentDailyLogEntry = {
  id: number | string
  entry_date: string
  hours: number
  source_type?: 'planned' | 'compensation' | 'extraordinary' | string
  extraordinary_reason?: string
  status: string
  activities_summary: string
  observations_by_student?: string
  updated_at?: string
  submitted_at?: string | null
  reviewed_at?: string | null
  director_feedback?: string
  evidence_count?: number
  has_director_feedback?: boolean
}

export type StudentExpectedDayException = {
  id: number | string
  exception_type: 'absence' | 'non_required' | string
  reason_code: 'medical' | 'personal' | 'family' | 'company' | 'school' | 'other' | string
  status: 'pending' | 'approved' | 'rejected' | string
  student_note?: string
  director_decision_note?: string
  requires_compensation?: boolean
  compensation_date?: string | null
  compensation_expected_day?: number | string | null
  submitted_at?: string | null
  reviewed_at?: string | null
  has_attachments?: boolean
}

export type StudentExpectedLogDay = {
  id: number | string
  expected_date: string
  expected_hours: number
  status: string
  source_weekday?: string
  source_type?: 'planned' | 'compensation' | 'extraordinary' | string
  is_today?: boolean
  has_entry?: boolean
  entry_id?: number | string | null
  entry_status?: string | null
  exception?: StudentExpectedDayException | null
}

export type DailyLogEvidence = {
  id: number | string
  file_url?: string
  file_name?: string
  file_type?: 'image' | 'document' | string
  caption?: string
  created_at?: string
  uploaded_by?: {
    id?: number | string
    full_name?: string
  } | null
}

export type StudentDailyLog = {
  id: number | string
  status: string
  total_required_hours: number
  approved_hours: number
  submitted_hours: number
  remaining_hours: number
  expected_days?: StudentExpectedLogDay[]
  expected_days_count?: number
  submitted_expected_days_count?: number
  approved_expected_days_count?: number
  missing_expected_days_count?: number
  missing_expected_dates?: string[]
  last_reminder_sent_at?: string | null
  escalation_threshold_reached?: boolean
  latest_missing_day_reminder?: {
    id?: number | string
    reminder_type?: string
    missing_count?: number
    sent_at?: string | null
    status?: string
  } | null
  assignment: {
    id: number | string
    status: string
    archived_at?: string | null
    proposed_at?: string | null
    responded_at?: string | null
    company_name?: string
    internship?: {
      id?: number | string
      title?: string
      location?: string
      start_date?: string | null
      end_date?: string | null
      expected_end_date?: string | null
      planning_readiness?: {
        status?: 'final_pending' | 'validated' | 'ready_for_daily_log' | string
        final_planning_complete?: boolean
        has_accepted_assignment?: boolean
        ready_for_daily_log?: boolean
        reasons?: string[]
      }
    }
  }
  entries: StudentDailyLogEntry[]
}

export type StudentAssignmentCompletionChecklistItem = {
  key: string
  label: string
  status?: 'ok' | 'warning' | 'pending' | 'not_applicable' | string
  detail?: string
  blocking?: boolean
}

export type StudentAssignmentCompletionChecklist = {
  assignment_status?: string
  can_complete_now?: boolean
  items: StudentAssignmentCompletionChecklistItem[]
}

export type StudentAssignmentDocument = {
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

export type StudentDailySummaryReport = {
  id?: number | string | null
  status: 'draft' | 'submitted' | 'needs_changes' | 'approved' | string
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
    required_hours?: number
    approved_hours?: number
    approved_entry_count?: number
    pending_review_count?: number
  }
  snapshot?: {
    internship?: {
      title?: string
      start_date?: string | null
      end_date?: string | null
    }
    company?: {
      name?: string
    }
    course?: {
      name?: string
    }
    school_year?: {
      code?: string
    }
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
}

export type StudentFinalEvaluation = {
  id: number | string
  assignment: number | string
  status: 'draft' | 'submitted_by_company' | 'reviewed_by_director' | 'finalized' | string
  tutor_name?: string
  tutor_phone?: string
  orientador_name?: string
  attendance_punctuality?: number
  interpersonal_relationship?: number
  integration_company_culture?: number
  initiative?: number
  technical_domain?: number
  rigor_quality?: number
  safety_rules?: number
  technical_competences?: number
  report?: number
  observations?: string
  attitudes_weight_used?: string
  knowledge_capabilities_weight_used?: string
  attitudes_average?: string
  knowledge_capabilities_average?: string
  final_grade?: string
  company_submitted_at?: string | null
  reviewed_at?: string | null
  finalized_at?: string | null
  pdf_url?: string
  reviewed_by?: {
    id?: number | string
    full_name?: string
  } | null
  company?: string
  course?: string
}

type StudentDailyLogFieldErrorMap = {
  entry_date?: string
  hours?: string
  activities_summary?: string
  observations_by_student?: string
  status?: string
  assignment?: string
  non_field_errors?: string
}

type StudentExpectedDayExceptionFieldErrorMap = {
  exception_type?: string
  reason_code?: string
  student_note?: string
  requires_compensation?: string
  compensation_date?: string
  non_field_errors?: string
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

export async function fetchStudentAssignments(token: string, params: {
  page?: number
  page_size?: number
  status?: string
} = {}) {
  const query = buildQuery(params)
  const path = query ? `/api/assignments/?${query}` : '/api/assignments/'
  const data = await httpRequest<PaginatedResponse<StudentAssignment> | StudentAssignment[]>(path, { token })
  return normalizePaginated(data)
}

export async function acceptStudentAssignment(token: string, id: number | string) {
  return httpRequest<StudentAssignment>(`/api/assignments/${id}/accept/`, {
    method: 'POST',
    token
  })
}

export async function declineStudentAssignment(token: string, id: number | string) {
  return httpRequest<StudentAssignment>(`/api/assignments/${id}/decline/`, {
    method: 'POST',
    token
  })
}

export async function fetchStudentDailyLog(token: string) {
  return httpRequest<StudentDailyLog>('/api/daily-logs/me/', { token })
}

export async function fetchStudentAssignmentCompletionChecklist(token: string, assignmentId: number | string) {
  return httpRequest<StudentAssignmentCompletionChecklist>(`/api/assignments/${assignmentId}/completion-checklist/`, { token })
}

export async function fetchStudentAssignmentDocuments(token: string, assignmentId: number | string) {
  return httpRequest<StudentAssignmentDocument[]>(`/api/assignments/${assignmentId}/documents/`, { token })
}

export async function downloadStudentFinalPackage(token: string, assignmentId: number | string) {
  return httpDownload(`/api/assignments/${assignmentId}/final-package/`, { token })
}

export async function fetchStudentFinalEvaluation(token: string, assignmentId: number | string) {
  return httpRequest<StudentFinalEvaluation>(`/api/assignments/${assignmentId}/final-evaluation/`, { token })
}

export async function downloadStudentFinalEvaluationPdf(token: string, assignmentId: number | string) {
  return httpDownload(`/api/assignments/${assignmentId}/final-evaluation.pdf`, { token })
}

export async function fetchStudentDailySummaryReport(token: string) {
  return httpRequest<StudentDailySummaryReport>('/api/daily-summary-report/me/', { token })
}

export async function submitStudentDailySummaryReport(token: string) {
  return httpRequest<StudentDailySummaryReport>('/api/daily-summary-report/me/submit/', {
    method: 'POST',
    token
  })
}

export function formatStudentShortDate(value?: string | null) {
  if (!value) return '—'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return new Intl.DateTimeFormat('pt-PT', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric'
  }).format(parsed)
}

export function studentDailySummaryReportStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'submitted') return 'Submetido'
  if (normalized === 'needs_changes') return 'Necessita de alterações'
  if (normalized === 'approved') return 'Aprovado'
  return '—'
}

export function studentDailySummaryReportStatusColor(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'draft') return 'neutral'
  if (normalized === 'submitted') return 'warning'
  if (normalized === 'needs_changes') return 'error'
  if (normalized === 'approved') return 'success'
  return 'neutral'
}

export async function createStudentDailyLogEntry(token: string, payload: {
  entry_date: string
  hours: number | null
  source_type?: 'planned' | 'compensation' | 'extraordinary'
  extraordinary_reason?: string
  activities_summary: string
  observations_by_student?: string
  status: 'draft' | 'submitted'
}) {
  return httpRequest<StudentDailyLogEntry>('/api/daily-log-entries/', {
    method: 'POST',
    token,
    body: payload
  })
}

export async function updateStudentDailyLogEntry(token: string, id: number | string, payload: Partial<{
  entry_date: string
  hours: number | null
  source_type?: 'planned' | 'compensation' | 'extraordinary'
  extraordinary_reason?: string
  activities_summary: string
  observations_by_student?: string
  status: 'draft' | 'submitted'
}>) {
  return httpRequest<StudentDailyLogEntry>(`/api/daily-log-entries/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })
}

export async function fetchStudentDailyLogEvidences(token: string, entryId: number | string) {
  const data = await httpRequest<DailyLogEvidence[] | DailyLogEvidence>(
    `/api/daily-log-entries/${entryId}/evidences/`,
    { token }
  )
  return Array.isArray(data) ? data : []
}

export async function uploadStudentDailyLogEvidence(
  token: string,
  entryId: number | string,
  payload: {
    file: File
    caption?: string
  }
) {
  const formData = new FormData()
  formData.append('file', payload.file)
  if (payload.caption?.trim()) {
    formData.append('caption', payload.caption.trim())
  }

  return httpRequest<DailyLogEvidence>(`/api/daily-log-entries/${entryId}/evidences/`, {
    method: 'POST',
    token,
    body: formData
  })
}

export async function upsertStudentExpectedDayException(token: string, expectedDayId: number | string, payload: {
  exception_type: 'absence' | 'non_required'
  reason_code: 'medical' | 'personal' | 'family' | 'company' | 'school' | 'other'
  student_note?: string
  requires_compensation?: boolean
  compensation_date?: string | null
}) {
  return httpRequest<StudentExpectedDayException>(`/api/student/expected-days/${expectedDayId}/exception/`, {
    method: 'POST',
    token,
    body: payload
  })
}

export async function uploadStudentExpectedDayExceptionAttachment(
  token: string,
  expectedDayId: number | string,
  payload: { file: File }
) {
  const formData = new FormData()
  formData.append('file', payload.file)

  return httpRequest(`/api/student/expected-days/${expectedDayId}/exception/attachments/`, {
    method: 'POST',
    token,
    body: formData
  })
}

export async function deleteStudentDailyLogEvidence(token: string, evidenceId: number | string) {
  return httpRequest<void>(`/api/daily-log-evidences/${evidenceId}/`, {
    method: 'DELETE',
    token
  })
}

export function studentAssignmentStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'proposed') return 'Proposta recebida'
  if (normalized === 'accepted') return 'Aceite'
  if (normalized === 'interruption_requested') return 'Interrupção pedida'
  if (normalized === 'interrupted') return 'Interrompido'
  if (normalized === 'declined') return 'Recusada'
  if (normalized === 'cancelled') return 'Cancelada'
  if (normalized === 'completed') return 'Estágio concluído'
  return '—'
}

export function studentAssignmentStatusColor(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'proposed') return 'warning'
  if (normalized === 'interruption_requested') return 'warning'
  if (normalized === 'accepted' || normalized === 'completed') return 'success'
  if (normalized === 'interrupted') return 'error'
  if (normalized === 'declined' || normalized === 'cancelled') return 'error'
  return 'neutral'
}

export function studentAssignmentSummary(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'proposed') return 'Proposta enviada pelo diretor e pendente da sua decisão.'
  if (normalized === 'accepted') return 'Aceitou a proposta e o estágio segue em execução. Continue agora o percurso normal de estágio.'
  if (normalized === 'interruption_requested') return 'A empresa pediu a interrupção do estágio e o diretor está a decidir.'
  if (normalized === 'interrupted') return 'O estágio foi interrompido e o trabalho validado mantém-se registado. Aguarde uma nova proposta de colocação.'
  if (normalized === 'declined') return 'Recusou a proposta enviada pelo diretor.'
  if (normalized === 'cancelled') return 'A proposta foi cancelada pela escola.'
  if (normalized === 'completed') return 'O estágio foi concluído.'
  return 'Sem resumo disponível.'
}

export function summarizeStudentAssignmentActionError(caught: unknown, fallback: string) {
  if (caught instanceof HttpError) {
    const detail = typeof caught.data === 'object' && caught.data !== null && 'detail' in caught.data && typeof caught.data.detail === 'string'
      ? caught.data.detail
      : caught.message
    const normalized = String(detail || '').toLowerCase()

    if (normalized.includes('only the assigned student')) {
      return 'Só o aluno destinatário pode responder a esta proposta.'
    }
    if (normalized.includes('invalid status transition') || normalized.includes('transição inválida')) {
      return 'Esta proposta já não está disponível para resposta.'
    }
    if (normalized.includes('must be approved before acceptance')) {
      return 'A proposta ainda não pode ser aceite porque o estágio deixou de estar elegível.'
    }
  }

  return extractApiErrorMessage(caught, fallback)
}

export function studentDailyLogStatusLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'draft') return 'Rascunho'
  if (normalized === 'submitted') return 'Submetido'
  if (normalized === 'approved') return 'Aprovado'
  if (normalized === 'needs_changes') return 'Necessita de alterações'
  return '—'
}

export function studentDailyLogStatusColor(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'draft') return 'neutral'
  if (normalized === 'submitted') return 'warning'
  if (normalized === 'approved') return 'success'
  if (normalized === 'needs_changes') return 'error'
  return 'neutral'
}

export function canEditStudentDailyLogEntry(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  return normalized === 'draft' || normalized === 'needs_changes'
}

export function studentExpectedDayStatusLabel(value?: string | null, entryStatus?: string | null) {
  const normalized = String(entryStatus || value || '').trim().toLowerCase()
  if (normalized === 'missing') return 'Em falta'
  if (normalized === 'pending') return 'Por preencher'
  if (normalized === 'submitted') return 'Submetido'
  if (normalized === 'approved') return 'Aprovado'
  if (normalized === 'needs_changes') return 'Necessita de alterações'
  if (normalized === 'excused') return 'Justificado'
  if (normalized === 'not_required') return 'Não aplicável'
  return '—'
}

export function studentDailyLogSourceTypeLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'compensation') return 'Compensação'
  if (normalized === 'extraordinary') return 'Extraordinário'
  return 'Planeado'
}

export function studentExpectedDayStatusColor(value?: string | null, entryStatus?: string | null) {
  const normalized = String(entryStatus || value || '').trim().toLowerCase()
  if (normalized === 'missing') return 'error'
  if (normalized === 'pending') return 'warning'
  if (normalized === 'submitted') return 'warning'
  if (normalized === 'approved') return 'success'
  if (normalized === 'needs_changes') return 'error'
  return 'neutral'
}

export function studentExpectedDayActionLabel(input: {
  status?: string | null
  entryStatus?: string | null
  hasEntry?: boolean
}) {
  const entryStatus = String(input.entryStatus || '').trim().toLowerCase()
  const status = String(input.status || '').trim().toLowerCase()
  if (entryStatus === 'approved' || entryStatus === 'submitted') return 'Ver registo'
  if (entryStatus === 'needs_changes') return 'Corrigir registo'
  if (input.hasEntry && entryStatus === 'draft') return 'Corrigir registo'
  if (status === 'missing' || status === 'pending') return 'Preencher registo'
  return 'Preencher registo'
}

export function studentExpectedDayExceptionTypeLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'absence') return 'Comunicar ausência'
  if (normalized === 'non_required') return 'Indicar dia não aplicável'
  return '—'
}

export function studentExpectedDayExceptionReasonLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'medical') return 'Motivo médico'
  if (normalized === 'personal') return 'Motivo pessoal'
  if (normalized === 'family') return 'Motivo familiar'
  if (normalized === 'company') return 'Motivo da empresa'
  if (normalized === 'school') return 'Motivo escolar'
  if (normalized === 'other') return 'Outro motivo'
  return '—'
}

export function studentExpectedDayExceptionStatusLabel(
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

export function studentExpectedDayExceptionStatusColor(status?: string | null) {
  const normalized = String(status || '').trim().toLowerCase()
  if (normalized === 'pending') return 'warning'
  if (normalized === 'approved') return 'success'
  if (normalized === 'rejected') return 'error'
  return 'neutral'
}

export function studentExpectedDayHasBlockingException(day?: StudentExpectedLogDay | null) {
  const normalized = String(day?.exception?.status || '').trim().toLowerCase()
  return normalized === 'pending' || normalized === 'approved'
}

export function studentExpectedDayHasBlockingDailyLog(day?: StudentExpectedLogDay | null) {
  const normalized = String(day?.entry_status || '').trim().toLowerCase()
  return normalized === 'submitted' || normalized === 'approved'
}

export function canSubmitStudentExpectedDayException(day?: StudentExpectedLogDay | null) {
  if (!day) return false
  if (studentExpectedDayHasBlockingDailyLog(day)) return false
  const normalized = String(day.exception?.status || '').trim().toLowerCase()
  return !normalized || normalized === 'pending' || normalized === 'rejected'
}

export function summarizeStudentDailyLogError(caught: unknown, fallback: string) {
  if (caught instanceof HttpError) {
    const message = parseApiFormErrors(caught.data, fallback).formError.trim()
    const normalized = message.toLowerCase()

    if (normalized.includes('não existe um diário')) return 'Ainda não existe um diário de estágio disponível.'
    if (normalized.includes('já existe uma entrada')) return 'Já existe um registo para esta data.'
    if (normalized.includes('não pode estar no futuro')) return 'A data do registo não pode estar no futuro.'
    if (normalized.includes('fora do período do estágio')) return 'A data tem de estar dentro do período do estágio.'
    if (normalized.includes('superiores a zero')) return 'O número de horas tem de ser superior a zero.'
    if (normalized.includes('não podem exceder 24')) return 'O número de horas por dia não pode exceder 24.'
    if (normalized.includes('só pode editar registos')) return 'Este registo já não pode ser editado.'
    if (normalized.includes('não existe um diário de estágio ativo')) return 'Não existe um diário ativo para guardar este registo.'
    if (normalized.includes('formato de ficheiro não suportado')) return 'Formato de ficheiro não suportado.'
    if (normalized.includes('só pode anexar imagens ou documentos')) return 'Só pode anexar imagens ou documentos.'
    if (normalized.includes('não pode estar vazio')) return 'O ficheiro selecionado está vazio.'
    if (normalized.includes('limite máximo de 10 mb')) return 'O ficheiro excede o tamanho máximo permitido.'
    if (normalized.includes('já não permite alterações')) return 'Este registo já não permite alterações.'

    if (message) return message
  }

  if (caught instanceof Error && caught.message) {
    return caught.message
  }

  return fallback
}

export function normalizeStudentDailyLogFieldErrors(data: unknown): StudentDailyLogFieldErrorMap {
  return parseApiFormErrors(data, 'Existem campos por corrigir.', {
    non_field_errors: 'non_field_errors',
  }).fieldErrors as StudentDailyLogFieldErrorMap
}

export function summarizeStudentFinalPackageError(caught: unknown, fallback = 'Não foi possível descarregar o pacote final.') {
  if (caught instanceof HttpError) {
    if (caught.status === 403) {
      return 'Este pacote não está disponível na área atual.'
    }
    if (caught.status === 404) {
      return 'Ainda não existem documentos disponíveis para download.'
    }
    if (caught.status === 409) {
      return 'O pacote final só está disponível após a conclusão formal do estágio.'
    }
  }

  return extractApiErrorMessage(caught, fallback)
}

export function summarizeStudentFinalEvaluationError(caught: unknown, fallback = 'Não foi possível carregar a avaliação final.') {
  if (caught instanceof HttpError) {
    if (caught.status === 403 || caught.status === 404) {
      return 'Avaliação final indisponível.'
    }
    if (caught.status === 409) {
      return 'A avaliação final só fica disponível após a conclusão formal do estágio.'
    }
  }

  return extractApiErrorMessage(caught, fallback)
}

export function triggerStudentFinalPackageDownload(file: { blob: Blob, filename: string | null }, assignmentId: number | string) {
  const objectUrl = window.URL.createObjectURL(file.blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = file.filename || `pacote_final_estagio_${assignmentId}.zip`
  link.target = '_blank'
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 1000)
}

export function triggerStudentFinalEvaluationDownload(file: { blob: Blob, filename: string | null }, assignmentId: number | string) {
  const objectUrl = window.URL.createObjectURL(file.blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = file.filename || `avaliacao_final_${assignmentId}.pdf`
  link.target = '_blank'
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 1000)
}

export function summarizeStudentExpectedDayExceptionError(caught: unknown, fallback: string) {
  if (caught instanceof HttpError) {
    const message = parseApiFormErrors(caught.data, fallback).formError.trim()
    const normalized = message.toLowerCase()

    if (normalized.includes('já existe um registo diário submetido ou aprovado')) {
      return 'Já existe um registo diário submetido ou aprovado para esta data.'
    }
    if (normalized.includes('já foi aprovada')) {
      return 'A justificação deste dia já foi aprovada e está apenas em leitura.'
    }
    if (normalized.includes('não pode ser alterada no estado atual')) {
      return 'A justificação não pode ser alterada no estado atual.'
    }
    if (normalized.includes('não permite novos anexos')) {
      return 'A justificação já foi aprovada e não permite novos anexos.'
    }
    if (normalized.includes('é necessário existir uma exceção')) {
      return 'Crie primeiro a justificação antes de anexar ficheiros.'
    }
    if (normalized.includes('limite máximo de 10 mb')) {
      return 'O ficheiro excede o tamanho máximo permitido.'
    }
    if (normalized.includes('só pode anexar imagens ou documentos')) {
      return 'Só pode anexar imagens ou documentos.'
    }

    if (message) return message
  }

  if (caught instanceof Error && caught.message) {
    return caught.message
  }

  return fallback
}

export function normalizeStudentExpectedDayExceptionFieldErrors(data: unknown): StudentExpectedDayExceptionFieldErrorMap {
  return parseApiFormErrors(data, 'Existem campos por corrigir.', {
    non_field_errors: 'non_field_errors',
  }).fieldErrors as StudentExpectedDayExceptionFieldErrorMap
}

export function formatStudentDateTime(value?: string | null) {
  if (!value) return '—'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleString('pt-PT')
}

export function formatStudentDate(value?: string | null) {
  if (!value) return '—'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleDateString('pt-PT')
}

export function studentDailyLogEvidenceTypeLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'image') return 'Imagem'
  if (normalized === 'document') return 'Documento'
  return value || 'Ficheiro'
}
