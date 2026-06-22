export function resolveNotificationsRoute(role?: string | null) {
  if (role === 'company') return '/company/notifications'
  if (role === 'super_director') return '/super-director/notifications'
  if (role === 'director' || role === 'course_director') return '/director/notifications'
  if (role === 'student') return '/student/notifications'
  return '/'
}
