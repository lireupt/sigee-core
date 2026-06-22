import { extractApiErrorMessage } from '../lib/apiError'
import { httpRequest } from '../lib/http'
import { getCachedRequest, invalidateRequestCache } from './requestCache'

const PLATFORM_CONTEXT_TTL_MS = 10_000
const INSTITUTION_PROFILE_TTL_MS = 30_000
const SCHOOL_YEARS_TTL_MS = 15_000

export type PlatformContext = {
  active_school_year?: {
    id?: number
    code?: string
    starts_on?: string
    ends_on?: string
    status?: string
  } | null
  has_active_school_year?: boolean
  requires_setup?: boolean
  setup_message?: string
}

export type SchoolYear = {
  id: number
  code: string
  starts_on: string
  ends_on: string
  status: string
}

export type SchoolYearForm = {
  code: string
  starts_on: string
  ends_on: string
}

export type InstitutionProfile = {
  institution_name: string
  phone: string
  institutional_email: string
  address: string
  logo_url: string
  website: string
  updated_at?: string
}

export type PlatformAdminUser = {
  id: number
  name: string
  email: string
  role: string
}

export type PendingSuperDirectorInvite = {
  id: number
  email: string
  created_at?: string
  expires_at?: string
  created_by_email?: string
}

export type SuperDirectorListResponse = {
  users: PlatformAdminUser[]
  pending_invites: PendingSuperDirectorInvite[]
}

export type DomainEventItem = {
  id?: number | string
  occurred_at?: string
  event_type?: string
  actor_name?: string
  actor_email?: string
  actor?: string
  scope_school_year_label?: string
  scope_course_label?: string
  entity_type?: string
  entity_id?: string | number
}

type AuditResponse = {
  count?: number
  next?: string | null
  previous?: string | null
  results?: DomainEventItem[]
}

export function summarizePlatformAdminError(caught: unknown, fallback: string) {
  return extractApiErrorMessage(caught, fallback)
}

export function normalizeSchoolYearStatus(value?: string | null) {
  return String(value || '').trim().toLowerCase()
}

export function schoolYearStatusLabel(value?: string | null) {
  const normalized = normalizeSchoolYearStatus(value)

  if (normalized === 'active') return 'Ativo'
  if (normalized === 'planned') return 'Planeado'
  if (normalized === 'closed') return 'Fechado'

  return value || 'Por definir'
}

export function canEditSchoolYear(item: Partial<SchoolYear> | null | undefined) {
  return normalizeSchoolYearStatus(item?.status) === 'planned'
}

export function canActivateSchoolYear(item: Partial<SchoolYear> | null | undefined) {
  return normalizeSchoolYearStatus(item?.status) === 'planned'
}

export function canCloseSchoolYear(item: Partial<SchoolYear> | null | undefined) {
  return normalizeSchoolYearStatus(item?.status) === 'active'
}

export function formatPlatformDate(value?: string | null) {
  if (!value) return '—'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleDateString('pt-PT')
}

export function formatPlatformDateTime(value?: string | null) {
  if (!value) return '—'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleString('pt-PT')
}

export function auditActorLabel(item: DomainEventItem) {
  return item.actor_name || item.actor_email || item.actor || 'Sistema'
}

export function platformRoleLabel(role?: string | null) {
  if (role === 'platform_admin') return 'Admin da Plataforma'
  if (role === 'super_director') return 'Super Diretor'
  if (role === 'director') return 'Diretor de Curso'
  if (role === 'student') return 'Aluno'
  if (role === 'company') return 'Empresa'
  return role || 'Perfil por definir'
}

export async function fetchPlatformContext(token: string) {
  return getCachedRequest(
    `platform-context:${token}`,
    () => httpRequest<PlatformContext>('/api/context/', { token }),
    PLATFORM_CONTEXT_TTL_MS
  )
}

export async function fetchInstitutionProfile(token?: string) {
  const scopedToken = token || 'public'
  return getCachedRequest(
    `institution-profile:${scopedToken}`,
    () => httpRequest<InstitutionProfile>('/api/institution-profile/', token ? { token } : {}),
    INSTITUTION_PROFILE_TTL_MS
  )
}

export async function updateInstitutionProfile(token: string, payload: Partial<InstitutionProfile>) {
  const response = await httpRequest<InstitutionProfile>('/api/institution-profile/', {
    method: 'PATCH',
    token,
    body: payload
  })

  invalidateRequestCache(['institution-profile:', 'platform-context:'])
  return response
}

export async function fetchSchoolYears(token: string) {
  const data = await getCachedRequest(
    `admin-school-years:${token}`,
    () => httpRequest<SchoolYear[]>('/api/administrator/school-years/', { token }),
    SCHOOL_YEARS_TTL_MS
  )
  return Array.isArray(data) ? data : []
}

export async function fetchPlatformAdmins(token: string) {
  const data = await httpRequest<PlatformAdminUser[]>('/api/admins/', { token })
  return Array.isArray(data) ? data : []
}

export async function searchPlatformUsers(token: string, query: string) {
  const params = new URLSearchParams({ q: query.trim() })
  const data = await httpRequest<PlatformAdminUser[]>(`/api/users/search/?${params.toString()}`, { token })
  return Array.isArray(data) ? data : []
}

export async function grantPlatformAdmin(token: string, userId: number) {
  return httpRequest('/api/admins/grant/', {
    method: 'POST',
    token,
    body: { user_id: userId, confirm: 'CONFIRMAR' }
  })
}

export async function revokePlatformAdmin(token: string, userId: number) {
  return httpRequest('/api/admins/revoke/', {
    method: 'POST',
    token,
    body: { user_id: userId, confirm: 'CONFIRMAR' }
  })
}

export async function fetchPlatformSuperDirectors(token: string) {
  const data = await httpRequest<SuperDirectorListResponse>('/api/administrator/super-directors/', { token })
  return {
    users: Array.isArray(data.users) ? data.users : [],
    pending_invites: Array.isArray(data.pending_invites) ? data.pending_invites : []
  }
}

export async function grantSuperDirector(token: string, userId: number) {
  return httpRequest('/api/administrator/super-directors/grant/', {
    method: 'POST',
    token,
    body: { user_id: userId, confirm: 'CONFIRMAR' }
  })
}

export async function inviteSuperDirector(token: string, email: string) {
  return httpRequest('/api/administrator/super-directors/invite/', {
    method: 'POST',
    token,
    body: { email }
  })
}

export async function createSchoolYear(token: string, payload: SchoolYearForm) {
  const response = await httpRequest<SchoolYear>('/api/administrator/school-years/', {
    method: 'POST',
    token,
    body: payload
  })

  invalidateRequestCache(['admin-school-years:', 'platform-context:', 'available-school-years:'])
  return response
}

export async function updateSchoolYear(token: string, id: number, payload: SchoolYearForm) {
  const response = await httpRequest<SchoolYear>(`/api/administrator/school-years/${id}/`, {
    method: 'PATCH',
    token,
    body: payload
  })

  invalidateRequestCache(['admin-school-years:', 'platform-context:', 'available-school-years:'])
  return response
}

export async function activateSchoolYear(token: string, id: number) {
  const response = await httpRequest(`/api/administrator/school-years/${id}/activate/`, {
    method: 'POST',
    token
  })

  invalidateRequestCache(['admin-school-years:', 'platform-context:', 'available-school-years:'])
  return response
}

export async function closeSchoolYear(token: string, id: number) {
  const response = await httpRequest(`/api/administrator/school-years/${id}/close/`, {
    method: 'POST',
    token
  })

  invalidateRequestCache(['admin-school-years:', 'platform-context:', 'available-school-years:'])
  return response
}

export async function fetchAuditEvents(
  token: string,
  params: Record<string, string | number | undefined>
) {
  const query = new URLSearchParams()

  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return
    query.set(key, String(value))
  })

  const path = query.size > 0 ? `/api/domain-events/?${query.toString()}` : '/api/domain-events/'
  const data = await httpRequest<AuditResponse | DomainEventItem[]>(path, { token })

  if (Array.isArray(data)) {
    return {
      items: data,
      count: data.length,
      next: null,
      previous: null
    }
  }

  return {
    items: Array.isArray(data.results) ? data.results : [],
    count: typeof data.count === 'number' ? data.count : 0,
    next: data.next ?? null,
    previous: data.previous ?? null
  }
}
