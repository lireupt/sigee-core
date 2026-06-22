<script setup lang="ts">
import { computed, ref } from 'vue'
import type { NavigationMenuItem } from '@nuxt/ui'
import { useMediaQuery } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { dashboardSearchLabel, dashboardSearchPlaceholder } from '../utils/uiLocale'

// This shared layout only backs the student shell (and a minimal fallback for
// sessions whose role is still resolving). Every other role is redirected by
// the route guards to its own namespaced area, which renders a dedicated
// layout (director.vue, super-director.vue, company.vue, admin.vue, tutor.vue).
// The previous per-role menus that lived here were therefore unreachable and
// drifted out of sync with the dedicated layouts, so they were removed.

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const open = ref(false)
const isDesktop = useMediaQuery('(min-width: 1024px)')

function closeSidebar() {
  open.value = false
}

function navigationItem(item: Omit<NavigationMenuItem, 'onSelect'>): NavigationMenuItem {
  return {
    ...item,
    onSelect: () => {
      closeSidebar()
    }
  }
}

const fallbackLinks = computed<NavigationMenuItem[][]>(() => [[
  navigationItem({
    label: 'Sessão',
    icon: 'i-lucide-user-round',
    to: '/',
    active: route.path === '/'
  })
], [{
  label: 'Portal de entrada',
  icon: 'i-lucide-door-open',
  to: '/',
  onSelect: () => {
    closeSidebar()
  }
}]])

const studentLinks = computed<NavigationMenuItem[][]>(() => [[
  navigationItem({
    label: 'Painel',
    icon: 'i-lucide-layout-dashboard',
    to: '/student/dashboard',
    active: route.path.startsWith('/student/dashboard')
  }),
  navigationItem({
    label: 'Diário de estágio',
    icon: 'i-lucide-clipboard-check',
    to: '/student/daily-log',
    active: route.path.startsWith('/student/daily-log')
  }),
  navigationItem({
    label: 'Mapa final',
    icon: 'i-lucide-file-text',
    to: '/student/daily-summary-report',
    active: route.path.startsWith('/student/daily-summary-report')
  }),
  navigationItem({
    label: 'Propostas e estágios',
    icon: 'i-lucide-briefcase-business',
    to: '/student/assignments',
    active: route.path.startsWith('/student/assignments')
  })
]])

const activeLinks = computed(() =>
  auth.appRole.value === 'student' ? studentLinks.value : fallbackLinks.value
)

const shellId = computed(() => (auth.appRole.value === 'student' ? 'student' : 'default'))

const showSearch = computed(() => auth.appRole.value === 'student')

const groups = computed(() => {
  if (auth.appRole.value !== 'student') {
    return []
  }

  return [{
    id: 'student-main',
    label: 'Aluno',
    items: (studentLinks.value[0] || []).map(item => ({
      label: item.label,
      icon: item.icon,
      onSelect: () => {
        closeSidebar()
        if (typeof item.to === 'string') {
          void router.push(item.to)
        }
      }
    }))
  }]
})
</script>

<template>
  <UDashboardGroup unit="rem" storage="local">
    <UDashboardSidebar
      :id="shellId"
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
          v-if="showSearch"
          :collapsed="isDesktop ? collapsed : false"
          :label="dashboardSearchLabel"
          class="bg-transparent ring-default"
        />

        <UNavigationMenu
          v-for="(section, index) in activeLinks"
          :key="`default-section-${index}`"
          :collapsed="isDesktop ? collapsed : false"
          :items="section"
          orientation="vertical"
          tooltip
          popover
          :highlight="showSearch"
          :class="index === 0 ? '' : 'mt-4'"
        />
      </template>

      <template #footer="{ collapsed }">
        <div class="flex min-w-0 max-w-full flex-col gap-1 pb-2" :class="(isDesktop ? collapsed : false) ? 'items-center' : ''">
          <NotificationBell :collapsed="isDesktop ? collapsed : false" />
          <UserMenu :collapsed="isDesktop ? collapsed : false" />
        </div>
      </template>
    </UDashboardSidebar>

    <UDashboardSearch v-if="showSearch" :groups="groups" :placeholder="dashboardSearchPlaceholder" />

    <RouterView />
  </UDashboardGroup>
</template>
