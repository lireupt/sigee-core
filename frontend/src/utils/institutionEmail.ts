const FALLBACK_DOMAIN = 'escola.example'

export function getPrimaryInstitutionDomain(
  allowedDomains: ReadonlyArray<string> | null | undefined
): string {
  return allowedDomains?.[0]?.trim() || FALLBACK_DOMAIN
}

export function institutionEmailPlaceholder(
  localPart: string,
  allowedDomains: ReadonlyArray<string> | null | undefined
): string {
  return `${localPart}@${getPrimaryInstitutionDomain(allowedDomains)}`
}
