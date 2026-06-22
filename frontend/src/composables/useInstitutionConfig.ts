import { reactive, readonly } from 'vue'
import { httpRequest } from '../lib/http'
import { getCachedRequest } from '../utils/requestCache'
import type { InstitutionConfig } from '../types/institution'

const PUBLIC_CONFIG_TTL_MS = 60_000

const FALLBACK: InstitutionConfig = {
  product_name: 'SIGEE',
  platform_name: 'SIGEE',
  institution_name: 'Escola de Demonstração',
  institution_short_name: 'DEMO',
  country: 'PT',
  language: 'pt',
  timezone: 'Europe/Lisbon',
  public_domain: '',
  support_email: null,
  privacy_policy_url: null,
  terms_url: null,
  auth_provider: 'google',
  allowed_email_domains: ['escola.example'],
  student_email_preview_template: null,
  features: {
    super_director: false,
    company_tutor_workflow: false,
    daily_log_validation: false,
    retroactive_correction: false,
  },
  branding: {
    logo_url: null,
    primary_color: null,
    secondary_color: null,
    website_url: null,
  },
}

type InstitutionConfigState = {
  config: InstitutionConfig
  loaded: boolean
  error: boolean
}

const state = reactive<InstitutionConfigState>({
  config: { ...FALLBACK, features: { ...FALLBACK.features }, branding: { ...FALLBACK.branding } },
  loaded: false,
  error: false,
})

let loadPromise: Promise<void> | null = null

export function getInstitutionConfig() {
  return readonly(state)
}

export async function loadInstitutionConfig(force = false) {
  if (state.loaded && !force) {
    return
  }

  if (loadPromise) {
    return loadPromise
  }

  loadPromise = (async () => {
    try {
      const data = await getCachedRequest<InstitutionConfig>(
        'institution-config:public',
        () => httpRequest<InstitutionConfig>('/api/institution-config/public/'),
        PUBLIC_CONFIG_TTL_MS
      )

      Object.assign(state.config, {
        ...FALLBACK,
        ...data,
        features: { ...FALLBACK.features, ...(data.features ?? {}) },
        branding: { ...FALLBACK.branding, ...(data.branding ?? {}) },
      })
      state.error = false
    } catch {
      state.error = true
    } finally {
      state.loaded = true
      loadPromise = null
    }
  })()

  return loadPromise
}
