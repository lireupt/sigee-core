import { normalizeCompanyStatus, type CompanyStatusPayload } from './companyArea'

const COMPANY_STATUS_ALLOWED_PATHS = ['/company/dashboard', '/company/notifications', '/company/profile']

function matchesAllowedPath(path: string, allowedPaths: string[]) {
  return allowedPaths.some(item => path.startsWith(item))
}

export function resolveCompanyAreaNavigation(path: string, companyStatus: CompanyStatusPayload) {
  const normalizedStatus = normalizeCompanyStatus(companyStatus.status)
  const hasProfile = normalizedStatus.length > 0
  const profileCompleted = companyStatus.profile_completed === true

  if (!hasProfile) {
    return path === '/company/onboarding' ? true : '/company/onboarding'
  }

  if (!profileCompleted) {
    return path.startsWith('/company/onboarding') ? true : '/company/onboarding'
  }

  if (path.startsWith('/company/onboarding')) {
    return '/company/dashboard'
  }

  const accountApproved = normalizedStatus === 'approved'
  const activeInYear = companyStatus.active_in_active_school_year === true
  const hasAuthorizedCourses = companyStatus.has_authorized_courses_in_active_school_year === true
    || Number(companyStatus.authorized_course_count || 0) > 0
    || companyStatus.can_submit_offers === true

  if (!accountApproved || !activeInYear || !hasAuthorizedCourses) {
    return matchesAllowedPath(path, COMPANY_STATUS_ALLOWED_PATHS) ? true : '/company/dashboard'
  }

  return true
}
