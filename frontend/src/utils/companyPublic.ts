import { HttpError, httpRequest } from '../lib/http'

export type CompanyPublicProfileForm = {
  vat_number: string
  legal_name: string
  address_line: string
  postal_code: string
  city: string
  company_email: string
  contact_name: string
  contact_email: string
  requested_course_ids: number[]
  requested_areas: string
  data_origin: Record<string, string>
  lookup_meta: Record<string, string>
}

export type CompanyOnboardingCourseOption = {
  id: number
  name: string
  code?: string
}

export type CompanyOnboardingOptions = {
  active_school_year?: string
  courses: CompanyOnboardingCourseOption[]
}

type CompanyLookupData = Partial<Record<
  | 'legal_name'
  | 'name'
  | 'trade_name'
  | 'vat_number'
  | 'nif'
  | 'address_line'
  | 'address'
  | 'postal_code'
  | 'city'
  | 'status'
  | 'company_email'
  | 'email'
  | 'contact_name'
  | 'contact_email'
  | 'phone'
  | 'contact_mobile',
  string
>>

export type CompanyLookupResponse = {
  provider?: string
  fetched_at?: string
  data?: CompanyLookupData
}

const LOOKUP_FIELDS = ['legal_name', 'address_line', 'postal_code', 'city'] as const

const DEFAULT_FORM: CompanyPublicProfileForm = {
  vat_number: '',
  legal_name: '',
  address_line: '',
  postal_code: '',
  city: '',
  company_email: '',
  contact_name: '',
  contact_email: '',
  requested_course_ids: [],
  requested_areas: '',
  data_origin: {},
  lookup_meta: {}
}

export function createCompanyPublicProfileForm(
  overrides: Partial<CompanyPublicProfileForm> = {}
): CompanyPublicProfileForm {
  const requestedCourseIds = Array.isArray(overrides.requested_course_ids)
    ? overrides.requested_course_ids
      .map(value => Number(value))
      .filter(value => Number.isInteger(value))
    : []

  return {
    ...DEFAULT_FORM,
    ...overrides,
    vat_number: String(overrides.vat_number ?? DEFAULT_FORM.vat_number),
    legal_name: String(overrides.legal_name ?? DEFAULT_FORM.legal_name),
    address_line: String(overrides.address_line ?? DEFAULT_FORM.address_line),
    postal_code: String(overrides.postal_code ?? DEFAULT_FORM.postal_code),
    city: String(overrides.city ?? DEFAULT_FORM.city),
    company_email: String(overrides.company_email ?? DEFAULT_FORM.company_email),
    contact_name: String(overrides.contact_name ?? DEFAULT_FORM.contact_name),
    contact_email: String(overrides.contact_email ?? DEFAULT_FORM.contact_email),
    requested_course_ids: [...new Set(requestedCourseIds)],
    requested_areas: String(overrides.requested_areas ?? DEFAULT_FORM.requested_areas),
    data_origin: { ...(overrides.data_origin ?? {}) },
    lookup_meta: { ...(overrides.lookup_meta ?? {}) }
  }
}

export function patchCompanyPublicProfileForm(
  current: CompanyPublicProfileForm,
  patch: Partial<CompanyPublicProfileForm>
) {
  return createCompanyPublicProfileForm({
    ...createCompanyPublicProfileForm(current),
    ...patch,
    data_origin: {
      ...createCompanyPublicProfileForm(current).data_origin,
      ...(patch.data_origin ?? {})
    },
    lookup_meta: {
      ...createCompanyPublicProfileForm(current).lookup_meta,
      ...(patch.lookup_meta ?? {})
    }
  })
}

export function updateCompanyPublicScalarField(
  current: CompanyPublicProfileForm,
  field: keyof Pick<
    CompanyPublicProfileForm,
    'vat_number' | 'legal_name' | 'address_line' | 'postal_code' | 'city' | 'company_email' | 'contact_name' | 'contact_email' | 'requested_areas'
  >,
  value: string,
  autofilledSnapshot: Partial<Record<(typeof LOOKUP_FIELDS)[number], string>> = {}
) {
  const next = patchCompanyPublicProfileForm(current, { [field]: value } as Partial<CompanyPublicProfileForm>)

  if (
    LOOKUP_FIELDS.includes(field as (typeof LOOKUP_FIELDS)[number]) &&
    autofilledSnapshot[field as (typeof LOOKUP_FIELDS)[number]] !== undefined &&
    next.data_origin[field] === 'external_lookup' &&
    next[field] !== autofilledSnapshot[field as (typeof LOOKUP_FIELDS)[number]]
  ) {
    next.data_origin = {
      ...next.data_origin,
      [field]: 'manual'
    }
  }

  return next
}

export function updateCompanyPublicRequestedCourses(current: CompanyPublicProfileForm, ids: number[]) {
  const normalizedIds = ids
    .map(value => Number(value))
    .filter(value => Number.isInteger(value))

  return patchCompanyPublicProfileForm(current, {
    requested_course_ids: [...new Set(normalizedIds)]
  })
}

export function applyCompanyLookupToForm(current: CompanyPublicProfileForm, lookup?: CompanyLookupResponse) {
  const normalized = createCompanyPublicProfileForm(current)
  const payload = lookup?.data ?? {}
  const dataOrigin = { ...normalized.data_origin }
  const snapshot: Partial<Record<(typeof LOOKUP_FIELDS)[number], string>> = {}

  const next = patchCompanyPublicProfileForm(normalized, {})

  for (const field of LOOKUP_FIELDS) {
    const value = payload[field]
    if (!value) continue
    next[field] = value
    dataOrigin[field] = 'external_lookup'
    snapshot[field] = value
  }

  next.data_origin = dataOrigin
  next.lookup_meta = {
    provider: lookup?.provider ?? '',
    fetched_at: lookup?.fetched_at ?? ''
  }

  const notice = payload.status && payload.status !== 'unknown'
    ? `Dados preenchidos. Estado registal: ${payload.status}.`
    : 'Dados preenchidos automaticamente. Pode rever e editar antes de submeter.'

  return {
    form: createCompanyPublicProfileForm(next),
    autofilledSnapshot: snapshot,
    notice
  }
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null ? value as Record<string, unknown> : null
}

function asMessage(value: unknown) {
  if (Array.isArray(value)) {
    return value.filter(item => typeof item === 'string').join(' ')
  }

  return typeof value === 'string' ? value : ''
}

export function normalizeCompanyFieldErrors(data: unknown) {
  const record = asRecord(data)
  if (!record) {
    return {} as Record<string, string>
  }

  const fieldErrors: Record<string, string> = {}

  for (const [key, value] of Object.entries(record)) {
    const message = asMessage(value)
    if (!message) {
      continue
    }

    const normalizedKey = key === 'nif' ? 'vat_number' : key
    fieldErrors[normalizedKey] = message
  }

  return fieldErrors
}

export function summarizeCompanyError(data: unknown, fallback: string) {
  const record = asRecord(data)
  if (!record) {
    return fallback
  }

  const detail = asMessage(record.detail)
  if (detail) {
    return detail
  }

  const nonFieldErrors = asMessage(record.non_field_errors)
  if (nonFieldErrors) {
    return nonFieldErrors
  }

  const firstFieldError = Object.values(normalizeCompanyFieldErrors(record)).find(Boolean)
  return firstFieldError || fallback
}

export async function fetchCompanyOnboardingOptions() {
  return httpRequest<CompanyOnboardingOptions>('/api/company-onboarding/options/')
}

type CompanyLookupFillTarget = {
  vat_number?: string
  legal_name?: string
  address_line?: string
  postal_code?: string
  city?: string
  company_email?: string
  contact_name?: string
  contact_email?: string
  phone?: string
  contact_mobile?: string
  data_origin?: Record<string, string>
  lookup_meta?: Record<string, string>
}

export function applyCompanyLookupToManagedForm<T extends CompanyLookupFillTarget>(current: T, lookup?: CompanyLookupResponse): {
  form: T
  notice: string
} {
  const payload = lookup?.data ?? {}
  const next = {
    ...current,
    data_origin: { ...(current.data_origin ?? {}) },
    lookup_meta: {
      provider: lookup?.provider ?? '',
      fetched_at: lookup?.fetched_at ?? ''
    }
  }

  const assignLookupField = (field: keyof CompanyLookupFillTarget, value?: string) => {
    if (!value || !(field in next)) return
    ;(next as Record<string, unknown>)[field] = value
    next.data_origin[field] = 'external_lookup'
  }

  assignLookupField('legal_name', payload.legal_name || payload.name)
  assignLookupField('company_email', payload.company_email || payload.email)
  assignLookupField('contact_name', payload.contact_name)
  assignLookupField('contact_email', payload.contact_email)
  assignLookupField('phone', payload.phone)
  assignLookupField('contact_mobile', payload.contact_mobile)

  const directAddress = payload.address_line || payload.address
  const addressParts = [directAddress, payload.postal_code, payload.city].filter(Boolean)
  assignLookupField('address_line', addressParts.length ? addressParts.join(', ') : undefined)
  assignLookupField('postal_code', payload.postal_code)
  assignLookupField('city', payload.city)

  const notice = payload.status && payload.status !== 'unknown'
    ? `Dados preenchidos por NIF. Estado registal: ${payload.status}.`
    : 'Dados preenchidos por NIF. Pode rever e editar antes de adicionar a empresa.'

  return { form: next as T, notice }
}

export function summarizeCompanyLookupWarning(caught: unknown) {
  if (caught instanceof HttpError) {
    const code = typeof caught.data === 'object' && caught.data !== null && 'code' in caught.data
      ? String((caught.data as { code?: unknown }).code || '')
      : ''
    if (caught.status === 404 || code === 'company_not_found') {
      return 'Não foram encontrados dados públicos para este NIF. Pode preencher manualmente.'
    }
    if (caught.status === 503 || code === 'provider_unavailable') {
      return 'Serviço externo temporariamente indisponível. Pode preencher manualmente.'
    }
    if (caught.status === 502 || code === 'provider_invalid_response') {
      return 'O serviço externo devolveu uma resposta inválida. Pode preencher manualmente.'
    }
    return caught.message || 'Não foi possível obter dados públicos. Pode preencher manualmente.'
  }
  return 'Não foi possível obter dados públicos. Pode preencher manualmente.'
}

export async function lookupCompanyDataByNif(nif: string, token?: string | null, actingContext?: string | null) {
  const data = await httpRequest<{ lookup?: CompanyLookupResponse }>('/api/company-data/lookup/', {
    method: 'POST',
    token,
    actingContext,
    body: { nif }
  })

  return data.lookup
}

export async function lookupAndFillCompanyDataByNif<T extends CompanyLookupFillTarget>(
  form: T,
  nif: string,
  token?: string | null,
  actingContext?: string | null
) {
  const lookup = await lookupCompanyDataByNif(nif, token, actingContext)
  return applyCompanyLookupToManagedForm(form, lookup)
}
