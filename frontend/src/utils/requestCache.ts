type CacheEntry<T> = {
  expiresAt: number
  value?: T
  promise?: Promise<T>
}

const requestCache = new Map<string, CacheEntry<unknown>>()

export async function getCachedRequest<T>(
  key: string,
  load: () => Promise<T>,
  ttlMs: number
) {
  const now = Date.now()
  const cached = requestCache.get(key) as CacheEntry<T> | undefined

  if (cached?.value !== undefined && cached.expiresAt > now) {
    return cached.value
  }

  if (cached?.promise && cached.expiresAt > now) {
    return cached.promise
  }

  const promise = load()
    .then((value) => {
      requestCache.set(key, {
        value,
        expiresAt: Date.now() + ttlMs
      })

      return value
    })
    .catch((error) => {
      requestCache.delete(key)
      throw error
    })

  requestCache.set(key, {
    promise,
    expiresAt: now + ttlMs
  })

  return promise
}

export function invalidateRequestCache(prefixes: string | string[]) {
  const prefixList = Array.isArray(prefixes) ? prefixes : [prefixes]

  for (const key of requestCache.keys()) {
    if (prefixList.some(prefix => key.startsWith(prefix))) {
      requestCache.delete(key)
    }
  }
}
