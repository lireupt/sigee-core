<script setup lang="ts">
import { computed, ref } from 'vue'
import type { NavigationMenuItem } from '@nuxt/ui'
import { useMediaQuery } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import { useDirectorOperationalState } from '../composables/useDirectorOperationalState'
import { dashboardSearchLabel, dashboardSearchPlaceholder } from '../utils/uiLocale'

const route = useRoute()
const router = useRouter()
const open = ref(false)
const isDesktop = useMediaQuery('(min-width: 1024px)')
// The composable is wired here so future refinements (e.g. greying-out items)
// can read the state without re-deriving it in this component.
useDirectorOperationalState()

function isRouteOrChild(path: string) {
  return route.path === path || route.path.startsWith(`${path}/`)
}

const links = computed<NavigationMenuItem[][]>(() => {
  const mainLinks: NavigationMenuItem[] = [
    {
      label: 'Painel',
      icon: 'i-lucide-layout-dashboard',
      to: '/director/dashboard',
      active: route.path === '/director/dashboard',
      onSelect: () => {
        open.value = false
      }
    }
  ]

  // Menus stay visible even without class scope so the user can navigate the
  // app in test environments. Per-page guards render a contextual waiting
  // message when ``isOperational`` is false. The "Empresas" entry remains
  // accessible because final activation/validation is the Super Director's.
  return [mainLinks, [
    {
    label: 'Estudantes',
    icon: 'i-lucide-graduation-cap',
    to: '/director/students',
    active: route.path.startsWith('/director/students'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Empresas',
    icon: 'i-lucide-building-2',
    to: '/director/companies',
    active: route.path.startsWith('/director/companies') || route.path.startsWith('/director/company-catalog'),
    children: [
      {
        label: 'Minhas empresas',
        icon: 'i-lucide-building-2',
        to: '/director/companies',
        active: route.path.startsWith('/director/companies')
      },
      {
        label: 'Catálogo de empresas',
        icon: 'i-lucide-book-open',
        to: '/director/company-catalog',
        active: route.path.startsWith('/director/company-catalog')
      }
    ],
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Propostas de estágio',
    icon: 'i-lucide-briefcase-business',
    to: '/director/offers',
    active: route.path.startsWith('/director/offers'),
    onSelect: () => {
      open.value = false
    }
  },
  // "Propostas" (candidaturas) was removed from the sidebar: it was a
  // read-only lens whose only actions redirected back to Propostas de estágio
  // (offer-review) or Estágios em curso. The candidatures of an offer are managed
  // inside the offer review screen; the /director/applications route is kept
  // alive for deep links but no longer clutters the navigation.
  {
    label: 'Estágios em curso',
    icon: 'i-lucide-book-user',
    to: '/director/assignments',
    // The hub bundles the former "Sem estágio", "Atenção" and
    // "Visão geral" pages as internal tabs. Keep the entry highlighted on the
    // legacy paths too, since they redirect into the hub.
    active:
      isRouteOrChild('/director/assignments') ||
      route.path.startsWith('/director/unassigned-students') ||
      route.path.startsWith('/director/assignments-attention') ||
      route.path.startsWith('/director/overview'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Diário de estágio',
    icon: 'i-lucide-clipboard-check',
    to: '/director/daily-logs',
    active: route.path.startsWith('/director/daily-logs') || route.path.startsWith('/director/timesheets'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Mapa final dos sumários',
    icon: 'i-lucide-file-text',
    to: '/director/daily-summary-reports',
    active: route.path.startsWith('/director/daily-summary-reports'),
    onSelect: () => {
      open.value = false
    }
  }
], [
  {
    label: 'Convites a Estudantes',
    icon: 'i-lucide-user-plus',
    to: '/director/invites',
    active: route.path.startsWith('/director/invites'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Convites a Empresas',
    icon: 'i-lucide-mail-plus',
    to: '/director/company-invites',
    active: route.path.startsWith('/director/company-invites'),
    onSelect: () => {
      open.value = false
    }
  },
  ]]
})

const groups = computed(() => [{
  id: 'director-main',
  label: 'Principal',
  items: (links.value[0] || []).map(item => ({
    label: item.label,
    icon: item.icon,
    onSelect: () => {
      open.value = false
      if (typeof item.to === 'string') {
        void router.push(item.to)
      }
    }
  }))
}, {
  id: 'director-operation',
  label: 'Gestão',
  items: (links.value[1] || []).map(item => ({
    label: item.label,
    icon: item.icon,
    onSelect: () => {
      open.value = false
      if (typeof item.to === 'string') {
        void router.push(item.to)
      }
    }
  }))
}, {
  id: 'director-invites',
  label: 'Convites',
  items: (links.value[2] || []).map(item => ({
    label: item.label,
    icon: item.icon,
    onSelect: () => {
      open.value = false
      if (typeof item.to === 'string') {
        void router.push(item.to)
      }
    }
  }))
}, {
  id: 'director-context',
  label: 'Contexto',
  items: []
}])
</script>

<template>
  <UDashboardGroup unit="rem" storage="local">
    <UDashboardSidebar
      id="director"
      v-model:open="open"
      collapsible
      resizable
      class="bg-elevated/25"
      :ui="{ footer: 'lg:border-t lg:border-default' }"
    >
      <template #header="{ collapsed }">
        <TeamsMenu :collapsed="isDesktop ? collapsed : false" />
      </template>

      <template #default="{ collapsed }">
        <UDashboardSearchButton
          :collapsed="isDesktop ? collapsed : false"
          :label="dashboardSearchLabel"
          class="bg-transparent ring-default"
        />

        <UNavigationMenu
          v-for="(section, index) in links"
          :key="`director-section-${index}`"
          :collapsed="isDesktop ? collapsed : false"
          :items="section"
          orientation="vertical"
          tooltip
          popover
          highlight
          :class="index === 0 ? '' : 'mt-4'"
        />

        <div class="mt-auto">
          <ActingContextSwitcher :collapsed="isDesktop ? collapsed : false" />
        </div>
      </template>

      <template #footer="{ collapsed }">
        <div class="flex min-w-0 max-w-full flex-col gap-1 pb-2" :class="(isDesktop ? collapsed : false) ? 'items-center' : ''">
          <NotificationBell :collapsed="isDesktop ? collapsed : false" />
          <UserMenu :collapsed="isDesktop ? collapsed : false" />
        </div>
      </template>
    </UDashboardSidebar>

    <UDashboardSearch :groups="groups" :placeholder="dashboardSearchPlaceholder" />

    <RouterView />
  </UDashboardGroup>
</template>
