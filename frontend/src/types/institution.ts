export type InstitutionFeatures = {
  super_director: boolean
  company_tutor_workflow: boolean
  daily_log_validation: boolean
  retroactive_correction: boolean
}

export type InstitutionBranding = {
  logo_url: string | null
  primary_color: string | null
  secondary_color: string | null
  website_url: string | null
}

export type InstitutionConfig = {
  product_name: string
  platform_name: string
  institution_name: string
  institution_short_name: string
  country: string
  language: string
  timezone: string
  public_domain: string
  support_email: string | null
  privacy_policy_url: string | null
  terms_url: string | null
  auth_provider: string
  allowed_email_domains: string[]
  student_email_preview_template: string | null
  features: InstitutionFeatures
  branding: InstitutionBranding
}
