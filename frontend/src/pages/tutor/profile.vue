<script setup lang="ts">
import { useAuthStore } from '../../stores/auth'
import AdultConsentsSection from '../../components/consents/AdultConsentsSection.vue'

const auth = useAuthStore()
</script>

<template>
  <UDashboardPanel id="tutor-profile">
    <template #header>
      <UDashboardNavbar title="Perfil do tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard title="Resumo do perfil" icon="i-lucide-list-checks" variant="soft">
          <template #body>
            <div class="grid gap-4 text-sm md:grid-cols-2">
              <p>
                <span class="font-medium text-highlighted">Nome:</span>
                {{ auth.state.fullName || `${auth.state.firstName ?? ''} ${auth.state.lastName ?? ''}`.trim() || '—' }}
              </p>
              <p>
                <span class="font-medium text-highlighted">Correio eletrónico:</span>
                {{ auth.state.userEmail || '—' }}
              </p>
              <p>
                <span class="font-medium text-highlighted">Empresa:</span>
                {{ auth.state.companyName || '—' }}
              </p>
              <p>
                <span class="font-medium text-highlighted">Papel:</span>
                Tutor da Empresa
              </p>
            </div>
          </template>
        </UPageCard>

        <AdultConsentsSection />
      </div>
    </template>
  </UDashboardPanel>
</template>
