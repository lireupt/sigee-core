import { httpRequest } from '../lib/http'

export type FollowUpContactType = 'in_person' | 'phone' | 'online_meeting' | 'email' | 'other'
export type FollowUpParticipants =
  | 'student'
  | 'tutor'
  | 'company'
  | 'student_and_tutor'
  | 'student_and_company'
  | 'tutor_and_company'
  | 'all'
  | 'other'
export type FollowUpVisibility = 'internal_school' | 'shared_student' | 'shared_company' | 'shared_all'

export type InternshipFollowUpRecord = {
  id: string
  assignment: string | number
  created_by?: number | string | null
  created_by_name?: string
  contact_date: string
  contact_type: FollowUpContactType
  participants: FollowUpParticipants
  participant_notes?: string
  summary: string
  internal_notes?: string
  next_steps?: string
  requires_follow_up?: boolean
  follow_up_due_date?: string | null
  visibility: FollowUpVisibility
  archived_at?: string | null
  archived_by?: number | string | null
  archive_reason?: string
  created_at?: string
  updated_at?: string
}

export type InternshipFollowUpRecordPayload = {
  contact_date: string
  contact_type: FollowUpContactType
  participants: FollowUpParticipants
  participant_notes?: string
  summary: string
  internal_notes?: string
  next_steps?: string
  requires_follow_up?: boolean
  follow_up_due_date?: string | null
  visibility?: FollowUpVisibility
}

export const followUpContactTypeOptions = [
  { label: 'Presencial', value: 'in_person' },
  { label: 'Telefónico', value: 'phone' },
  { label: 'Online', value: 'online_meeting' },
  { label: 'Email', value: 'email' },
  { label: 'Outro', value: 'other' }
]

export const followUpParticipantOptions = [
  { label: 'Aluno', value: 'student' },
  { label: 'Tutor', value: 'tutor' },
  { label: 'Empresa', value: 'company' },
  { label: 'Aluno + tutor', value: 'student_and_tutor' },
  { label: 'Aluno + empresa', value: 'student_and_company' },
  { label: 'Tutor + empresa', value: 'tutor_and_company' },
  { label: 'Todos', value: 'all' },
  { label: 'Outro', value: 'other' }
]

export const followUpVisibilityOptions = [
  { label: 'Interno escola', value: 'internal_school' },
  { label: 'Partilhado com aluno', value: 'shared_student' },
  { label: 'Partilhado com empresa/tutor', value: 'shared_company' },
  { label: 'Partilhado com todos', value: 'shared_all' }
]

function labelFromOptions(options: Array<{ label: string, value: string }>, value?: string | null) {
  return options.find(item => item.value === value)?.label || '—'
}

export function followUpContactTypeLabel(value?: string | null) {
  return labelFromOptions(followUpContactTypeOptions, value)
}

export function followUpParticipantLabel(value?: string | null) {
  return labelFromOptions(followUpParticipantOptions, value)
}

export function followUpVisibilityLabel(value?: string | null) {
  return labelFromOptions(followUpVisibilityOptions, value)
}

export function followUpVisibilityColor(value?: string | null) {
  if (value === 'internal_school') return 'neutral'
  if (value === 'shared_all') return 'success'
  return 'info'
}

export async function fetchAssignmentFollowUpRecords(
  token: string,
  assignmentId: number | string,
  actingContext?: string,
  includeArchived = false
) {
  const suffix = includeArchived ? '?include_archived=true' : ''
  return httpRequest<InternshipFollowUpRecord[]>(`/api/assignments/${assignmentId}/follow-up-records/${suffix}`, {
    token,
    actingContext
  })
}

export async function createAssignmentFollowUpRecord(
  token: string,
  assignmentId: number | string,
  payload: InternshipFollowUpRecordPayload,
  actingContext?: string
) {
  return httpRequest<InternshipFollowUpRecord>(`/api/assignments/${assignmentId}/follow-up-records/`, {
    method: 'POST',
    token,
    actingContext,
    body: payload
  })
}

export async function updateAssignmentFollowUpRecord(
  token: string,
  recordId: number | string,
  payload: Partial<InternshipFollowUpRecordPayload>,
  actingContext?: string
) {
  return httpRequest<InternshipFollowUpRecord>(`/api/assignment-follow-up-records/${recordId}/`, {
    method: 'PATCH',
    token,
    actingContext,
    body: payload
  })
}

export async function deleteAssignmentFollowUpRecord(
  token: string,
  recordId: number | string,
  actingContext?: string,
  archiveReason?: string
) {
  return httpRequest<void>(`/api/assignment-follow-up-records/${recordId}/`, {
    method: 'DELETE',
    token,
    actingContext,
    body: archiveReason ? { archive_reason: archiveReason } : undefined
  })
}
