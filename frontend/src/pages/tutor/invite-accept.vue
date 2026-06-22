<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { parseApiFormErrors } from '../../utils/apiForm'
import { acceptTutorInvite, fetchTutorInviteAcceptInfo, type TutorInviteAcceptInfo } from '../../utils/companyArea'

const route = useRoute()
const router = useRouter()

const submitting = ref(false)
const loading = ref(true)
const error = ref<string | null>(null)
const fieldErrors = ref<Record<string, string>>({})
const success = ref(false)
const inviteInfo = ref<TutorInviteAcceptInfo | null>(null)
const form = reactive({
  password: '',
  passwordConfirm: '',
  first_name: '',
  last_name: ''
})

const token = String((route.params as Record<string, string | undefined>).token || '')
const shouldAskFirstName = computed(() => !inviteInfo.value?.first_name_locked)
const shouldAskLastName = computed(() => !inviteInfo.value?.last_name_locked)

function fieldError(name: string) {
  return fieldErrors.value[name] || ''
}

async function loadInvite() {
  loading.value = true
  error.value = null
  fieldErrors.value = {}
  try {
    if (!token) {
      error.value = 'Token de convite em falta.'
      return
    }
    inviteInfo.value = await fetchTutorInviteAcceptInfo(token)
    form.first_name = inviteInfo.value.first_name || ''
    form.last_name = inviteInfo.value.last_name || ''
  } catch (caught) {
    const parsed = parseApiFormErrors(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Convite inválido ou expirado.'
    )
    error.value = parsed.formError
    fieldErrors.value = parsed.fieldErrors
  } finally {
    loading.value = false
  }
}

async function submit() {
  error.value = null
  fieldErrors.value = {}
  if (!token) {
    error.value = 'Token de convite em falta.'
    return
  }
  if (shouldAskFirstName.value && !form.first_name.trim()) {
    fieldErrors.value = { first_name: 'Primeiro nome obrigatório.' }
    error.value = 'Existem campos obrigatórios por preencher.'
    return
  }
  if (shouldAskLastName.value && !form.last_name.trim()) {
    fieldErrors.value = { last_name: 'Apelido obrigatório.' }
    error.value = 'Existem campos obrigatórios por preencher.'
    return
  }
  if (form.password.length < 8) {
    error.value = 'A palavra-passe tem de ter pelo menos 8 caracteres.'
    return
  }
  if (form.password !== form.passwordConfirm) {
    error.value = 'As palavras-passe não coincidem.'
    return
  }
  submitting.value = true
  try {
    await acceptTutorInvite({
      token,
      password: form.password,
      password_confirm: form.passwordConfirm,
      first_name: form.first_name,
      last_name: form.last_name
    })
    success.value = true
    setTimeout(() => void router.push('/company/login'), 1500)
  } catch (caught: unknown) {
    const parsed = parseApiFormErrors(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível aceitar o convite.'
    )
    error.value = parsed.formError
    fieldErrors.value = parsed.fieldErrors
  } finally {
    submitting.value = false
  }
}

onMounted(loadInvite)
</script>

<template>
  <main class="min-h-screen flex items-center justify-center p-6">
    <UCard class="w-full max-w-md">
      <template #header>
        <h1 class="text-lg font-semibold">Aceitar convite — Tutor da empresa</h1>
      </template>
      <div v-if="loading" class="text-sm text-toned">
        A validar convite...
      </div>
      <div v-else-if="success" class="text-green-600 text-sm">
        Conta criada. Inicie sessão com o correio eletrónico e a palavra-passe definidos.
      </div>
      <form v-else class="space-y-4" @submit.prevent="submit">
        <div v-if="inviteInfo" class="rounded-lg border border-default px-4 py-3 text-sm">
          <p><span class="font-medium text-highlighted">Empresa:</span> {{ inviteInfo.company_name || '—' }}</p>
          <p><span class="font-medium text-highlighted">Correio eletrónico:</span> {{ inviteInfo.email }}</p>
          <p v-if="inviteInfo.position"><span class="font-medium text-highlighted">Função:</span> {{ inviteInfo.position }}</p>
          <p v-if="inviteInfo.default_location_name"><span class="font-medium text-highlighted">Unidade:</span> {{ inviteInfo.default_location_name }}</p>
        </div>

        <UFormField label="Primeiro nome" :required="shouldAskFirstName" :error="fieldError('first_name')">
          <UInput v-model="form.first_name" :disabled="inviteInfo?.first_name_locked" />
        </UFormField>
        <UFormField label="Apelido" :required="shouldAskLastName" :error="fieldError('last_name')">
          <UInput v-model="form.last_name" :disabled="inviteInfo?.last_name_locked" />
        </UFormField>
        <UFormField label="Palavra-passe" required :error="fieldError('password')">
          <UInput v-model="form.password" type="password" />
        </UFormField>
        <UFormField label="Confirmar palavra-passe" required :error="fieldError('password_confirm')">
          <UInput v-model="form.passwordConfirm" type="password" />
        </UFormField>
        <p v-if="error" class="text-sm text-red-600">{{ error }}</p>
        <UButton type="submit" color="primary" :loading="submitting" block>
          Aceitar e definir palavra-passe
        </UButton>
      </form>
    </UCard>
  </main>
</template>
