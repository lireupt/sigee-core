import { describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { resolveRouteGuardNavigation } from '../src/router/guards'
import { resolvePostLoginPath, resolveProfilePath } from '../src/utils/identity'
import { resolveNotificationsRoute } from '../src/utils/notificationRoutes'

type Role = 'student' | 'director' | 'course_director' | 'super_director' | 'company' | 'platform_admin'

const roleCases: Array<[Role, string, string, string]> = [
  ['student', '/student/dashboard', '/student/notifications', '/student/profile'],
  ['director', '/director/dashboard', '/director/notifications', '/director/profile'],
  ['course_director', '/director/dashboard', '/director/notifications', '/director/profile'],
  ['super_director', '/super-director/dashboard', '/super-director/notifications', '/super-director/profile'],
  ['company', '/company/dashboard', '/company/notifications', '/company/profile'],
  ['platform_admin', '/administrator/dashboard', '/', '/administrator/profile']
]

function matched(meta: Record<string, unknown> = {}) {
  return [{ meta }]
}

function makeAuth(role: Role) {
  return {
    state: {
      bootstrapped: true,
      selectedContext: null,
      role,
      actualRole: role,
      accessToken: 'token'
    },
    isAuthenticated: { value: true },
    appRole: { value: role },
    bootstrapAuth: vi.fn(async () => true),
    syncSelectedContext: vi.fn(() => null)
  }
}

describe('role route guardrails', () => {
  it.each(roleCases)('redirects /dashboard for %s', async (role, dashboardPath) => {
    await expect(resolveRouteGuardNavigation(
      { path: '/dashboard', matched: matched({ requiresAuth: true }) },
      makeAuth(role)
    )).resolves.toBe(dashboardPath)
    expect(resolvePostLoginPath({ role, actualRole: role })).toBe(dashboardPath)
  })

  it.each(roleCases)('redirects /notifications for %s', async (role, _dashboardPath, notificationsPath) => {
    await expect(resolveRouteGuardNavigation(
      { path: '/notifications', matched: matched({ requiresAuth: true }) },
      makeAuth(role)
    )).resolves.toBe(notificationsPath)
    expect(resolveNotificationsRoute(role)).toBe(notificationsPath)
  })

  it.each(roleCases)('keeps %s profile route isolated', async (role, dashboardPath, _notificationsPath, profilePath) => {
    const auth = makeAuth(role)
    await expect(resolveRouteGuardNavigation(
      { path: profilePath, matched: matched({ requiresAuth: true }) },
      auth
    )).resolves.toBe(true)
    expect(resolveProfilePath(role)).toBe(profilePath)

    const blockedPath = role === 'student' ? '/director/profile' : '/student/profile'
    const blockedMeta = role === 'student' ? { requiresAuth: true, directorOnly: true } : { requiresAuth: true }
    await expect(resolveRouteGuardNavigation(
      { path: blockedPath, matched: matched(blockedMeta) },
      auth
    )).resolves.toBe(dashboardPath)
  })

  it('blocks role-specific layouts for the wrong authenticated role', async () => {
    await expect(resolveRouteGuardNavigation(
      { path: '/director/dashboard', matched: matched({ requiresAuth: true, directorOnly: true }) },
      makeAuth('student')
    )).resolves.toBe('/student/dashboard')

    await expect(resolveRouteGuardNavigation(
      { path: '/super-director/dashboard', matched: matched({ requiresAuth: true, superDirectorOnly: true }) },
      makeAuth('director')
    )).resolves.toBe('/director/dashboard')

    await expect(resolveRouteGuardNavigation(
      { path: '/administrator/dashboard', matched: matched({ requiresAuth: true, platformAdminOnly: true }) },
      makeAuth('company')
    )).resolves.toBe('/company/dashboard')
  })

  it('keeps platform administrator users under the administrator frontend namespace', async () => {
    await expect(resolveRouteGuardNavigation(
      { path: '/administrator/dashboard', matched: matched({ requiresAuth: true, platformAdminOnly: true }) },
      makeAuth('platform_admin')
    )).resolves.toBe(true)

    await expect(resolveRouteGuardNavigation(
      { path: '/student/dashboard', matched: matched({ requiresAuth: true }) },
      makeAuth('platform_admin')
    )).resolves.toBe('/administrator/dashboard')
  })

  it('does not render removed template routes', async () => {
    const routerSource = readFileSync(resolve(__dirname, '../src/main.ts'), 'utf8')

    expect(routerSource).toContain("path: '/settings/:pathMatch(.*)*'")
    expect(routerSource).toContain("redirect: '/dashboard'")
    expect(routerSource).not.toContain("import('./pages/settings")
    expect(routerSource).not.toContain("path: '/perfil'")

    await expect(resolveRouteGuardNavigation(
      { path: '/dashboard', matched: matched({ requiresAuth: true }) },
      makeAuth('student')
    )).resolves.toBe('/student/dashboard')

    await expect(resolveRouteGuardNavigation(
      { path: '/', matched: matched({ public: true, guestOnly: true }) },
      makeAuth('student')
    )).resolves.toBe('/student/dashboard')
  })

  it('declares administrator routes without admin compatibility redirects and renders the frontend 404 page', () => {
    const routerSource = readFileSync(resolve(__dirname, '../src/main.ts'), 'utf8')
    const notFoundSource = readFileSync(resolve(__dirname, '../src/pages/not-found.vue'), 'utf8')

    expect(routerSource).toContain("path: '/administrator'")
    expect(routerSource).toContain("const NotFoundPage = () => import('./pages/not-found.vue')")
    expect(routerSource).toContain("path: '/:pathMatch(.*)*'")
    expect(routerSource).toContain('component: NotFoundPage')
    expect(routerSource).not.toContain('legacyPlatformAdminRedirects')
    expect(routerSource).not.toContain('`/admin/${legacyPath}`')
    expect(routerSource).not.toContain("path: '/admin',")
    expect(routerSource).not.toContain("path: '/admin/")
    expect(routerSource).not.toContain("import('./pages/admin/")
    expect(notFoundSource).toContain('Página não encontrada')
    expect(notFoundSource).toContain('A página que tentou aceder não existe ou foi movida.')
    expect(notFoundSource).toContain('Voltar ao painel')
    expect(notFoundSource).toContain("role === 'platform_admin') return '/administrator/dashboard'")
  })

  it('uses administrator links in the platform administrator sidebar', () => {
    const adminLayoutSource = readFileSync(resolve(__dirname, '../src/layouts/admin.vue'), 'utf8')

    expect(adminLayoutSource).toContain("to: '/administrator/dashboard'")
    expect(adminLayoutSource).toContain("to: '/administrator/admins'")
    expect(adminLayoutSource).toContain("to: '/administrator/super-directors'")
    expect(adminLayoutSource).toContain("to: '/administrator/school-years'")
    expect(adminLayoutSource).not.toContain("to: '/admin/")
    expect(adminLayoutSource).not.toContain("startsWith('/admin/")
  })

  it('does not duplicate role menus inside the shared default layout', () => {
    const defaultLayoutSource = readFileSync(resolve(__dirname, '../src/layouts/default.vue'), 'utf8')

    // The dedicated layouts own each role's navigation. The shared default
    // layout only backs the student shell, so it must not carry duplicate
    // (and divergent) administrator/director/super-director menus, nor any
    // legacy /admin/ paths.
    expect(defaultLayoutSource).not.toContain("to: '/administrator/admins'")
    expect(defaultLayoutSource).not.toContain("to: '/director/assignments'")
    expect(defaultLayoutSource).not.toContain("to: '/super-director/")
    expect(defaultLayoutSource).not.toContain("to: '/admin/")
    expect(defaultLayoutSource).not.toContain("startsWith('/admin/")
  })

  it('keeps legacy director assignment routes as hub redirects', () => {
    const routerSource = readFileSync(resolve(__dirname, '../src/main.ts'), 'utf8')
    const directorLayoutSource = readFileSync(resolve(__dirname, '../src/layouts/director.vue'), 'utf8')
    const dashboardSource = readFileSync(resolve(__dirname, '../src/pages/director/dashboard.vue'), 'utf8')

    expect(routerSource).toContain("path: 'unassigned-students'")
    expect(routerSource).toContain("query: { tab: 'unassigned' }")
    expect(routerSource).toContain("path: 'assignments-attention'")
    expect(routerSource).toContain("tab: 'attention'")
    expect(routerSource).toContain("path: 'overview'")
    expect(routerSource).toContain("query: { tab: 'closure' }")
    expect(routerSource).not.toContain("import('./pages/director/unassigned-students.vue')")
    expect(routerSource).not.toContain("import('./pages/director/assignments-attention.vue')")
    expect(routerSource).not.toContain("import('./pages/director/overview.vue')")

    expect(directorLayoutSource).toContain("to: '/director/assignments'")
    expect(directorLayoutSource).toContain("route.path.startsWith('/director/unassigned-students')")
    expect(directorLayoutSource).toContain("route.path.startsWith('/director/assignments-attention')")
    expect(directorLayoutSource).toContain("route.path.startsWith('/director/overview')")

    expect(dashboardSource).toContain("to: '/director/assignments?tab=closure'")
  })

  it('redirects the legacy director timesheets view to daily logs', () => {
    const routerSource = readFileSync(resolve(__dirname, '../src/main.ts'), 'utf8')
    const directorLayoutSource = readFileSync(resolve(__dirname, '../src/layouts/director.vue'), 'utf8')

    expect(routerSource).toContain("path: 'timesheets'")
    expect(routerSource).toContain('Legacy hours overview')
    expect(routerSource).toContain("path: '/director/daily-logs'")
    expect(routerSource).not.toContain("import('./pages/director/timesheets.vue')")

    expect(directorLayoutSource).not.toContain("to: '/director/timesheets'")
    expect(directorLayoutSource).toContain("route.path.startsWith('/director/timesheets')")
  })

  it('keeps the super director sidebar consolidated and preserves legacy operational routes', () => {
    const routerSource = readFileSync(resolve(__dirname, '../src/main.ts'), 'utf8')
    const layoutSource = readFileSync(resolve(__dirname, '../src/layouts/super-director.vue'), 'utf8')
    const visibleMenuSource = layoutSource.split('const groups = computed')[0]
    const studentImportSource = readFileSync(resolve(__dirname, '../src/pages/super-director/student-import.vue'), 'utf8')

    expect(visibleMenuSource).toContain("label: 'Aprovação de empresas'")
    expect(visibleMenuSource).toContain("label: 'Organização Escolar'")
    expect(visibleMenuSource).toContain("label: 'Convites'")
    expect(visibleMenuSource).toContain("label: 'Cursos'")
    expect(visibleMenuSource).toContain("label: 'Turmas base'")
    expect(visibleMenuSource).toContain("label: 'Turmas do ano letivo'")
    expect(visibleMenuSource).toContain("label: 'Biblioteca de Documentos'")
    expect(visibleMenuSource).toContain("label: 'Histórico Académico'")
    expect(visibleMenuSource).not.toContain("label: 'Convites a Diretores'")
    expect(visibleMenuSource).not.toContain("label: 'Convites a Empresas'")

    expect(routerSource).toContain("path: 'assignments/timesheets'")
    expect(routerSource).toContain("redirect: '/super-director/assignments/timesheets'")
    expect(routerSource).toContain("path: 'students/invites'")
    expect(routerSource).toContain("redirect: '/super-director/students/invites'")
    expect(studentImportSource).toContain("router.push('/super-director/students/invites')")
  })

  it('protects company area with company status checks', async () => {
    const auth = makeAuth('company')
    const fetchCompanyStatus = vi.fn(async () => ({
      status: 'approved',
      activation_status: 'active',
      active_in_active_school_year: true,
      authorized_course_count: 1,
      has_authorized_courses_in_active_school_year: true,
      profile_completed: true
    }))

    await expect(resolveRouteGuardNavigation(
      { path: '/company/assignments', matched: matched({ requiresAuth: true, companyOnly: true }) },
      auth,
      fetchCompanyStatus
    )).resolves.toBe(true)
    expect(fetchCompanyStatus).toHaveBeenCalledWith('token')
  })
})
