<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { httpRequest } from '../lib/http'
import { HttpError } from '../lib/http'
import { renderGoogleButton } from '../composables/useGoogleLogin'
import { useLoading } from '../composables/useLoading'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()
const { withLoading } = useLoading()

const googleButton = ref<HTMLElement | null>(null)
const loading = ref(false)
const error = ref('')

async function handleGoogleCredential(credential: string) {
  loading.value = true
  error.value = ''

  try {
    await withLoading('A autenticar...', async () => {
      const inviteToken = sessionStorage.getItem('v2InviteToken')
      const target = await auth.loginWithGoogle(credential)

      if (inviteToken) {
        try {
          await httpRequest('/api/invites/accept/', {
            method: 'POST',
            body: { token: inviteToken }
          })
        } catch {
          // Mantemos o login concluído mesmo que a aceitação do convite falhe.
        } finally {
          sessionStorage.removeItem('v2InviteToken')
          sessionStorage.removeItem('v2InviteEmail')
        }
      }

      sessionStorage.removeItem('invitedEmail')
      sessionStorage.removeItem('invitationToken')
      await router.replace(target)
    })
  } catch (caught) {
    if (caught instanceof HttpError && typeof caught.data === 'object' && caught.data && 'detail' in caught.data) {
      error.value = String(caught.data.detail)
    } else {
      error.value = 'Falha na autenticação com Google.'
    }
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID

  if (!clientId) {
    error.value = 'VITE_GOOGLE_CLIENT_ID em falta.'
    return
  }

  if (!googleButton.value) {
    error.value = 'Botão Google indisponível.'
    return
  }

  try {
    await renderGoogleButton({
      clientId,
      element: googleButton.value,
      callback: handleGoogleCredential
    })
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : 'Falha ao carregar acesso Google.'
  }
})
</script>

<template>
  <UPageCard
    title="Acesso académico"
    description="Acesso reservado a contas académicas do SIGEE através da autenticação Google."
    icon="i-lucide-log-in"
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

        <div class="rounded-2xl border border-default bg-default p-5">
          <p class="mb-4 text-sm leading-6 text-toned">
            Este acesso destina-se apenas a direção, perfis académicos e estudantes. O acesso de empresa é feito numa página própria.
          </p>

          <div ref="googleButton" class="flex min-h-11 items-center" />

          <p v-if="loading" class="mt-3 text-sm text-toned">
            A autenticar...
          </p>
        </div>

        <div class="flex flex-wrap gap-3">
          <UButton to="/" color="neutral" variant="ghost" label="Voltar" />
          <UButton to="/company/login" color="neutral" variant="outline" label="Acesso empresa" />
        </div>
      </div>
    </template>
  </UPageCard>
</template>
