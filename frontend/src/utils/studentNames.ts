function processFromEmail(email?: string | null) {
  const match = String(email || '').trim().match(/^a(\d+)@/i)
  return match?.[1] || ''
}

export function cleanStudentDisplayName(name?: string | null, processNumber?: string | number | null, email?: string | null) {
  const normalized = String(name || '').trim().replace(/\s+/g, ' ')
  if (!normalized) return ''

  const process = String(processNumber || processFromEmail(email)).trim()
  const candidates = new Set<string>()
  if (/^\d+$/.test(process)) {
    candidates.add(process.toLowerCase())
    candidates.add(`a${process}`.toLowerCase())
  }

  const local = String(email || '').split('@')[0]?.trim().toLowerCase()
  if (/^a\d+$/.test(local)) {
    candidates.add(local)
    candidates.add(local.slice(1))
  }

  const [first, ...rest] = normalized.split(' ')
  if (rest.length && candidates.has(first.toLowerCase())) {
    return rest.join(' ')
  }
  return normalized
}
