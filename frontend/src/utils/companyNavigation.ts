import type { NavigationMenuItem } from '@nuxt/ui'

import type { CompanyStatusPayload } from './companyArea'

export function shouldShowCompanyOnboardingNav(status: CompanyStatusPayload | null | undefined) {
  return status ? status.profile_completed !== true : false
}

export function buildCompanyNavigationSections(
  routePath: string,
  closeSidebar: () => void,
  options: {
    companyStatus?: CompanyStatusPayload | null
    includeInternships?: boolean
    usesTutors?: boolean
  } = {}
): NavigationMenuItem[][] {
  const sections: NavigationMenuItem[][] = [[
    {
      label: 'Painel',
      icon: 'i-lucide-layout-dashboard',
      to: '/company/dashboard',
      active: routePath === '/company/dashboard',
      onSelect: closeSidebar
    }
  ]]

  if (options.includeInternships !== false) {
    sections[0].push({
      label: 'Propostas de estágio',
      icon: 'i-lucide-briefcase-business',
      to: '/company/internships',
      active: routePath.startsWith('/company/internships'),
      onSelect: closeSidebar
    })
    sections[0].push({
      label: 'Estágios em curso',
      icon: 'i-lucide-book-user',
      to: '/company/assignments',
      active: routePath.startsWith('/company/assignments'),
      onSelect: closeSidebar
    })
  }

  sections[0].push({
    label: 'Modo tutor',
    icon: 'i-lucide-user-round-cog',
    to: '/company/tutor-mode',
    active: routePath.startsWith('/company/tutor-mode'),
    onSelect: closeSidebar
  })

  if (options.usesTutors) {
    const tutorSection: NavigationMenuItem[] = [
      {
        label: 'Tutores',
        icon: 'i-lucide-users',
        to: '/company/tutors',
        active: routePath.startsWith('/company/tutors'),
        onSelect: closeSidebar
      },
      {
        label: 'Unidades',
        icon: 'i-lucide-building-2',
        to: '/company/locations',
        active: routePath.startsWith('/company/locations'),
        onSelect: closeSidebar
      },
      {
        label: 'Convites',
        icon: 'i-lucide-mail-plus',
        to: '/company/tutor-invites',
        active: routePath.startsWith('/company/tutor-invites'),
        onSelect: closeSidebar
      }
    ]
    sections.push(tutorSection)
  }

  if (shouldShowCompanyOnboardingNav(options.companyStatus)) {
    sections[0].push({
      label: 'Registo',
      icon: 'i-lucide-clipboard-check',
      to: '/company/onboarding',
      active: routePath.startsWith('/company/onboarding'),
      onSelect: closeSidebar
    })
  }

  return sections
}
