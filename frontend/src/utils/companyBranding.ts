import { reactive, readonly } from 'vue'
import { fetchCompanyProfile } from './companyArea'
import { resolveImageUrl } from './images'

type CompanyBrandingState = {
  logoUrl: string | null
  loaded: boolean
}

const state = reactive<CompanyBrandingState>({
  logoUrl: null,
  loaded: false
})

let loadPromise: Promise<void> | null = null

export function getCompanyBranding() {
  return readonly(state)
}

export function setCompanyBrandingLogo(value?: string | null) {
  const resolved = resolveImageUrl(value, '')
  state.logoUrl = resolved || null
  state.loaded = true
}

export function clearCompanyBranding() {
  state.logoUrl = null
  state.loaded = false
}

export async function loadCompanyBranding(token: string, force = false) {
  if (state.loaded && !force) {
    return
  }

  if (loadPromise) {
    return loadPromise
  }

  loadPromise = (async () => {
    try {
      const profile = await fetchCompanyProfile(token)
      setCompanyBrandingLogo(profile.logo_url)
    } catch {
      state.logoUrl = null
      state.loaded = true
    } finally {
      loadPromise = null
    }
  })()

  return loadPromise
}
