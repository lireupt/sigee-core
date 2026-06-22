import type { NavigationMenuItem } from '@nuxt/ui'

export function buildTutorNavigationSections(
  routePath: string,
  closeSidebar: () => void
): NavigationMenuItem[][] {
  return [[
    {
      label: 'Painel',
      icon: 'i-lucide-layout-dashboard',
      to: '/tutor/dashboard',
      active: routePath === '/tutor/dashboard',
      onSelect: closeSidebar
    },
    {
      label: 'Propostas de estágio',
      icon: 'i-lucide-briefcase-business',
      to: '/tutor/internships',
      active: routePath.startsWith('/tutor/internships'),
      onSelect: closeSidebar
    },
    {
      label: 'Estágios em curso',
      icon: 'i-lucide-book-user',
      to: '/tutor/assignments',
      active: routePath.startsWith('/tutor/assignments'),
      onSelect: closeSidebar
    },
    {
      label: 'Revisões pendentes',
      icon: 'i-lucide-clipboard-check',
      to: '/tutor/review',
      active: routePath.startsWith('/tutor/review'),
      onSelect: closeSidebar
    }
  ]]
}
