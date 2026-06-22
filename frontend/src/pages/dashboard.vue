<script setup lang="ts">
import { computed } from 'vue'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()

const summary = computed(() => [
  {
    title: 'Sessão ativa',
    value: auth.isAuthenticated.value ? 'Sim' : 'Não',
    icon: 'i-lucide-badge-check'
  },
  {
    title: 'Perfil',
    value: auth.roleLabel.value,
    icon: 'i-lucide-shield'
  },
  {
    title: 'Utilizador',
    value: auth.displayName.value,
    icon: 'i-lucide-user'
  }
])
</script>

<template>
  <UDashboardPanel id="dashboard">
    <template #header>
      <UDashboardNavbar title="Painel">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="grid gap-4 lg:grid-cols-3">
        <UPageCard
          v-for="item in summary"
          :key="item.title"
          :title="item.title"
          :description="item.value"
          :icon="item.icon"
          variant="subtle"
        />
      </div>

      <UPageCard
        class="mt-6"
        title="Migração em curso"
        description="A autenticação já entra no novo painel. As áreas internas por perfil serão ligadas na fase seguinte sem alterar endpoints, permissões ou regras de negócio."
        icon="i-lucide-layout-dashboard"
      />
    </template>
  </UDashboardPanel>
</template>
