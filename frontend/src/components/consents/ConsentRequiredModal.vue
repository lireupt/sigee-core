<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useAuthStore } from '../../stores/auth'
import { acceptConsent } from '../../utils/consents'
import { HttpError } from '../../lib/http'

const auth = useAuthStore()

const submitting = ref(false)
const confirmed = ref(false)
const errorMessage = ref('')

// The modal is blocking and only ever applies to adults. Students always have
// requiresConsentModal === false on the backend, so this never opens for them.
const open = computed(() => auth.requiresConsentModal.value && auth.state.identityType !== 'student')

const pending = computed(() => auth.consentState.value.pendingRequiredConsents)
const active = computed(() => pending.value[0] ?? null)
const remainingCount = computed(() => pending.value.length)

watch(active, () => {
  confirmed.value = false
  errorMessage.value = ''
})

async function accept() {
  if (!active.value || !confirmed.value || submitting.value) {
    return
  }
  submitting.value = true
  errorMessage.value = ''
  try {
    await acceptConsent(active.value.id)
    confirmed.value = false
    // Refresh identity so the consent flags (and remaining pending list) update.
    await auth.syncIdentity({ force: true })
  } catch (error) {
    errorMessage.value
      = error instanceof HttpError
        ? error.message
        : 'Não foi possível registar a aceitação. Tente novamente.'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <UModal
    :open="open"
    :dismissible="false"
    :close="false"
    :title="active?.title || 'Consentimento obrigatório'"
    :description="active ? `Versão ${active.version}` : ''"
    :ui="{ content: 'max-w-2xl' }"
  >
    <template #body>
      <div v-if="active" class="max-h-[75dvh] space-y-5 overflow-y-auto">
        <UAlert
          icon="i-lucide-shield-check"
          color="primary"
          variant="soft"
          title="Antes de continuar"
          description="Para utilizar a plataforma é necessário aceitar este consentimento."
        />

        <p v-if="active.description" class="text-sm text-toned">
          {{ active.description }}
        </p>

        <div
          class="max-h-72 overflow-y-auto whitespace-pre-line rounded-2xl border border-default bg-default px-4 py-3 text-sm text-toned"
        >
          {{ active.content }}
        </div>

        <UCheckbox
          v-model="confirmed"
          label="Li e aceito o consentimento acima descrito."
        />

        <p v-if="errorMessage" class="text-sm text-error">
          {{ errorMessage }}
        </p>

        <div class="flex items-center justify-between gap-3">
          <p v-if="remainingCount > 1" class="text-xs text-muted">
            {{ remainingCount }} consentimentos por aceitar.
          </p>
          <span v-else />
          <UButton
            label="Aceito e quero continuar"
            icon="i-lucide-check"
            :loading="submitting"
            :disabled="!confirmed"
            @click="accept"
          />
        </div>
      </div>
    </template>
  </UModal>
</template>
