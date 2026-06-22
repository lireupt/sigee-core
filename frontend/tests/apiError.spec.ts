import { describe, expect, it } from 'vitest'
import { extractApiErrorMessage } from '../src/lib/apiError'
import { HttpError } from '../src/lib/http'

const FALLBACK = 'Não foi possível concluir a operação.'

function asHttpError(payload: unknown, status = 400, message = 'HTTP 400') {
  return new HttpError(message, status, payload)
}

describe('extractApiErrorMessage', () => {
  it('prefers field-level message over generic detail (DRF wrapped shape)', () => {
    const err = asHttpError({
      error: {
        code: 'invalid',
        detail: 'Invalid input.',
        fields: {
          school_year: ['Não foi possível determinar o ano letivo ativo.'],
        },
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe(
      'Não foi possível determinar o ano letivo ativo.'
    )
  })

  it('returns the detail when no fields are present (wrapped shape)', () => {
    const err = asHttpError({
      error: {
        code: 'permission_denied',
        detail: 'Não tem permissão para esta ação.',
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Não tem permissão para esta ação.')
  })

  it('falls back when only generic detail is provided', () => {
    const err = asHttpError({
      error: {
        code: 'invalid',
        detail: 'Invalid input.',
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe(FALLBACK)
  })

  it('returns the fallback when payload has no actionable content', () => {
    const err = asHttpError({})
    expect(extractApiErrorMessage(err, FALLBACK)).toBe(FALLBACK)
  })

  it('extracts the first message from a nested array', () => {
    const err = asHttpError({
      error: {
        code: 'invalid',
        detail: 'Bad request.',
        fields: {
          email: ['Endereço inválido.', 'Já existe.'],
          name: ['Obrigatório.'],
        },
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Endereço inválido.')
  })

  it('supports a string field message (not wrapped in array)', () => {
    const err = asHttpError({
      error: {
        code: 'invalid',
        detail: 'Invalid input.',
        fields: {
          email: 'Endereço inválido.',
        },
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Endereço inválido.')
  })

  it('supports the unwrapped DRF shape with top-level fields', () => {
    const err = asHttpError({
      detail: 'Invalid input.',
      fields: {
        school_year: ['Ano letivo inválido.'],
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Ano letivo inválido.')
  })

  it('supports the legacy DRF shape with top-level field arrays (no fields wrapper)', () => {
    const err = asHttpError({
      email: ['Endereço inválido.'],
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Endereço inválido.')
  })

  it('supports an "errors" key as alternative to "fields"', () => {
    const err = asHttpError({
      errors: {
        password: ['Demasiado curta.'],
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Demasiado curta.')
  })

  it('uses non_field_errors when present and no other field message exists', () => {
    const err = asHttpError({
      error: {
        code: 'invalid',
        detail: 'Invalid input.',
        fields: {
          non_field_errors: ['As datas são incompatíveis.'],
        },
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('As datas são incompatíveis.')
  })

  it('prefers a real field message over non_field_errors', () => {
    const err = asHttpError({
      error: {
        code: 'invalid',
        detail: 'Invalid input.',
        fields: {
          non_field_errors: ['Generic crossfield error.'],
          email: ['Endereço inválido.'],
        },
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Endereço inválido.')
  })

  it('drops generic detail strings like "Bad request." in favor of fallback', () => {
    const err = asHttpError({
      error: {
        detail: 'Bad request.',
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe(FALLBACK)
  })

  it('preserves Portuguese diacritics and capitalization untouched', () => {
    const err = asHttpError({
      error: {
        fields: {
          code: ['Código já existe para este ano letivo.'],
        },
      },
    })

    expect(extractApiErrorMessage(err, FALLBACK)).toBe('Código já existe para este ano letivo.')
  })

  it('handles a plain Error', () => {
    expect(extractApiErrorMessage(new Error('boom'), FALLBACK)).toBe('boom')
  })

  it('handles an Error with empty message', () => {
    expect(extractApiErrorMessage(new Error(''), FALLBACK)).toBe(FALLBACK)
  })

  it('handles a raw payload object passed directly (not wrapped in HttpError)', () => {
    const payload = {
      error: {
        detail: 'Invalid input.',
        fields: {
          school_year: ['Não foi possível determinar o ano letivo ativo.'],
        },
      },
    }

    expect(extractApiErrorMessage(payload, FALLBACK)).toBe(
      'Não foi possível determinar o ano letivo ativo.'
    )
  })

  it('returns fallback when payload is null/undefined', () => {
    expect(extractApiErrorMessage(null, FALLBACK)).toBe(FALLBACK)
    expect(extractApiErrorMessage(undefined, FALLBACK)).toBe(FALLBACK)
  })
})
