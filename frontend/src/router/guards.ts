import { fetchCompanyStatus } from '../utils/companyArea'
import { resolveCompanyAreaNavigation } from '../utils/companyAccess'
import { resolvePostLoginPath } from '../utils/identity'
import { resolveNotificationsRoute } from '../utils/notificationRoutes'

type AuthStoreLike = {
  state: {
    bootstrapped: boolean
    selectedContext: string | null
    role: string | null
    actualRole: string | null
    accessToken: string | null
    contextScopeSummary: {
      has_scope?: boolean
    } | null
  }
  isAuthenticated: { value: boolean }
  appRole: { value: string | null }
  bootstrapAuth: () => Promise<boolean>
  syncSelectedContext: () => string | null
}

type RouteGuardTarget = {
  path: string
  matched: Array<{ meta: Record<string, unknown> }>
}

export async function resolveRouteGuardNavigation(
  to: RouteGuardTarget,
  auth: AuthStoreLike,
  fetchCompanyStatusFn = fetchCompanyStatus
) {
  const isPublic = to.matched.some(record => record.meta.public === true)
  const requiresAuth = to.matched.some(record => record.meta.requiresAuth === true) || !isPublic
  const guestOnly = to.matched.some(record => record.meta.guestOnly === true)
  const inviteContext = to.matched.some(record => record.meta.inviteContext === true)
  const companyOnly = to.matched.some(record => record.meta.companyOnly === true)
  const directorOnly = to.matched.some(record => record.meta.directorOnly === true)
  const platformAdminOnly = to.matched.some(record => record.meta.platformAdminOnly === true)
  const superDirectorOnly = to.matched.some(record => record.meta.superDirectorOnly === true)
  const tutorOnly = to.matched.some(record => record.meta.tutorOnly === true)

  if (!auth.state.bootstrapped) {
    await auth.bootstrapAuth()
  }

  if (guestOnly && auth.isAuthenticated.value && !inviteContext) {
    return resolvePostLoginPath({
      selectedContext: auth.state.selectedContext,
      role: auth.state.role,
      actualRole: auth.state.actualRole
    })
  }

  if (requiresAuth && !auth.isAuthenticated.value) {
    return '/'
  }

  auth.syncSelectedContext()

  if (to.path === '/dashboard') {
    return resolvePostLoginPath({
      selectedContext: auth.state.selectedContext,
      role: auth.state.role,
      actualRole: auth.state.actualRole
    })
  }

  if (to.path === '/notifications') {
    return resolveNotificationsRoute(auth.appRole.value)
  }

  if (directorOnly && !['director', 'course_director'].includes(auth.appRole.value || '')) {
    return resolvePostLoginPath({
      selectedContext: auth.state.selectedContext,
      role: auth.state.role,
      actualRole: auth.state.actualRole
    })
  }

  if (platformAdminOnly && auth.appRole.value !== 'platform_admin') {
    return resolvePostLoginPath({
      selectedContext: auth.state.selectedContext,
      role: auth.state.role,
      actualRole: auth.state.actualRole
    })
  }

  if (superDirectorOnly && auth.appRole.value !== 'super_director') {
    return resolvePostLoginPath({
      selectedContext: auth.state.selectedContext,
      role: auth.state.role,
      actualRole: auth.state.actualRole
    })
  }

  if (auth.appRole.value === 'director' || auth.appRole.value === 'course_director') {
    const isDirectorArea = to.path.startsWith('/director')
    const isPublicRoute = to.matched.some(record => record.meta.public === true)

    if (!isDirectorArea && !isPublicRoute) {
      return '/director/dashboard'
    }

    // No redirect when scope is missing: pages render a contextual waiting
    // message via ``useDirectorOperationalState`` so DCs can still navigate
    // the menu (preference for test environments).
  }

  if (auth.appRole.value === 'platform_admin') {
    const isAdminArea = to.path.startsWith('/administrator')
    const isPublicRoute = to.matched.some(record => record.meta.public === true)

    if (!isAdminArea && !isPublicRoute) {
      return '/administrator/dashboard'
    }
  }

  if (auth.appRole.value === 'super_director') {
    const isSuperDirectorArea = to.path.startsWith('/super-director')
    const isPublicRoute = to.matched.some(record => record.meta.public === true)

    if (!isSuperDirectorArea && !isPublicRoute) {
      return '/super-director/dashboard'
    }
  }

  if (auth.appRole.value === 'company') {
    const isCompanyArea = to.path.startsWith('/company')
    const isPublicRoute = to.matched.some(record => record.meta.public === true)

    if (!isCompanyArea && !isPublicRoute) {
      return '/company/dashboard'
    }
  }

  if (auth.appRole.value === 'company_tutor') {
    const isTutorArea = to.path.startsWith('/tutor')
    const isPublicRoute = to.matched.some(record => record.meta.public === true)

    if (!isTutorArea && !isPublicRoute) {
      return '/tutor/dashboard'
    }
  }

  if (tutorOnly && auth.appRole.value !== 'company_tutor') {
    return resolvePostLoginPath({
      selectedContext: auth.state.selectedContext,
      role: auth.state.role,
      actualRole: auth.state.actualRole
    })
  }

  if (companyOnly) {
    if (auth.appRole.value !== 'company' || !auth.state.accessToken) {
      return '/company/login'
    }

    try {
      const companyStatus = await fetchCompanyStatusFn(auth.state.accessToken)
      return resolveCompanyAreaNavigation(to.path, companyStatus)
    } catch {
      return '/company/login'
    }
  }

  return true
}
