const WEEKDAY_INDEX: Record<string, number> = {
  mon: 1,
  tue: 2,
  wed: 3,
  thu: 4,
  fri: 5,
  sat: 6,
  sun: 0
}

export function computePlanningDailyMinutes(options: {
  time_start?: string | null
  time_end?: string | null
  break_minutes?: number | string | null
}): number {
  const { time_start, time_end, break_minutes } = options
  if (!time_start || !time_end) return 0
  const start = new Date(`1970-01-01T${time_start}`)
  const end = new Date(`1970-01-01T${time_end}`)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return 0
  const breakMin = Number(break_minutes || 0)
  return Math.max(0, ((end.getTime() - start.getTime()) / 60000) - breakMin)
}

export function computePlanningRequiredWorkdays(options: {
  daily_minutes: number
  required_total_minutes: number
}): number {
  const { daily_minutes, required_total_minutes } = options
  if (daily_minutes <= 0 || required_total_minutes <= 0) return 0
  return Math.ceil(required_total_minutes / daily_minutes)
}

export function computePlanningFinalEndDate(options: {
  start_date?: string | null
  weekdays?: string[] | null
  workdays_needed: number
}): string {
  const { start_date, weekdays, workdays_needed } = options
  if (!start_date || !weekdays?.length || workdays_needed <= 0) return ''

  const current = new Date(`${start_date}T00:00:00`)
  if (Number.isNaN(current.getTime())) return ''

  const allowed = new Set(
    weekdays.map(day => WEEKDAY_INDEX[day]).filter(value => Number.isInteger(value))
  )
  if (!allowed.size) return ''

  let counted = 0
  while (true) {
    if (allowed.has(current.getDay())) {
      counted += 1
      if (counted >= workdays_needed) {
        return current.toISOString().slice(0, 10)
      }
    }
    current.setDate(current.getDate() + 1)
  }
}
