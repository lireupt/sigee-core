<script setup lang="ts">
import { computed, ref } from 'vue'
import type { NavigationMenuItem } from '@nuxt/ui'
import { useMediaQuery } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import { dashboardSearchLabel, dashboardSearchPlaceholder } from '../utils/uiLocale'

const route = useRoute()
const router = useRouter()
const open = ref(false)
const isDesktop = useMediaQuery('(min-width: 1024px)')

function isRouteOrChild(path: string) {
  return route.path === path || route.path.startsWith(`${path}/`)
}

const links = computed<NavigationMenuItem[][]>(() => [[
  {
    label: 'Painel',
    icon: 'i-lucide-layout-dashboard',
    to: '/super-director/dashboard',
    active: route.path === '/super-director/dashboard',
    onSelect: () => {
      open.value = false
    }
  },
], [
  {
    label: 'Estudantes',
    icon: 'i-lucide-graduation-cap',
    to: '/super-director/students',
    active:
      isRouteOrChild('/super-director/students') && !route.path.startsWith('/super-director/students/invites'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Empresas',
    icon: 'i-lucide-building-2',
    to: '/super-director/companies',
    active: route.path.startsWith('/super-director/companies'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Aprovação de empresas',
    icon: 'i-lucide-shield-check',
    to: '/super-director/company-association-requests',
    active: route.path.startsWith('/super-director/company-association-requests'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Interesses',
    icon: 'i-lucide-send',
    to: '/super-director/applications',
    active: isRouteOrChild('/super-director/applications'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Estágios em curso',
    icon: 'i-lucide-briefcase-business',
    to: '/super-director/assignments',
    active:
      isRouteOrChild('/super-director/assignments') ||
      route.path.startsWith('/super-director/timesheets'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Organização Escolar',
    icon: 'i-lucide-workflow',
    to: '/super-director/groups',
    active:
      route.path.startsWith('/super-director/groups') ||
      route.path.startsWith('/super-director/directors') ||
      route.path.startsWith('/super-director/director-assignments') ||
      route.path.startsWith('/super-director/courses') ||
      route.path.startsWith('/super-director/class-groups') ||
      route.path.startsWith('/super-director/annual-class-groups') ||
      route.path.startsWith('/super-director/document-templates') ||
      route.path.startsWith('/super-director/student-history'),
    children: [
      {
        label: 'Cursos',
        icon: 'i-lucide-book-open-text',
        to: '/super-director/courses'
      },
      {
        label: 'Diretores de Curso',
        icon: 'i-lucide-users',
        to: '/super-director/director-assignments'
      },
      {
        label: 'Turmas base',
        icon: 'i-lucide-list',
        to: '/super-director/class-groups'
      },
      {
        label: 'Turmas do ano letivo',
        icon: 'i-lucide-calendar-range',
        to: '/super-director/annual-class-groups'
      },
      {
        label: 'Áreas de responsabilidade',
        icon: 'i-lucide-workflow',
        to: '/super-director/groups'
      },
      {
        label: 'Biblioteca de Documentos',
        icon: 'i-lucide-file-text',
        to: '/super-director/document-templates'
      },
      {
        label: 'Histórico Académico',
        icon: 'i-lucide-history',
        to: '/super-director/student-history'
      }
    ],
    onSelect: () => {
      open.value = false
    }
  },
], [
  {
    label: 'Convites',
    icon: 'i-lucide-mail',
    to: '/super-director/invites',
    active:
      route.path === '/super-director/invites' ||
      route.path.startsWith('/super-director/company-invites') ||
      route.path.startsWith('/super-director/students/invites') ||
      route.path.startsWith('/super-director/invites/students'),
    onSelect: () => {
      open.value = false
    }
  }
]])

const groups = computed(() => [{
  id: 'super-director-main',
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
  id: 'super-director-monitoring',
  label: 'Acompanhamento geral',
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
  id: 'super-director-governance',
  label: 'Organização Escolar',
  items: ((links.value[1] || []).find(item => item.children)?.children || []).map(item => ({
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
  id: 'super-director-invites',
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
  id: 'super-director-context',
  label: 'Contexto',
  items: []
}])
</script>

<template>
  <UDashboardGroup unit="rem" storage="local">
    <UDashboardSidebar
      id="super-director"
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
          :key="`super-director-section-${index}`"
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
