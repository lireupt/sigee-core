import { computed, reactive, readonly } from 'vue'
import { configureHttpAuthSession, httpRequest, HttpError } from '../lib/http'
import { fetchCompanyStatus } from '../utils/companyArea'
import {
  getAllowedContextCodes,
  normalizeIdentityPayload,
  resolveAppRole,
  resolveDisplayName,
  resolveSelectedContext,
  resolveRoleLabel,
  resolvePostLoginPath,
  type ConsentState,
  type DirectorOperationalState,
  type IdentityPayload
} from '../utils/identity'

const EMPTY_CONSENT_STATE: ConsentState = {
  hasPendingRequiredConsents: false,
  pendingRequiredConsents: [],
  pendingRequiredConsentsCount: 0,
  requiresConsentModal: false,
  canAccessOperationalArea: true,
  studentGuardianConsentStatus: null
}

type AuthState = {
  accessToken: string | null
  role: string | null
  actualRole: string | null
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
  selectedContext: string | null
  bootstrapped: boolean
  lastIdentitySyncAt: number
}

type LoginResponse = {
  access?: string
  user?: IdentityPayload
}

const state = reactive<AuthState>({
  accessToken: null,
  role: null,
  actualRole: null,
  userEmail: null,
  firstName: null,
  lastName: null,
  fullName: null,
  companyName: null,
  picture: null,
  isSuperuser: false,
  identityType: null,
  preferredStaffContext: null,
  availableResponsibilities: [],
  allowedContexts: [],
  activeContext: null,
  contextScopeSummary: null,
  directorOperationalState: null,
  consentState: { ...EMPTY_CONSENT_STATE },
  selectedContext: null,
  bootstrapped: false,
  lastIdentitySyncAt: 0
})

let bootstrapPromise: Promise<boolean> | null = null
let refreshPromise: Promise<string> | null = null
let identityPromise: Promise<boolean> | null = null

function syncSelectedContext(preferred?: string | null) {
  const resolved = resolveSelectedContext({
    selectedContext: preferred || state.selectedContext,
    activeContext: state.activeContext,
    allowedContexts: state.allowedContexts,
    role: state.role,
    actualRole: state.actualRole
  })

  state.selectedContext = resolved
  return resolved
}

async function setSelectedContext(code: string | null) {
  const resolved = resolveSelectedContext({
    selectedContext: code,
    activeContext: state.activeContext,
    allowedContexts: state.allowedContexts,
    role: state.role,
    actualRole: state.actualRole
  })

  if (!resolved || !getAllowedContextCodes({
    allowedContexts: state.allowedContexts,
    role: state.role,
    actualRole: state.actualRole
  }).includes(resolved)) {
    return false
  }

  const payload = await httpRequest<IdentityPayload>('/api/me/context-preference/', {
    method: 'POST',
    body: { preferred_staff_context: resolved },
    token: state.accessToken
  })

  applyIdentity(payload)
  return true
}

function setAuth(payload: {
  access?: string | null
  role?: string | null
  effectiveRole?: string | null
  email?: string | null
  firstName?: string | null
  lastName?: string | null
  fullName?: string | null
  companyName?: string | null
  picture?: string | null
  isSuperuser?: boolean
  identityType?: string | null
  preferredStaffContext?: string | null
  availableResponsibilities?: AuthState['availableResponsibilities']
  allowedContexts?: AuthState['allowedContexts']
  activeContext?: AuthState['activeContext']
  contextScopeSummary?: AuthState['contextScopeSummary']
  directorOperationalState?: AuthState['directorOperationalState']
  consentState?: AuthState['consentState']
}) {
  if (payload.access !== undefined) {
    state.accessToken = payload.access
  }

  if (payload.role !== undefined) {
    state.actualRole = payload.role
    state.role = payload.effectiveRole ?? payload.role
  } else if (payload.effectiveRole !== undefined) {
    state.role = payload.effectiveRole
  }

  if (payload.email !== undefined) state.userEmail = payload.email
  if (payload.firstName !== undefined) state.firstName = payload.firstName
  if (payload.lastName !== undefined) state.lastName = payload.lastName
  if (payload.fullName !== undefined) state.fullName = payload.fullName
  if (payload.companyName !== undefined) state.companyName = payload.companyName
  if (payload.picture !== undefined) state.picture = payload.picture
  if (payload.isSuperuser !== undefined) state.isSuperuser = payload.isSuperuser
  if (payload.identityType !== undefined) state.identityType = payload.identityType
  if (payload.preferredStaffContext !== undefined) state.preferredStaffContext = payload.preferredStaffContext
  if (payload.availableResponsibilities !== undefined) state.availableResponsibilities = payload.availableResponsibilities
  if (payload.allowedContexts !== undefined) state.allowedContexts = payload.allowedContexts
  if (payload.activeContext !== undefined) state.activeContext = payload.activeContext
  if (payload.contextScopeSummary !== undefined) state.contextScopeSummary = payload.contextScopeSummary
  if (payload.directorOperationalState !== undefined) state.directorOperationalState = payload.directorOperationalState
  if (payload.consentState !== undefined) state.consentState = payload.consentState
}

function applyIdentity(payload: IdentityPayload = {}) {
  const identity = normalizeIdentityPayload(payload)

  setAuth({
    role: identity.actualRole,
    effectiveRole: identity.effectiveRole,
    email: identity.userEmail,
    firstName: identity.firstName,
    lastName: identity.lastName,
    fullName: identity.fullName,
    companyName: identity.companyName,
    picture: identity.picture,
    isSuperuser: identity.isSuperuser,
    identityType: identity.identityType,
    preferredStaffContext: identity.preferredStaffContext,
    availableResponsibilities: identity.availableResponsibilities,
    allowedContexts: identity.allowedContexts,
    activeContext: identity.activeContext,
    contextScopeSummary: identity.contextScopeSummary,
    directorOperationalState: identity.directorOperationalState,
    consentState: identity.consentState
  })
  syncSelectedContext(identity.activeContext?.code || null)
}

function clearAuth() {
  state.accessToken = null
  state.role = null
  state.actualRole = null
  state.userEmail = null
  state.firstName = null
  state.lastName = null
  state.fullName = null
  state.companyName = null
  state.picture = null
  state.isSuperuser = false
  state.identityType = null
  state.preferredStaffContext = null
  state.availableResponsibilities = []
  state.allowedContexts = []
  state.activeContext = null
  state.contextScopeSummary = null
  state.directorOperationalState = null
  state.consentState = { ...EMPTY_CONSENT_STATE }
  state.selectedContext = null
  state.lastIdentitySyncAt = 0
}

async function refreshAccess() {
  if (refreshPromise) {
    return refreshPromise
  }

  refreshPromise = (async () => {
    try {
      const data = await httpRequest<{ access: string }>('/api/auth/refresh/', {
        method: 'POST',
        xsrf: true
      })

      setAuth({ access: data.access })
      return data.access
    } catch (error) {
      if (error instanceof HttpError && error.status === 429) {
        throw error
      }
      throw error
    } finally {
      refreshPromise = null
    }
  })()

  return refreshPromise
}

async function syncIdentity(options: { force?: boolean, maxAgeMs?: number } = {}) {
  if (!state.accessToken) {
    return false
  }

  const now = Date.now()
  const maxAgeMs = options.maxAgeMs ?? 30000
  const isFresh = !options.force && state.lastIdentitySyncAt > 0 && now - state.lastIdentitySyncAt < maxAgeMs

  if (isFresh) {
    return true
  }

  if (identityPromise) {
    return identityPromise
  }

  identityPromise = (async () => {
    try {
      const payload = await httpRequest<IdentityPayload>('/api/me/', {
        token: state.accessToken
      })

      applyIdentity(payload)
      state.lastIdentitySyncAt = Date.now()
      return true
    } catch (error) {
      if (error instanceof HttpError && [401, 403].includes(error.status)) {
        clearAuth()
      }
      throw error
    } finally {
      identityPromise = null
    }
  })()

  return identityPromise
}

async function bootstrapAuth() {
  if (state.bootstrapped) {
    return Boolean(state.accessToken)
  }

  if (bootstrapPromise) {
    return bootstrapPromise
  }

  bootstrapPromise = (async () => {
    try {
      await refreshAccess()
      await syncIdentity({ force: true })
      return true
    } catch {
      clearAuth()
      return false
    } finally {
      state.bootstrapped = true
      bootstrapPromise = null
    }
  })()

  return bootstrapPromise
}

async function loginWithGoogle(idToken: string) {
  const data = await httpRequest<LoginResponse>('/dj-rest-auth/google/', {
    method: 'POST',
    body: { id_token: idToken }
  })

  const user = data.user ?? {}
  const identity = normalizeIdentityPayload(user)

  setAuth({
    access: data.access ?? null,
    role: identity.actualRole,
    effectiveRole: identity.effectiveRole,
    email: identity.userEmail,
    firstName: identity.firstName,
    lastName: identity.lastName,
    fullName: identity.fullName,
    companyName: identity.companyName,
    picture: identity.picture,
    isSuperuser: identity.isSuperuser,
    identityType: identity.identityType,
    preferredStaffContext: identity.preferredStaffContext,
    availableResponsibilities: identity.availableResponsibilities,
    allowedContexts: identity.allowedContexts,
    activeContext: identity.activeContext,
    contextScopeSummary: identity.contextScopeSummary,
    directorOperationalState: identity.directorOperationalState,
    consentState: identity.consentState
  })
  syncSelectedContext(identity.activeContext?.code || null)
  await syncIdentity({ force: true })

  state.bootstrapped = true
  return resolvePostLoginPath({
    selectedContext: state.selectedContext,
    role: state.role,
    actualRole: state.actualRole
  })
}

async function loginBusiness(email: string, password: string) {
  const normalizedEmail = String(email || '').trim().toLowerCase()
  const data = await httpRequest<LoginResponse>('/api/auth/business/login/', {
    method: 'POST',
    body: { email: normalizedEmail, password }
  })

  const user = data.user ?? {}
  const identity = normalizeIdentityPayload(user)
  const resolvedRole = identity.actualRole ?? 'company'

  setAuth({
    access: data.access ?? null,
    role: resolvedRole,
    effectiveRole: identity.effectiveRole ?? resolvedRole,
    email: identity.userEmail ?? normalizedEmail,
    firstName: identity.firstName,
    lastName: identity.lastName,
    fullName: identity.fullName,
    companyName: identity.companyName,
    isSuperuser: identity.isSuperuser,
    identityType: identity.identityType,
    preferredStaffContext: identity.preferredStaffContext,
    availableResponsibilities: identity.availableResponsibilities,
    allowedContexts: identity.allowedContexts,
    activeContext: identity.activeContext,
    contextScopeSummary: identity.contextScopeSummary,
    directorOperationalState: identity.directorOperationalState,
    consentState: identity.consentState
  })
  syncSelectedContext(identity.activeContext?.code || null)
  await syncIdentity({ force: true })

  state.bootstrapped = true

  if ((state.actualRole ?? resolvedRole) === 'company') {
    try {
      const companyStatus = await fetchCompanyStatus(state.accessToken as string)
      const hasProfile = String(companyStatus.status || '').trim().length > 0
      if (!hasProfile || companyStatus.profile_completed !== true) {
        return '/company/onboarding'
      }
    } catch {
      return '/company/onboarding'
    }
  }

  return resolvePostLoginPath({
    selectedContext: state.selectedContext,
    role: state.role ?? resolvedRole,
    actualRole: state.actualRole ?? resolvedRole
  })
}

async function requestBusinessPasswordReset(email: string) {
  await httpRequest('/api/auth/business/password/reset/', {
    method: 'POST',
    body: { email }
  })
}

async function confirmBusinessPasswordReset(payload: {
  uid: string
  token: string
  password1: string
  password2: string
}) {
  return httpRequest('/api/auth/business/password/reset/confirm/', {
    method: 'POST',
    body: payload
  })
}

async function logout() {
  try {
    await httpRequest('/api/auth/logout/', {
      method: 'POST',
      xsrf: true,
      token: state.accessToken
    })
  } catch {
    // Local cleanup still needs to happen if the backend logout fails.
  } finally {
    clearAuth()
    state.bootstrapped = true
    if (window.google?.accounts?.id) {
      window.google.accounts.id.disableAutoSelect()
    }
  }
}

const authStore = {
  state: readonly(state),
  appRole: computed(() => resolveAppRole({
    selectedContext: state.selectedContext,
    role: state.role,
    actualRole: state.actualRole
  })),
  roleLabel: computed(() => resolveRoleLabel({
    selectedContext: state.selectedContext,
    role: state.role,
    actualRole: state.actualRole,
    isSuperuser: state.isSuperuser
  })),
  isAuthenticated: computed(() => Boolean(state.accessToken)),
  displayName: computed(() => resolveDisplayName(state)),
  consentState: computed(() => state.consentState),
  requiresConsentModal: computed(() => state.consentState.requiresConsentModal === true),
  canAccessOperationalArea: computed(() => state.consentState.canAccessOperationalArea !== false),
  studentGuardianConsentStatus: computed(() => state.consentState.studentGuardianConsentStatus),
  hasMultipleContexts: computed(() => (state.allowedContexts || []).length > 1),
  selectedContextEntry: computed(() =>
    (state.allowedContexts || []).find(entry => entry.code === state.selectedContext) || state.activeContext || null
  ),
  setAuth,
  applyIdentity,
  clearAuth,
  refreshAccess,
  syncIdentity,
  syncSelectedContext,
  setSelectedContext,
  bootstrapAuth,
  loginWithGoogle,
  loginBusiness,
  loginCompany: loginBusiness,
  requestBusinessPasswordReset,
  confirmBusinessPasswordReset,
  requestCompanyPasswordReset: requestBusinessPasswordReset,
  confirmCompanyPasswordReset: confirmBusinessPasswordReset,
  logout
}

configureHttpAuthSession({
  getAccessToken: () => state.accessToken,
  getSelectedContext: () => state.selectedContext,
  refreshAccess,
  clearAuth
})

export function useAuthStore() {
  return authStore
}
