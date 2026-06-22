<script setup lang="ts">
import { onMounted } from 'vue'
import { getInstitutionConfig, loadInstitutionConfig } from '../composables/useInstitutionConfig'

const institutionState = getInstitutionConfig()

onMounted(() => {
  void loadInstitutionConfig()
})
</script>

<template>
  <div class="min-h-screen bg-default">
    <div class="mx-auto flex min-h-screen w-full max-w-7xl flex-col lg:flex-row">
      <aside class="flex flex-1 flex-col justify-between border-default px-6 py-8 sm:px-10 lg:border-r lg:px-12 lg:py-12">
        <div class="space-y-10">
          <RouterLink to="/" class="inline-flex items-center gap-3 text-sm font-semibold text-highlighted">
            <span class="flex size-10 items-center justify-center overflow-hidden rounded-2xl border border-default bg-default">
              <img src="/logo.svg" :alt="`Logótipo ${institutionState.config.platform_name}`" class="size-7 object-contain">
            </span>
            <span>{{ institutionState.config.platform_name }}</span>
          </RouterLink>

          <div class="max-w-xl space-y-6">
            <UBadge color="primary" variant="soft" label="Frontend base oficial" />
            <div class="space-y-4">
              <h1 class="max-w-lg text-4xl font-semibold tracking-tight text-highlighted sm:text-5xl">
                Entrada unificada para escolas e empresas.
              </h1>
              <p class="max-w-xl text-base leading-7 text-toned">
                Esta fase concentra a autenticação e os fluxos públicos do SIGEE no novo modelo,
                preservando a lógica do sistema atual e preparando a migração do painel autenticado.
              </p>
            </div>
          </div>
        </div>

        <div class="grid gap-4 sm:grid-cols-2">
          <UPageCard
            title="Acesso académico"
            description="Acesso Google para perfis de escola, direção e estudantes."
            icon="i-lucide-graduation-cap"
            variant="subtle"
          />
          <UPageCard
            title="Acesso empresa"
            description="Acesso por correio eletrónico e recuperação de palavra-passe sem alterar o servidor."
            icon="i-lucide-briefcase-business"
            variant="subtle"
          />
        </div>
      </aside>

      <main class="flex flex-1 items-center justify-center px-6 py-10 sm:px-10 lg:px-12">
        <div class="w-full max-w-xl">
          <RouterView />
        </div>
      </main>
    </div>
  </div>
</template>
