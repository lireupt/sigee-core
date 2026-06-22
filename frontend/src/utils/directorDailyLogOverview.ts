import type {
  DirectorAssignmentListItem,
  DirectorDailyLogQueueItem,
  DirectorExpectedDayExceptionListItem
} from './director'

export type DirectorDailyLogOverviewStatus =
  | 'action_required'
  | 'pending_review'
  | 'missing_days'
  | 'ok'

export type DirectorDailyLogOverviewRow = {
  assignment_id: number | string
  student_name: string
  company_name: string
  pending_logs_count: number
  missing_days_count: number
  pending_exceptions_count: number
  overall_status: DirectorDailyLogOverviewStatus
  latest_activity_at?: string | null
}

export type DirectorDailyLogOverviewFilter =
  | 'all'
  | 'pending'
  | 'missing'
  | 'exceptions'
  | 'clean'

function normalizeText(value?: string | null) {
  return String(value || '').trim().toLowerCase()
}

function pushCandidate(target: string[], value?: string | null) {
  if (!value) return
  target.push(String(value))
}

function resolveOverallStatus(input: {
  pendingExceptions: number
  pendingLogs: number
  missingDays: number
}): DirectorDailyLogOverviewStatus {
  if (input.pendingExceptions > 0) return 'action_required'
  if (input.pendingLogs > 0) return 'pending_review'
  if (input.missingDays > 0) return 'missing_days'
  return 'ok'
}

export function directorDailyLogOverviewStatusLabel(status: DirectorDailyLogOverviewStatus) {
  if (status === 'action_required') return 'Ação necessária'
  if (status === 'pending_review') return 'Por validar'
  if (status === 'missing_days') return 'Em falta'
  return 'OK'
}

export function directorDailyLogOverviewStatusColor(status: DirectorDailyLogOverviewStatus) {
  if (status === 'action_required') return 'error'
  if (status === 'pending_review') return 'warning'
  if (status === 'missing_days') return 'warning'
  return 'success'
}

export function buildDirectorDailyLogOverviewRows(input: {
  assignments: DirectorAssignmentListItem[]
  entries: DirectorDailyLogQueueItem[]
  exceptions: DirectorExpectedDayExceptionListItem[]
}) {
  const rowsByAssignment = new Map<string, DirectorDailyLogOverviewRow>()

  for (const assignment of input.assignments) {
    const assignmentId = assignment.id
    if (assignmentId === undefined || assignmentId === null) continue
    const key = String(assignmentId)

    const assignmentRecord = assignment as DirectorAssignmentListItem & {
      student_full_name?: string
      student_label?: string
    }
    const studentName = String(
      assignmentRecord.student_full_name
      || assignmentRecord.student_label
      || ''
    ).trim() || 'Aluno'
    const companyName = String(assignment.company_name || '').trim() || '—'
    const missingDaysCount = Number(assignment.missing_expected_days_count || 0)

    rowsByAssignment.set(key, {
      assignment_id: assignmentId,
      student_name: studentName,
      company_name: companyName,
      pending_logs_count: 0,
      missing_days_count: missingDaysCount,
      pending_exceptions_count: 0,
      overall_status: resolveOverallStatus({
        pendingExceptions: 0,
        pendingLogs: 0,
        missingDays: missingDaysCount
      }),
      latest_activity_at: null
    })
  }

  for (const entry of input.entries) {
    const assignmentId = entry.assignment?.id
    if (assignmentId === undefined || assignmentId === null) continue
    const key = String(assignmentId)
    const row = rowsByAssignment.get(key)
    if (!row) continue

    if (normalizeText(entry.status) === 'submitted') {
      row.pending_logs_count += 1
    }

    const updatedAt = entry.updated_at || entry.reviewed_at || null
    if (updatedAt && (!row.latest_activity_at || updatedAt > row.latest_activity_at)) {
      row.latest_activity_at = updatedAt
    }
  }

  for (const exception of input.exceptions) {
    const assignmentId = exception.assignment?.id
    if (assignmentId === undefined || assignmentId === null) continue
    const key = String(assignmentId)
    const row = rowsByAssignment.get(key)
    if (!row) continue

    if (normalizeText(exception.status) === 'pending') {
      row.pending_exceptions_count += 1
    }

    const updatedAt = exception.reviewed_at || exception.submitted_at || null
    if (updatedAt && (!row.latest_activity_at || updatedAt > row.latest_activity_at)) {
      row.latest_activity_at = updatedAt
    }
  }

  return Array.from(rowsByAssignment.values())
    .map((row) => ({
      ...row,
      overall_status: resolveOverallStatus({
        pendingExceptions: row.pending_exceptions_count,
        pendingLogs: row.pending_logs_count,
        missingDays: row.missing_days_count
      })
    }))
    .sort((left, right) => {
      const leftDate = left.latest_activity_at || ''
      const rightDate = right.latest_activity_at || ''
      if (leftDate && rightDate && leftDate !== rightDate) {
        return leftDate < rightDate ? -1 : 1
      }
      return left.student_name.localeCompare(right.student_name, 'pt-PT')
    })
}

export function filterDirectorDailyLogOverviewRows(input: {
  rows: DirectorDailyLogOverviewRow[]
  query?: string
  scope: DirectorDailyLogOverviewFilter
}) {
  const query = normalizeText(input.query)

  return input.rows.filter((row) => {
    if (input.scope === 'pending' && row.pending_logs_count <= 0) return false
    if (input.scope === 'missing' && row.missing_days_count <= 0) return false
    if (input.scope === 'exceptions' && row.pending_exceptions_count <= 0) return false
    if (
      input.scope === 'clean'
      && (row.pending_logs_count > 0 || row.missing_days_count > 0 || row.pending_exceptions_count > 0)
    ) return false

    if (!query) return true
    const haystack: string[] = []
    pushCandidate(haystack, row.student_name)
    pushCandidate(haystack, row.company_name)
    return haystack.some(value => normalizeText(value).includes(query))
  })
}
