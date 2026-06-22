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

const links = computed<NavigationMenuItem[][]>(() => [[
  {
    label: 'Painel',
    icon: 'i-lucide-layout-dashboard',
    to: '/administrator/dashboard',
    active: route.path === '/administrator/dashboard',
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Perfil',
    icon: 'i-lucide-user-round',
    to: '/administrator/profile',
    active: route.path === '/administrator/profile',
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Administradores',
    icon: 'i-lucide-shield-check',
    to: '/administrator/admins',
    active: route.path.startsWith('/administrator/admins'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Super diretores',
    icon: 'i-lucide-users',
    to: '/administrator/super-directors',
    active: route.path.startsWith('/administrator/super-directors'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Anos letivos',
    icon: 'i-lucide-calendar-range',
    to: '/administrator/school-years',
    active: route.path.startsWith('/administrator/school-years'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Perfil institucional',
    icon: 'i-lucide-building-2',
    to: '/administrator/institution-profile',
    active: route.path.startsWith('/administrator/institution-profile'),
    onSelect: () => {
      open.value = false
    }
  },
  {
    label: 'Auditoria',
    icon: 'i-lucide-history',
    to: '/administrator/audit',
    active: route.path.startsWith('/administrator/audit'),
    onSelect: () => {
      open.value = false
    }
  }
], [{
  label: 'Portal de entrada',
  icon: 'i-lucide-door-open',
  to: '/',
  onSelect: () => {
    open.value = false
  }
}]])

const groups = computed(() => [{
  id: 'admin-links',
  label: 'Administração',
  items: links.value.flat().map(item => ({
    label: item.label,
    icon: item.icon,
    onSelect: () => {
      open.value = false
      if (typeof item.to === 'string') {
        void router.push(item.to)
      }
    }
  }))
}])
</script>

<template>
  <UDashboardGroup unit="rem" storage="local">
    <UDashboardSidebar
      id="platform-admin"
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
          :collapsed="isDesktop ? collapsed : false"
          :items="links[0]"
          orientation="vertical"
          tooltip
          popover
          highlight
        />

        <UNavigationMenu
          :collapsed="isDesktop ? collapsed : false"
          :items="links[1]"
          orientation="vertical"
          tooltip
          highlight
          class="mt-auto"
        />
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
