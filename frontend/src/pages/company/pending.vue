<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { httpRequest } from '../../lib/http'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()

const status = ref('pending_review')
const rejectionReason = ref('')

const title = computed(() => {
  if (status.value === 'rejected') {
    return 'Registo recusado'
  }

  if (status.value === 'approved') {
    return 'Conta aprovada'
  }

  return 'Registo submetido'
})

const message = computed(() => {
  if (status.value === 'rejected') {
    return 'A conta foi rejeitada pela escola.'
  }

  if (status.value === 'approved') {
    return 'A conta foi aprovada. Falta confirmar a participação anual e os cursos autorizados.'
  }

  return 'Registo submetido. Aguarde validação da escola.'
})

const badgeLabel = computed(() => {
  if (status.value === 'rejected') {
    return 'Rejeitado'
  }

  if (status.value === 'approved') {
    return 'Aprovado'
  }

  return 'Em análise'
})

const badgeColor = computed(() => {
  if (status.value === 'rejected') {
    return 'error' as const
  }

  if (status.value === 'approved') {
    return 'success' as const
  }

  return 'warning' as const
})

onMounted(async () => {
  try {
    if (!auth.state.bootstrapped) {
      await auth.bootstrapAuth()
    }

    if (!auth.state.accessToken) {
      return
    }

    const data = await httpRequest<{
      status?: string
      rejection_reason?: string
    }>('/api/companies/me/status/', {
      token: auth.state.accessToken
    })

    status.value = data.status || 'pending_review'
    rejectionReason.value = data.rejection_reason || ''
  } catch {
    // Mantemos o estado por defeito quando não existe sessão autenticada.
  }
})
</script>

<template>
  <UPageCard
    :title="title"
    :description="message"
    icon="i-lucide-hourglass"
    variant="subtle"
  >
    <template #body>
      <div class="space-y-5 text-center">
        <div class="flex justify-center">
          <UBadge :label="badgeLabel" :color="badgeColor" variant="soft" />
        </div>

        <p v-if="rejectionReason" class="text-sm text-error">
          Motivo: {{ rejectionReason }}
        </p>

        <p class="text-sm leading-6 text-toned">
          Receberá um correio eletrónico quando a conta for validada. Se já tentou iniciar sessão e foi bloqueado,
          isso é esperado enquanto o estado continuar pendente.
        </p>

        <p v-if="status === 'approved'" class="text-sm leading-6 text-toned">
          A aprovação da conta não substitui a ativação anual nem a autorização por curso. A empresa
          só pode operar quando estiver ativa no ano letivo em vigor e tiver cursos autorizados.
        </p>

        <p v-if="status === 'rejected'" class="text-sm leading-6 text-toned">
          Editar o perfil da empresa não volta automaticamente a conta para pendente.
        </p>

        <div class="flex flex-wrap justify-center gap-3">
          <UButton to="/company/login" label="Ir para acesso da empresa" />
          <UButton to="/" color="neutral" variant="outline" label="Voltar ao início" />
        </div>
      </div>
    </template>
  </UPageCard>
</template>
