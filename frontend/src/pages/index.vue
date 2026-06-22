<script setup lang="ts">
import { computed } from 'vue'
import { getInstitutionConfig } from '../composables/useInstitutionConfig'

const institutionState = getInstitutionConfig()
const pageTitle = computed(() => `Entrar no ${institutionState.config.platform_name}`)
</script>

<template>
  <UPageCard
    :title="pageTitle"
    description="Escolha o tipo de acesso para continuar para a nova base do sistema."
    icon="i-lucide-door-open"
    variant="subtle"
  >
    <template #body>
      <div class="space-y-6">
        <p class="text-sm leading-6 text-toned">
          Nesta fase, a entrada pública e os fluxos de autenticação já vivem na nova interface.
          O painel autenticado passa a ser o ponto de chegada depois do acesso.
        </p>

        <div class="grid gap-4 sm:grid-cols-2">
          <UPageCard
            title="Escola / Direção"
            description="Acesso Google para contas académicas."
            icon="i-lucide-graduation-cap"
            orientation="horizontal"
            variant="outline"
          >
            <template #footer>
              <UButton
                to="/login"
                label="Entrar com Google"
                block
              />
            </template>
          </UPageCard>

          <UPageCard
            title="Empresa"
            description="Acesso por correio eletrónico e recuperação de acesso."
            icon="i-lucide-briefcase-business"
            orientation="horizontal"
            variant="outline"
          >
            <template #footer>
              <UButton
                to="/company/login"
                color="neutral"
                label="Entrar como empresa"
                block
              />
            </template>
          </UPageCard>
        </div>
      </div>
    </template>
  </UPageCard>
</template>
