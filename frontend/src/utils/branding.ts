import { reactive, readonly } from 'vue'
import { DEFAULT_LOGO_SRC, resolveImageUrl } from './images'
import { getInstitutionConfig, loadInstitutionConfig } from '../composables/useInstitutionConfig'

type SchoolBrandingState = {
  platformName: string
  schoolName: string
  logoUrl: string | null
  loaded: boolean
}

const FALLBACK_LOGO_URL = resolveImageUrl(import.meta.env.VITE_SCHOOL_LOGO_URL, DEFAULT_LOGO_SRC)
const FALLBACK_SCHOOL_NAME = import.meta.env.VITE_SCHOOL_NAME?.trim() || 'Escola por configurar'

const state = reactive<SchoolBrandingState>({
  platformName: 'SIGEE',
  schoolName: FALLBACK_SCHOOL_NAME,
  logoUrl: FALLBACK_LOGO_URL,
  loaded: false,
})

let loadPromise: Promise<void> | null = null

export function getSchoolBranding() {
  return readonly(state)
}

export async function loadSchoolBranding(force = false) {
  if (state.loaded && !force) {
    return
  }

  if (loadPromise) {
    return loadPromise
  }

  loadPromise = (async () => {
    try {
      await loadInstitutionConfig(force)
      const { config } = getInstitutionConfig()

      if (config.platform_name) {
        state.platformName = config.platform_name
      }

      if (config.institution_name) {
        state.schoolName = config.institution_name
      }

      const logoUrl = config.branding?.logo_url?.trim()
      state.logoUrl = resolveImageUrl(logoUrl, FALLBACK_LOGO_URL)
    } catch {
      // Mantemos fallback local para não bloquear o carregamento.
    } finally {
      state.loaded = true
      loadPromise = null
    }
  })()

  return loadPromise
}
