export const DEFAULT_LOGO_SRC = '/logo.svg'

export function resolveImageUrl(value?: string | null, fallback = DEFAULT_LOGO_SRC) {
  const source = String(value || '').trim()

  if (!source) {
    return fallback
  }

  if (
    /^(https?:)?\/\//i.test(source)
    || source.startsWith('data:image/')
    || source.startsWith('blob:')
  ) {
    return source
  }

  return fallback
}

export function isDisplayableImageUrl(value?: string | null) {
  const source = String(value || '').trim()

  return Boolean(
    source
    && (
      /^(https?:)?\/\//i.test(source)
      || source.startsWith('/')
      || source.startsWith('data:image/')
      || source.startsWith('blob:')
    )
  )
}
