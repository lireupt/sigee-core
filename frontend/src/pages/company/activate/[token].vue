<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { HttpError, httpRequest } from '../../../lib/http'
import { useAuthStore } from '../../../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const companyName = ref('')
const email = ref('')
const form = reactive({
  password: '',
  password_confirm: ''
})

const token = computed(() => String(route.params.token || ''))

function summarize(caught: unknown, fallback: string) {
  if (caught instanceof HttpError && typeof caught.data === 'object' && caught.data && 'detail' in caught.data) {
    return String(caught.data.detail)
  }
  return caught instanceof Error ? caught.message : fallback
}

async function loadActivation() {
  if (!token.value) return
  loading.value = true
  error.value = ''
  try {
    const data = await httpRequest<{ company_name?: string, email?: string }>(`/api/company-access/activate/${token.value}/`)
    companyName.value = data.company_name || ''
    email.value = data.email || ''
  } catch (caught) {
    error.value = summarize(caught, 'Ligação de ativação inválida ou expirada.')
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (form.password !== form.password_confirm) {
    error.value = 'As palavras-passe não coincidem.'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const data = await httpRequest<{
      access?: string
      user?: { email?: string, role?: string }
    }>(`/api/company-access/activate/${token.value}/`, {
      method: 'POST',
      body: form
    })
    auth.setAuth({
      access: data.access ?? null,
      role: data.user?.role ?? 'company',
      email: data.user?.email ?? email.value
    })
    void router.push('/company/dashboard')
  } catch (caught) {
    error.value = summarize(caught, 'Não foi possível ativar o acesso.')
  } finally {
    submitting.value = false
  }
}

onMounted(loadActivation)
</script>

<template>
  <UPageCard
    title="Ativar acesso da empresa"
    :description="companyName ? `Defina uma palavra-passe para ${companyName}.` : 'Defina uma palavra-passe para aceder à área da empresa.'"
    icon="i-lucide-building-2"
    variant="subtle"
  >
    <template #body>
      <div class="space-y-5">
        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <div v-if="loading" class="text-sm text-toned">A validar ligação...</div>

        <form v-else-if="!error" class="space-y-5" @submit.prevent="submit">
          <UFormField label="Correio eletrónico">
            <UInput :model-value="email" disabled />
          </UFormField>
          <UFormField label="Palavra-passe">
            <UInput v-model="form.password" type="password" required />
          </UFormField>
          <UFormField label="Confirmar palavra-passe">
            <UInput v-model="form.password_confirm" type="password" required />
          </UFormField>
          <div class="flex flex-wrap gap-3">
            <UButton type="submit" label="Ativar acesso" :loading="submitting" />
            <UButton to="/company/login" color="neutral" variant="ghost" label="Voltar ao acesso" />
          </div>
        </form>
      </div>
    </template>
  </UPageCard>
</template>
