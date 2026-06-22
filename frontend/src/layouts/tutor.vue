<script setup lang="ts">
import { computed, ref } from 'vue'
import type { NavigationMenuItem } from '@nuxt/ui'
import { useMediaQuery } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import { buildTutorNavigationSections } from '../utils/tutorNavigation'
import { dashboardSearchLabel, dashboardSearchPlaceholder } from '../utils/uiLocale'

const route = useRoute()
const router = useRouter()
const open = ref(false)
const isDesktop = useMediaQuery('(min-width: 1024px)')

function closeSidebar() {
  open.value = false
}

const links = computed(() => buildTutorNavigationSections(route.path, closeSidebar))

const groups = computed(() => [{
  id: 'tutor-main',
  label: 'Tutor',
  items: links.value.flat().map((item: NavigationMenuItem) => ({
    label: item.label,
    icon: item.icon,
    onSelect: () => {
      closeSidebar()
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
      id="tutor"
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
          :key="`tutor-section-${index}`"
          :collapsed="isDesktop ? collapsed : false"
          :items="section"
          orientation="vertical"
          tooltip
          popover
          highlight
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

    <UDashboardSearch :groups="groups" :placeholder="dashboardSearchPlaceholder" />

    <RouterView />
  </UDashboardGroup>
</template>
