export type IdentityPayload = {
  role?: string | null
  effective_role?: string | null
  email?: string | null
  first_name?: string | null
  last_name?: string | null
  full_name?: string | null
  company_name?: string | null
  picture?: string | null
  is_superuser?: boolean
  identity_type?: string | null
  preferred_staff_context?: string | null
  available_responsibilities?: Array<{
    code?: string | null
    label?: string | null
    has_scope?: boolean
  }>
  allowed_contexts?: Array<{
    code?: string | null
    label?: string | null
    default_route?: string | null
  }>
  active_context?: {
    code?: string | null
    label?: string | null
    default_route?: string | null
    source?: string | null
  } | null
  context_scope_summary?: {
    school_year?: string | null
    course_ids?: number[]
    group_ids?: number[]
    has_scope?: boolean
  } | null
  director_operational_state?: DirectorOperationalStatePayload | null
  has_pending_required_consents?: boolean
  pending_required_consents?: PendingConsentPayload[]
  pending_required_consents_count?: number
  requires_consent_modal?: boolean
  requires_blocking_modal?: boolean
  can_access_operational_area?: boolean
  student_guardian_consent_status?: string | null
}

export type PendingConsentPayload = {
  id?: number
  code?: string | null
  title?: string | null
  description?: string | null
  content?: string | null
  version?: string | null
}

export type ConsentState = {
  hasPendingRequiredConsents: boolean
  pendingRequiredConsents: Array<{
    id: number
    code: string
    title: string
    description: string
    content: string
    version: string
  }>
  pendingRequiredConsentsCount: number
  requiresConsentModal: boolean
  canAccessOperationalArea: boolean
  studentGuardianConsentStatus: string | null
}

export type DirectorWaitingReason =
  | 'no_course_scope'
  | 'no_class_scope'
  | 'director_inactive'
  | null

export type DirectorOperationalStatePayload = {
  has_director_identity?: boolean
  has_course_scope?: boolean
  has_class_scope?: boolean
  assigned_courses?: Array<{ id: number; code?: string; name?: string }>
  assigned_class_groups?: Array<{
    id: number
    code?: string
    label?: string
    course_id?: number
    curricular_year?: number
  }>
  can_manage_students?: boolean
  can_manage_assignments?: boolean
  can_manage_daily_logs?: boolean
  can_manage_companies?: boolean
  waiting_reason?: DirectorWaitingReason
}

export type DirectorOperationalState = {
  hasDirectorIdentity: boolean
  hasCourseScope: boolean
  hasClassScope: boolean
  assignedCourses: Array<{ id: number; code: string; name: string }>
  assignedClassGroups: Array<{
    id: number
    code: string
    label: string
    courseId: number | null
    curricularYear: number | null
  }>
  canManageStudents: boolean
  canManageAssignments: boolean
  canManageDailyLogs: boolean
  canManageCompanies: boolean
  waitingReason: DirectorWaitingReason
}

export type ResolvedIdentity = {
  actualRole: string | null
  effectiveRole: string | null
  userEmail: string | null
  firstName: string | null
  lastName: string | null
  fullName: string | null
  companyName: string | null
  picture: string | null
  isSuperuser: boolean
  identityType: string | null
  preferredStaffContext: string | null
  availableResponsibilities: Array<{
    code: string
    label: string
    hasScope: boolean
  }>
  allowedContexts: Array<{
    code: string
    label: string
    defaultRoute: string
  }>
  activeContext: {
    code: string
    label: string
    defaultRoute: string
    source: string
  } | null
  contextScopeSummary: {
    school_year?: string | null
    course_ids?: number[]
    group_ids?: number[]
    has_scope?: boolean
  } | null
  directorOperationalState: DirectorOperationalState | null
  consentState: ConsentState
}

type ContextPayloadEntry = NonNullable<NonNullable<IdentityPayload['allowed_contexts']>[number]>
type ResponsibilityPayloadEntry = NonNullable<NonNullable<IdentityPayload['available_responsibilities']>[number]>
type ActiveContextPayload = NonNullable<IdentityPayload['active_context']>

const STAFF_CONTEXT_CODES = ['director', 'super_director']

function normalizeValue(value: unknown) {
  return String(value || '').trim().toLowerCase()
}

function normalizeContextEntry(entry?: ContextPayloadEntry | ActiveContextPayload | null) {
  const code = normalizeValue(entry?.code)
  if (!code) return null

  return {
    code,
    label: entry?.label || code,
    defaultRoute: entry?.default_route || ''
  }
}

function normalizeResponsibilityEntry(entry?: ResponsibilityPayloadEntry | null) {
  const code = normalizeValue(entry?.code)
  if (!code) return null

  return {
    code,
    label: entry?.label || code,
    hasScope: entry?.has_scope === true
  }
}

function normalizeActiveContext(entry: IdentityPayload['active_context']) {
  const normalized = normalizeContextEntry(entry)
  if (!normalized) return null

  return {
    ...normalized,
    source: entry?.source || ''
  }
}

export function getLegacyContextFallback(input: { role?: string | null, actualRole?: string | null } = {}) {
  const fallback = normalizeValue(input.actualRole || input.role)
  return STAFF_CONTEXT_CODES.includes(fallback) ? fallback : ''
}

export function getAllowedContextCodes(input: {
  allowedContexts?: Array<{ code?: string | null }>
  role?: string | null
  actualRole?: string | null
} = {}) {
  const codes = (Array.isArray(input.allowedContexts) ? input.allowedContexts : [])
    .map(entry => normalizeValue(entry?.code))
    .filter(Boolean)

  if (codes.length) {
    return [...new Set(codes)]
  }

  const fallback = getLegacyContextFallback({ role: input.role, actualRole: input.actualRole })
  return fallback ? [fallback] : []
}

export function resolveSelectedContext(input: {
  selectedContext?: string | null
  activeContext?: { code?: string | null } | null
  allowedContexts?: Array<{ code?: string | null }>
  role?: string | null
  actualRole?: string | null
} = {}) {
  const allowedCodes = getAllowedContextCodes({
    allowedContexts: input.allowedContexts,
    role: input.role,
    actualRole: input.actualRole
  })
  const normalizedSelected = normalizeValue(input.selectedContext)
  if (normalizedSelected && allowedCodes.includes(normalizedSelected)) return normalizedSelected

  const normalizedActive = normalizeValue(input.activeContext?.code)
  if (normalizedActive && allowedCodes.includes(normalizedActive)) return normalizedActive

  const fallback = getLegacyContextFallback({ role: input.role, actualRole: input.actualRole })
  if (fallback && allowedCodes.includes(fallback)) return fallback

  return allowedCodes[0] || null
}

function normalizeDirectorOperationalState(
  payload: DirectorOperationalStatePayload | null | undefined
): DirectorOperationalState | null {
  if (!payload) return null
  const assignedCourses = Array.isArray(payload.assigned_courses)
    ? payload.assigned_courses.map(item => ({
        id: Number(item?.id),
        code: String(item?.code ?? ''),
        name: String(item?.name ?? '')
      })).filter(item => Number.isFinite(item.id))
    : []
  const assignedClassGroups = Array.isArray(payload.assigned_class_groups)
    ? payload.assigned_class_groups.map(item => ({
        id: Number(item?.id),
        code: String(item?.code ?? ''),
        label: String(item?.label ?? item?.code ?? ''),
        courseId: typeof item?.course_id === 'number' ? item.course_id : null,
        curricularYear: typeof item?.curricular_year === 'number' ? item.curricular_year : null
      })).filter(item => Number.isFinite(item.id))
    : []
  const waiting = payload.waiting_reason ?? null
  return {
    hasDirectorIdentity: payload.has_director_identity === true,
    hasCourseScope: payload.has_course_scope === true,
    hasClassScope: payload.has_class_scope === true,
    assignedCourses,
    assignedClassGroups,
    canManageStudents: payload.can_manage_students === true,
    canManageAssignments: payload.can_manage_assignments === true,
    canManageDailyLogs: payload.can_manage_daily_logs === true,
    canManageCompanies: payload.can_manage_companies === true,
    waitingReason: waiting as DirectorWaitingReason
  }
}

export function normalizeConsentState(payload: IdentityPayload = {}): ConsentState {
  const pending = (Array.isArray(payload.pending_required_consents) ? payload.pending_required_consents : [])
    .map(entry => ({
      id: Number(entry?.id),
      code: String(entry?.code ?? ''),
      title: String(entry?.title ?? ''),
      description: String(entry?.description ?? ''),
      content: String(entry?.content ?? ''),
      version: String(entry?.version ?? '')
    }))
    .filter(entry => Number.isFinite(entry.id))

  return {
    hasPendingRequiredConsents: payload.has_pending_required_consents === true,
    pendingRequiredConsents: pending,
    pendingRequiredConsentsCount:
      typeof payload.pending_required_consents_count === 'number'
        ? payload.pending_required_consents_count
        : pending.length,
    requiresConsentModal: payload.requires_consent_modal === true,
    // Default to true so a missing flag never accidentally blocks the UI.
    canAccessOperationalArea: payload.can_access_operational_area !== false,
    studentGuardianConsentStatus: payload.student_guardian_consent_status ?? null
  }
}

export function normalizeIdentityPayload(payload: IdentityPayload = {}): ResolvedIdentity {
  return {
    actualRole: payload.role ?? null,
    effectiveRole: payload.effective_role ?? payload.role ?? null,
    userEmail: payload.email ?? null,
    firstName: payload.first_name ?? null,
    lastName: payload.last_name ?? null,
    fullName: payload.full_name ?? null,
    companyName: payload.company_name ?? null,
    picture: payload.picture ?? null,
    isSuperuser: payload.is_superuser === true,
    identityType: payload.identity_type ?? null,
    preferredStaffContext: normalizeValue(payload.preferred_staff_context) || null,
    availableResponsibilities: (Array.isArray(payload.available_responsibilities) ? payload.available_responsibilities : [])
      .map(entry => normalizeResponsibilityEntry(entry))
      .filter((entry): entry is NonNullable<typeof entry> => Boolean(entry)),
    allowedContexts: (Array.isArray(payload.allowed_contexts) ? payload.allowed_contexts : [])
      .map(entry => normalizeContextEntry(entry))
      .filter((entry): entry is NonNullable<typeof entry> => Boolean(entry)),
    activeContext: normalizeActiveContext(payload.active_context ?? null),
    contextScopeSummary: payload.context_scope_summary ?? null,
    directorOperationalState: normalizeDirectorOperationalState(payload.director_operational_state ?? null),
    consentState: normalizeConsentState(payload)
  }
}

export function resolveAppRole(input: {
  selectedContext?: string | null
  role?: string | null
  actualRole?: string | null
} = {}) {
  return input.selectedContext ?? input.actualRole ?? input.role ?? null
}

const ROLE_LABELS: Record<string, string> = {
  student: 'Aluno',
  director: 'Diretor de Curso',
  course_director: 'Diretor de Curso',
  super_director: 'Super Diretor',
  company: 'Empresa',
  company_tutor: 'Tutor da Empresa',
  platform_admin: 'Admin da Plataforma'
}

export function resolveRoleLabel(input: {
  selectedContext?: string | null
  role?: string | null
  actualRole?: string | null
  isSuperuser?: boolean
} = {}) {
  const role = resolveAppRole(input)

  if (role && ROLE_LABELS[role]) {
    return ROLE_LABELS[role]
  }

  if (!role && input.isSuperuser) {
    return ROLE_LABELS.platform_admin
  }

  if (!role) {
    return 'Perfil por definir'
  }

  return role
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (letter: string) => letter.toUpperCase())
}

export function resolveDisplayName(identity: Partial<ResolvedIdentity>) {
  const fullName = identity.fullName?.trim()
  if (fullName) {
    return fullName
  }

  const first = identity.firstName?.trim() ?? ''
  const last = identity.lastName?.trim() ?? ''
  const name = `${first} ${last}`.trim()
  if (name) {
    return name
  }

  return identity.companyName ?? identity.userEmail ?? 'Utilizador SIGEE'
}

export function resolvePostLoginPath(input: {
  selectedContext?: string | null
  role?: string | null
  actualRole?: string | null
} = {}) {
  const role = resolveAppRole(input)

  if (role === 'company') {
    return '/company/dashboard'
  }

  if (role === 'company_tutor') {
    return '/tutor/dashboard'
  }

  if (role === 'platform_admin') {
    return '/administrator/dashboard'
  }

  if (role === 'director' || role === 'course_director') {
    return '/director/dashboard'
  }

  if (role === 'super_director') {
    return '/super-director/dashboard'
  }

  if (role === 'student') {
    return '/student/dashboard'
  }

  return '/'
}

export function resolveProfilePath(role?: string | null) {
  if (role === 'company') return '/company/profile'
  if (role === 'company_tutor') return '/tutor/profile'
  if (role === 'platform_admin') return '/administrator/profile'
  if (role === 'super_director') return '/super-director/profile'
  if (role === 'director' || role === 'course_director') return '/director/profile'
  if (role === 'student') return '/student/profile'
  return '/'
}
