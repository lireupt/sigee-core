<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { HttpError } from '../../lib/http'
import { useAuthStore } from '../../stores/auth'

const route = useRoute()
const auth = useAuthStore()

const form = reactive({
  password1: '',
  password2: ''
})

const loading = ref(false)
const error = ref('')
const success = ref(false)

const uid = computed(() => String(route.query.uid ?? ''))
const token = computed(() => String(route.query.token ?? ''))
const missingParams = computed(() => !uid.value || !token.value)

async function submit() {
  error.value = ''
  success.value = false

  if (form.password1 !== form.password2) {
    error.value = 'As palavras-passe não coincidem.'
    return
  }

  loading.value = true

  try {
    await auth.confirmBusinessPasswordReset({
      uid: uid.value,
      token: token.value,
      password1: form.password1,
      password2: form.password2
    })

    success.value = true
  } catch (caught) {
    if (caught instanceof HttpError && typeof caught.data === 'object' && caught.data && 'detail' in caught.data) {
      error.value = String(caught.data.detail)
    } else if (caught instanceof Error) {
      error.value = caught.message
    } else {
      error.value = 'Não foi possível atualizar a palavra-passe.'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <UPageCard
    title="Definir nova palavra-passe"
    description="Escolha uma nova palavra-passe para concluir a recuperação de acesso."
    icon="i-lucide-shield-check"
    variant="subtle"
  >
    <template #body>
      <div class="space-y-5">
        <UAlert
          v-if="missingParams"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          title="Ligação inválida ou incompleta."
        />

        <form v-else class="space-y-5" @submit.prevent="submit">
          <UFormField label="Nova palavra-passe" name="password1">
            <UInput
              v-model="form.password1"
              type="password"
              class="w-full"
              placeholder="Introduza a nova palavra-passe"
              required
            />
          </UFormField>

          <UFormField label="Confirmar palavra-passe" name="password2">
            <UInput
              v-model="form.password2"
              type="password"
              class="w-full"
              placeholder="Repita a nova palavra-passe"
              required
            />
          </UFormField>

          <div class="flex flex-wrap gap-3">
            <UButton type="submit" label="Guardar palavra-passe" :loading="loading" />
            <UButton to="/company/login" color="neutral" variant="ghost" label="Voltar ao acesso" />
          </div>
        </form>

        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <UAlert
          v-if="success"
          color="primary"
          variant="soft"
          icon="i-lucide-check-circle"
          title="Palavra-passe atualizada com sucesso."
        />
      </div>
    </template>
  </UPageCard>
</template>
