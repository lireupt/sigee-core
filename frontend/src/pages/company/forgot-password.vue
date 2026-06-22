<script setup lang="ts">
import { ref } from 'vue'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()

const email = ref('')
const loading = ref(false)
const notice = ref('')

async function submit() {
  loading.value = true
  notice.value = ''

  try {
    await auth.requestBusinessPasswordReset(email.value)
  } catch {
    // Mantemos a resposta neutra independentemente do retorno do backend.
  } finally {
    notice.value = 'Se o correio eletrónico existir, enviámos instruções para redefinir a palavra-passe.'
    loading.value = false
  }
}
</script>

<template>
  <UPageCard
    title="Recuperação de acesso empresarial"
    description="Empresas e tutores convidados pela empresa podem redefinir a palavra-passe aqui."
    icon="i-lucide-key-round"
    variant="subtle"
  >
    <template #body>
      <form class="space-y-5" @submit.prevent="submit">
        <UAlert
          v-if="notice"
          color="primary"
          variant="soft"
          icon="i-lucide-mail-check"
          :title="notice"
        />

        <UFormField label="Correio eletrónico" name="email">
          <UInput v-model="email" type="email" class="w-full" placeholder="empresa@exemplo.pt" required />
        </UFormField>

        <div class="flex flex-wrap gap-3">
          <UButton type="submit" label="Enviar ligação" :loading="loading" />
          <UButton to="/company/login" color="neutral" variant="ghost" label="Voltar ao acesso" />
        </div>
      </form>
    </template>
  </UPageCard>
</template>
