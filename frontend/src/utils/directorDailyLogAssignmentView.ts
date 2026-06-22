import type { DirectorExpectedDayExceptionListItem, DirectorExpectedLogDay } from './director'

export type DirectorAssignmentOperationalStatus =
  | 'submitted'
  | 'approved'
  | 'missing'
  | 'pending_exception'
  | 'excused'
  | 'not_required'
  | 'needs_changes'
  | 'draft'
  | 'unknown'

export type DirectorAssignmentOperationalFilter =
  | 'all'
  | 'pending_validation'
  | 'approved'
  | 'missing'
  | 'pending_exception'
  | 'excused'
  | 'not_required'

export type DirectorAssignmentOperationalRow = {
  key: string
  expected_day_id?: number | string | null
  expected_date: string
  expected_hours?: number | null
  status: DirectorAssignmentOperationalStatus
  entry_id?: number | string | null
  entry_status?: string | null
  entry?: DirectorExpectedLogDay['entry'] | null
  exception?: DirectorExpectedDayExceptionListItem | null
  has_entry: boolean
}

function normalize(value?: string | null) {
  return String(value || '').trim().toLowerCase()
}

function resolveStatus(input: {
  expectedDay?: DirectorExpectedLogDay | null
  exception?: DirectorExpectedDayExceptionListItem | null
  entryStatus?: string | null
}): DirectorAssignmentOperationalStatus {
  const exceptionStatus = normalize(input.exception?.status)
  const exceptionType = normalize(input.exception?.exception_type)
  const entryStatus = normalize(input.entryStatus || input.expectedDay?.entry_status)
  const expectedDayStatus = normalize(input.expectedDay?.status)

  if (exceptionStatus === 'pending') return 'pending_exception'
  if (exceptionStatus === 'approved' && exceptionType === 'absence') return 'excused'
  if (exceptionStatus === 'approved' && exceptionType === 'non_required') return 'not_required'
  if (entryStatus === 'submitted') return 'submitted'
  if (entryStatus === 'approved') return 'approved'
  if (entryStatus === 'needs_changes') return 'needs_changes'
  if (entryStatus === 'draft') return 'draft'
  if (expectedDayStatus === 'missing') return 'missing'
  if (expectedDayStatus === 'submitted') return 'submitted'
  if (expectedDayStatus === 'approved') return 'approved'
  if (expectedDayStatus === 'excused') return 'excused'
  if (expectedDayStatus === 'not_required') return 'not_required'
  if (expectedDayStatus === 'pending') return 'pending_exception'
  return 'unknown'
}

function compareRows(left: DirectorAssignmentOperationalRow, right: DirectorAssignmentOperationalRow) {
  if (left.expected_date !== right.expected_date) {
    return left.expected_date < right.expected_date ? -1 : 1
  }
  return String(left.key).localeCompare(String(right.key), 'pt-PT')
}

export function buildDirectorAssignmentOperationalRows(input: {
  expectedDays: DirectorExpectedLogDay[]
}) {
  const rowsByDate = new Map<string, DirectorAssignmentOperationalRow>()

  for (const day of input.expectedDays) {
    const date = String(day.expected_date || '').trim()
    if (!date) continue
    rowsByDate.set(date, {
      key: `day-${day.id}`,
      expected_day_id: day.id,
      expected_date: date,
      expected_hours: day.expected_hours ?? null,
      status: resolveStatus({
        expectedDay: day,
        exception: day.exception,
        entryStatus: day.entry?.status || day.entry_status
      }),
      entry_id: day.entry?.id ?? day.entry_id ?? null,
      entry_status: day.entry?.status ?? day.entry_status ?? null,
      entry: day.entry || null,
      exception: day.exception || null,
      has_entry: Boolean(day.has_entry || day.entry?.id || day.entry_id)
    })
  }

  return Array.from(rowsByDate.values()).sort(compareRows)
}

export function filterDirectorAssignmentOperationalRows(input: {
  rows: DirectorAssignmentOperationalRow[]
  scope: DirectorAssignmentOperationalFilter
}) {
  if (input.scope === 'all') return input.rows
  return input.rows.filter((row) => {
    if (input.scope === 'pending_validation') return row.status === 'submitted'
    if (input.scope === 'approved') return row.status === 'approved'
    if (input.scope === 'missing') return row.status === 'missing'
    if (input.scope === 'pending_exception') return row.status === 'pending_exception'
    if (input.scope === 'excused') return row.status === 'excused'
    if (input.scope === 'not_required') return row.status === 'not_required'
    return true
  })
}

export function directorAssignmentOperationalStatusLabel(status: DirectorAssignmentOperationalStatus) {
  if (status === 'submitted') return 'Por validar'
  if (status === 'approved') return 'Aprovado'
  if (status === 'missing') return 'Em falta'
  if (status === 'pending_exception') return 'Justificação pendente'
  if (status === 'excused') return 'Falta justificada'
  if (status === 'not_required') return 'Dia não aplicável'
  if (status === 'needs_changes') return 'Alterações pedidas'
  if (status === 'draft') return 'Rascunho'
  return 'Sem estado'
}

export function directorAssignmentOperationalStatusColor(status: DirectorAssignmentOperationalStatus) {
  if (status === 'submitted') return 'warning'
  if (status === 'approved') return 'success'
  if (status === 'missing') return 'error'
  if (status === 'pending_exception') return 'warning'
  if (status === 'excused') return 'success'
  if (status === 'not_required') return 'info'
  if (status === 'needs_changes') return 'error'
  return 'neutral'
}
