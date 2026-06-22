<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { HttpError } from '../../lib/http'
import { useAuthStore } from '../../stores/auth'

const router = useRouter()
const auth = useAuthStore()
const { withLoading } = useLoading()

const state = reactive({
  email: '',
  password: ''
})

const loading = ref(false)
const error = ref('')

async function submit() {
  loading.value = true
  error.value = ''

  try {
    await withLoading('A iniciar sessão...', async () => {
      const normalizedEmail = state.email.trim().toLowerCase()
      state.email = normalizedEmail

      const target = await auth.loginBusiness(normalizedEmail, state.password)
      await router.replace(target)
    })
  } catch (caught) {
    if (caught instanceof HttpError && caught.status === 401) {
      error.value = 'Correio eletrónico ou palavra-passe incorretos.'
    } else if (caught instanceof Error) {
      error.value = caught.message || 'Não foi possível iniciar sessão.'
    } else {
      error.value = 'Não foi possível iniciar sessão.'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <UPageCard
    title="Acesso empresa e tutor"
    description="Acesso por correio eletrónico para empresas e tutores da empresa."
    icon="i-lucide-briefcase-business"
    variant="subtle"
  >
    <template #body>
      <div class="space-y-5">
        <div class="rounded-xl border border-default bg-elevated/20 px-4 py-3">
          <p class="text-sm text-toned">
            Empresas institucionais e tutores convidados pela empresa usam este mesmo acesso. Após entrar, será encaminhado para a área certa automaticamente.
          </p>
          <p class="mt-1 text-sm text-toned">
            Se ainda não tem conta de empresa, registe a sua empresa. Tutores recebem convite por correio eletrónico com ligação para definir a palavra-passe.
          </p>
        </div>

        <form class="space-y-5" @submit.prevent="submit">
          <UAlert
            v-if="error"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="error"
          />

          <UFormField label="Correio eletrónico" name="email">
            <UInput
              v-model="state.email"
              type="email"
              placeholder="empresa@exemplo.pt"
              class="w-full"
              required
            />
          </UFormField>

          <UFormField label="Palavra-passe" name="password">
            <UInput
              v-model="state.password"
              type="password"
              placeholder="Introduza a palavra-passe"
              class="w-full"
              required
            />
          </UFormField>

          <div class="flex flex-wrap gap-3">
            <UButton type="submit" label="Entrar" :loading="loading" />
            <UButton
              to="/company/register"
              color="neutral"
              variant="soft"
              label="Não tem conta? Registe a sua empresa"
            />
            <UButton
              to="/company/forgot-password"
              color="neutral"
              variant="ghost"
              label="Recuperar palavra-passe"
            />
            <UButton
              to="/"
              color="neutral"
              variant="outline"
              label="Voltar"
            />
          </div>
        </form>
      </div>
    </template>
  </UPageCard>
</template>
