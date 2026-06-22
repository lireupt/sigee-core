import { HttpError } from './http'

const GENERIC_DETAIL_MESSAGES = new Set([
  'invalid input.',
  'invalid input',
  'invalid',
  'bad request.',
  'bad request',
  'request failed.',
  'request failed',
  'unexpected error.',
  'unexpected error',
])

function isMeaningfulMessage(value: unknown): value is string {
  if (typeof value !== 'string') return false
  const trimmed = value.trim()
  if (!trimmed) return false
  if (GENERIC_DETAIL_MESSAGES.has(trimmed.toLowerCase())) return false
  return true
}

function firstStringFromValue(value: unknown): string | null {
  if (typeof value === 'string') {
    const trimmed = value.trim()
    return trimmed ? trimmed : null
  }
  if (Array.isArray(value)) {
    for (const item of value) {
      const found = firstStringFromValue(item)
      if (found) return found
    }
    return null
  }
  if (value && typeof value === 'object') {
    for (const nested of Object.values(value as Record<string, unknown>)) {
      const found = firstStringFromValue(nested)
      if (found) return found
    }
    return null
  }
  return null
}

function firstFieldMessage(fields: unknown): string | null {
  if (!fields || typeof fields !== 'object' || Array.isArray(fields)) return null

  const record = fields as Record<string, unknown>
  const keys = Object.keys(record)
  const ordered = [
    ...keys.filter(key => key !== 'non_field_errors'),
    ...keys.filter(key => key === 'non_field_errors'),
  ]

  for (const key of ordered) {
    const message = firstStringFromValue(record[key])
    if (message) return message
  }
  return null
}

function extractFromPayload(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object') return null

  const record = payload as Record<string, unknown>

  const wrappedError = record.error
  if (wrappedError && typeof wrappedError === 'object') {
    const errorRecord = wrappedError as Record<string, unknown>
    if (isMeaningfulMessage(errorRecord.detail)) return errorRecord.detail.trim()
    const fieldMessage = firstFieldMessage(errorRecord.fields)
    if (fieldMessage) return fieldMessage
  }

  const fieldMessage = firstFieldMessage(record.fields ?? record.errors)
  if (fieldMessage) return fieldMessage

  if (isMeaningfulMessage(record.detail)) return record.detail.trim()

  if (Array.isArray(record.non_field_errors)) {
    const message = firstStringFromValue(record.non_field_errors)
    if (message) return message
  }

  for (const [key, value] of Object.entries(record)) {
    if (key === 'detail' || key === 'error' || key === 'fields' || key === 'errors' || key === 'code') continue
    const message = firstStringFromValue(value)
    if (message) return message
  }

  return null
}

const HTTP_STATUS_FALLBACK_PATTERN = /^http\s+\d{3}$/i

function isUsefulErrorMessage(value: unknown): value is string {
  if (!isMeaningfulMessage(value)) return false
  if (HTTP_STATUS_FALLBACK_PATTERN.test(value.trim())) return false
  return true
}

export function extractApiErrorMessage(caught: unknown, fallback: string): string {
  if (caught instanceof HttpError) {
    const fromData = extractFromPayload(caught.data)
    if (fromData) return fromData
    return fallback
  }

  if (caught && typeof caught === 'object' && !(caught instanceof Error)) {
    const fromObject = extractFromPayload(caught)
    if (fromObject) return fromObject
  }

  if (caught instanceof Error && isUsefulErrorMessage(caught.message)) {
    return caught.message
  }

  return fallback
}
