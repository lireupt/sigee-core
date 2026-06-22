function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null ? value as Record<string, unknown> : null
}

function asMessage(value: unknown) {
  if (Array.isArray(value)) {
    return value.filter(item => typeof item === 'string').join(' ')
  }

  return typeof value === 'string' ? value : ''
}

function normalizeFieldErrors(
  value: unknown,
  aliases: Record<string, string>
) {
  const record = asRecord(value)
  if (!record) {
    return {} as Record<string, string>
  }

  const fieldErrors: Record<string, string> = {}

  for (const [key, entry] of Object.entries(record)) {
    const message = asMessage(entry)
    if (!message) {
      continue
    }

    fieldErrors[aliases[key] || key] = message
  }

  return fieldErrors
}

function isGenericValidationDetail(value: string) {
  const normalized = value.trim().toLowerCase()
  return normalized === 'invalid input.' || normalized === 'invalid input'
}

export type ApiFormErrorState = {
  formError: string
  fieldErrors: Record<string, string>
}

export function parseApiFormErrors(
  data: unknown,
  fallback: string,
  aliases: Record<string, string> = {}
): ApiFormErrorState {
  const record = asRecord(data)
  if (!record) {
    return {
      formError: fallback,
      fieldErrors: {}
    }
  }

  const errorRecord = asRecord(record.error)
  const source = errorRecord ?? record

  const nestedFieldErrors = normalizeFieldErrors(source.fields, aliases)
  const directFieldErrors = normalizeFieldErrors(
    Object.fromEntries(
      Object.entries(source).filter(([key]) => !['detail', 'error', 'fields', 'non_field_errors'].includes(key))
    ),
    aliases
  )

  const fieldErrors = {
    ...directFieldErrors,
    ...nestedFieldErrors
  }

  const nonFieldErrors = asMessage(source.non_field_errors)
  if (nonFieldErrors) {
    return {
      formError: nonFieldErrors,
      fieldErrors
    }
  }

  const detail = asMessage(source.detail)
  if (detail && (!isGenericValidationDetail(detail) || !Object.keys(fieldErrors).length)) {
    return {
      formError: detail,
      fieldErrors
    }
  }

  if (Object.keys(fieldErrors).length) {
    return {
      formError: 'Existem campos por corrigir. Verifique os erros assinalados abaixo.',
      fieldErrors
    }
  }

  return {
    formError: fallback,
    fieldErrors: {}
  }
}
