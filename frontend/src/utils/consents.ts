import { httpRequest } from '../lib/http'

export type PendingConsent = {
  id: number
  code: string
  title: string
  description: string
  content: string
  version: string
}

export type PendingConsentsResponse = {
  has_pending_required_consents: boolean
  pending_required_consents: PendingConsent[]
  requires_blocking_modal: boolean
  requires_consent_modal?: boolean
  can_access_operational_area?: boolean
  student_guardian_consent_status?: string | null
}

export type AcceptedConsent = {
  id: number
  acceptance_id: number
  code: string
  title: string
  description: string
  content: string
  version: string
  accepted_at: string
}

export type ProfileConsentsResponse = {
  accepted: AcceptedConsent[]
  pending: PendingConsent[]
}

export type StudentResearchConsent = {
  exists?: boolean
  status: string
  status_display?: string
  guardian_name?: string
  guardian_email?: string
  guardian_phone?: string
  consent_method?: string
  consent_method_display?: string
  document_file?: string | null
  document_filename?: string | null
  collected_by?: { id: number; name: string; email: string } | null
  collected_at?: string | null
  notes?: string
  informative_text?: string
  blocks_access?: boolean
  student?: { id: number; name: string; email: string }
}

export function fetchPendingConsents() {
  return httpRequest<PendingConsentsResponse>('/api/consents/pending/')
}

export function acceptConsent(id: number) {
  return httpRequest<PendingConsentsResponse>(`/api/consents/${id}/accept/`, { method: 'POST', body: {} })
}

export function fetchProfileConsents() {
  return httpRequest<ProfileConsentsResponse>('/api/profile/consents/')
}

export function fetchStudentResearchConsent(studentId: number) {
  return httpRequest<StudentResearchConsent>(`/api/students/${studentId}/research-consent/`)
}

export function saveStudentResearchConsent(
  studentId: number,
  payload: Record<string, unknown>,
  file?: File | null
) {
  if (file) {
    const form = new FormData()
    Object.entries(payload).forEach(([key, value]) => {
      if (value !== undefined && value !== null) {
        form.append(key, String(value))
      }
    })
    form.append('document_file', file)
    return httpRequest<StudentResearchConsent>(`/api/students/${studentId}/research-consent/`, {
      method: 'PATCH',
      body: form
    })
  }

  return httpRequest<StudentResearchConsent>(`/api/students/${studentId}/research-consent/`, {
    method: 'PATCH',
    body: payload
  })
}
