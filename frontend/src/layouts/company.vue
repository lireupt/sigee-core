<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { NavigationMenuItem } from '@nuxt/ui'
import { useMediaQuery } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import {
  fetchCompanySettings,
  fetchCompanyStatus,
  type CompanyStatusPayload
} from '../utils/companyArea'
import { buildCompanyNavigationSections } from '../utils/companyNavigation'
import { dashboardSearchLabel, dashboardSearchPlaceholder } from '../utils/uiLocale'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const open = ref(false)
const isDesktop = useMediaQuery('(min-width: 1024px)')
const companyStatus = ref<CompanyStatusPayload | null>(null)
const usesTutors = ref(false)

function closeSidebar() {
  open.value = false
}

const links = computed(() =>
  buildCompanyNavigationSections(route.path, closeSidebar, {
    companyStatus: companyStatus.value,
    includeInternships: true,
    usesTutors: usesTutors.value
  })
)

const groups = computed(() => [{
  id: 'company-main',
  label: 'Empresa',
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

async function refreshCompanyStatus() {
  if (!auth.state.accessToken || auth.appRole.value !== 'company') {
    companyStatus.value = null
    usesTutors.value = false
    return
  }

  try {
    companyStatus.value = await fetchCompanyStatus(auth.state.accessToken)
  } catch {
    companyStatus.value = null
  }

  try {
    const settings = await fetchCompanySettings(auth.state.accessToken)
    usesTutors.value = settings.uses_tutors === true
  } catch {
    usesTutors.value = false
  }
}

function handleCompanySettingsUpdated() {
  void refreshCompanyStatus()
}

onMounted(() => {
  void refreshCompanyStatus()
  window.addEventListener('company-settings-updated', handleCompanySettingsUpdated)
})

onBeforeUnmount(() => {
  window.removeEventListener('company-settings-updated', handleCompanySettingsUpdated)
})

watch(() => route.fullPath, () => {
  void refreshCompanyStatus()
})

</script>

<template>
  <UDashboardGroup unit="rem" storage="local">
    <UDashboardSidebar
      id="company"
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
          :key="`company-section-${index}`"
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
