import { describe, expect, it } from 'vitest'
import { HttpError } from '../src/lib/http'
import {
  applyCompanyLookupToForm,
  createCompanyPublicProfileForm,
  summarizeCompanyLookupWarning,
  updateCompanyPublicRequestedCourses,
  updateCompanyPublicScalarField
} from '../src/utils/companyPublic'

describe('company public form helpers', () => {
  it('applies lookup data once without clearing preferences', () => {
    const initial = createCompanyPublicProfileForm({
      vat_number: '123456789',
      requested_course_ids: [3, 7],
      requested_areas: 'Marketing digital'
    })

    const result = applyCompanyLookupToForm(initial, {
      provider: 'nifpt',
      fetched_at: '2026-04-01T10:00:00Z',
      data: {
        legal_name: 'Zoomarine, SA',
        address_line: 'Estrada Nacional 125',
        postal_code: '8201-864',
        city: 'Guia',
        status: 'ativa'
      }
    })

    expect(result.form.legal_name).toBe('Zoomarine, SA')
    expect(result.form.address_line).toBe('Estrada Nacional 125')
    expect(result.form.postal_code).toBe('8201-864')
    expect(result.form.city).toBe('Guia')
    expect(result.form.requested_course_ids).toEqual([3, 7])
    expect(result.form.requested_areas).toBe('Marketing digital')
    expect(result.form.lookup_meta).toEqual({
      provider: 'nifpt',
      fetched_at: '2026-04-01T10:00:00Z'
    })
    expect(result.autofilledSnapshot).toEqual({
      legal_name: 'Zoomarine, SA',
      address_line: 'Estrada Nacional 125',
      postal_code: '8201-864',
      city: 'Guia'
    })
  })

  it('marks autofilled fields as manual when edited later', () => {
    const initial = createCompanyPublicProfileForm({
      legal_name: 'Zoomarine, SA',
      data_origin: { legal_name: 'external_lookup' }
    })

    const updated = updateCompanyPublicScalarField(
      initial,
      'legal_name',
      'Zoomarine Portugal',
      { legal_name: 'Zoomarine, SA' }
    )

    expect(updated.legal_name).toBe('Zoomarine Portugal')
    expect(updated.data_origin.legal_name).toBe('manual')
  })

  it('keeps requested courses as a unique numeric array', () => {
    const initial = createCompanyPublicProfileForm()
    const updated = updateCompanyPublicRequestedCourses(initial, [5, 5, 9, 12])

    expect(updated.requested_course_ids).toEqual([5, 9, 12])
  })
})

describe('summarizeCompanyLookupWarning', () => {
  it('refers to public data (not SIGEE) on 404 company_not_found', () => {
    const err = new HttpError('x', 404, { code: 'company_not_found', detail: 'irrelevant' })
    const msg = summarizeCompanyLookupWarning(err)
    expect(msg).toMatch(/dados públicos/i)
    expect(msg).not.toMatch(/SIGEE/i)
  })

  it('reports external service unavailability on 503', () => {
    const err = new HttpError('x', 503, { code: 'provider_unavailable' })
    expect(summarizeCompanyLookupWarning(err)).toMatch(/serviço externo/i)
  })

  it('reports invalid response from external provider on 502', () => {
    const err = new HttpError('x', 502, { code: 'provider_invalid_response' })
    expect(summarizeCompanyLookupWarning(err)).toMatch(/serviço externo/i)
  })

  it('returns a generic public-data fallback for non-HttpError inputs', () => {
    expect(summarizeCompanyLookupWarning(new Error('boom'))).toMatch(/dados públicos/i)
  })
})
