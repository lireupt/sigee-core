<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AssignmentsAllPanel from '../../components/director/assignments/AssignmentsAllPanel.vue'
import UnassignedStudentsPanel from '../../components/director/assignments/UnassignedStudentsPanel.vue'
import AssignmentsAttentionPanel from '../../components/director/assignments/AssignmentsAttentionPanel.vue'
import AssignmentsClosurePanel from '../../components/director/assignments/AssignmentsClosurePanel.vue'

type AssignmentsTab = 'all' | 'unassigned' | 'attention' | 'closure'

const route = useRoute()
const router = useRouter()

const tabItems = [
  { label: 'Todas', value: 'all', icon: 'i-lucide-list' },
  { label: 'Sem estágio', value: 'unassigned', icon: 'i-lucide-search-check' },
  { label: 'Requer atenção', value: 'attention', icon: 'i-lucide-triangle-alert' },
  { label: 'Pendentes de fecho', value: 'closure', icon: 'i-lucide-clipboard-check' }
]
const tabsUi = {
  trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}

const validTabs = tabItems.map(item => item.value as AssignmentsTab)
const activeTab = ref<AssignmentsTab>('all')

function syncTabFromRoute() {
  const requested = String(route.query.tab || '').trim().toLowerCase() as AssignmentsTab
  activeTab.value = validTabs.includes(requested) ? requested : 'all'
}

watch(activeTab, (value) => {
  // Keep the active tab in the URL so deep links and the legacy-route
  // redirects (?tab=...) land on the right view. ``all`` stays implicit to
  // keep the canonical URL clean.
  const currentTab = String(route.query.tab || '')
  if (currentTab === value || (value === 'all' && !currentTab)) return

  const query = { ...route.query }
  if (value === 'all') {
    delete query.tab
  } else {
    query.tab = value
  }
  void router.replace({ query })
})

watch(() => route.query.tab, syncTabFromRoute)

onMounted(syncTabFromRoute)
</script>

<template>
  <UDashboardPanel id="director-assignments">
    <template #header>
      <UDashboardNavbar title="Direção de curso">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UTabs
          v-model="activeTab"
          :items="tabItems"
          :content="false"
          :ui="tabsUi"
          class="w-full"
        />

        <AssignmentsAllPanel v-if="activeTab === 'all'" />
        <UnassignedStudentsPanel v-else-if="activeTab === 'unassigned'" />
        <AssignmentsAttentionPanel v-else-if="activeTab === 'attention'" />
        <AssignmentsClosurePanel v-else-if="activeTab === 'closure'" />
      </div>
    </template>
  </UDashboardPanel>
</template>
