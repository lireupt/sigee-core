<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchProfileConsents, type AcceptedConsent } from '../../utils/consents'
import { HttpError } from '../../lib/http'

const loading = ref(true)
const errorMessage = ref('')
const accepted = ref<AcceptedConsent[]>([])

const reviewOpen = ref(false)
const reviewing = ref<AcceptedConsent | null>(null)

function formatDate(value: string) {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString('pt-PT', { dateStyle: 'medium', timeStyle: 'short' })
  } catch {
    return value
  }
}

function openReview(consent: AcceptedConsent) {
  reviewing.value = consent
  reviewOpen.value = true
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await fetchProfileConsents()
    accepted.value = data.accepted || []
  } catch (error) {
    errorMessage.value
      = error instanceof HttpError ? error.message : 'Não foi possível carregar os consentimentos.'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <UPageCard
    title="Consentimentos"
    description="Consentimentos aceites nesta conta. Pode rever o conteúdo a qualquer momento."
    variant="subtle"
  >
    <template #body>
      <div class="max-h-[80dvh] space-y-3 overflow-y-auto text-sm">
        <p v-if="loading" class="text-muted">
          A carregar consentimentos...
        </p>
        <p v-else-if="errorMessage" class="text-error">
          {{ errorMessage }}
        </p>
        <p v-else-if="!accepted.length" class="text-muted">
          Ainda não existem consentimentos aceites.
        </p>

        <div
          v-for="consent in accepted"
          v-else
          :key="consent.acceptance_id"
          class="flex items-start justify-between gap-4 rounded-2xl border border-default bg-default px-4 py-3"
        >
          <div class="min-w-0">
            <p class="font-medium text-highlighted">
              {{ consent.title }}
            </p>
            <p class="mt-1 text-xs text-muted">
              Versão {{ consent.version }} · Aceite em {{ formatDate(consent.accepted_at) }}
            </p>
          </div>
          <UButton
            label="Rever consentimento"
            color="neutral"
            variant="outline"
            size="sm"
            icon="i-lucide-eye"
            @click="openReview(consent)"
          />
        </div>
      </div>
    </template>
  </UPageCard>

  <UModal
    v-model:open="reviewOpen"
    :title="reviewing?.title || 'Consentimento'"
    :description="reviewing ? `Versão ${reviewing.version}` : ''"
    :ui="{ content: 'max-w-2xl' }"
  >
    <template #body>
      <div v-if="reviewing" class="space-y-4">
        <p v-if="reviewing.description" class="text-sm text-toned">
          {{ reviewing.description }}
        </p>
        <div
          class="max-h-80 overflow-y-auto whitespace-pre-line rounded-2xl border border-default bg-default px-4 py-3 text-sm text-toned"
        >
          {{ reviewing.content }}
        </div>
        <p class="text-xs text-muted">
          Aceite em {{ formatDate(reviewing.accepted_at) }}
        </p>
        <div class="flex justify-end">
          <UButton
            label="Fechar"
            color="neutral"
            variant="subtle"
            @click="reviewOpen = false"
          />
        </div>
      </div>
    </template>
  </UModal>
</template>
