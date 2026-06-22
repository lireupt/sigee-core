<script setup lang="ts">
import { computed } from 'vue'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()

const STATUS_LABELS: Record<string, string> = {
  pending: 'Pendente',
  collected: 'Recolhida',
  revoked: 'Revogada',
  not_required: 'Não aplicável'
}

type BadgeColor = 'primary' | 'secondary' | 'success' | 'info' | 'warning' | 'error' | 'neutral'

const STATUS_COLORS: Record<string, BadgeColor> = {
  pending: 'warning',
  collected: 'success',
  revoked: 'error',
  not_required: 'neutral'
}

const status = computed(() => auth.studentGuardianConsentStatus.value || 'not_required')
const statusLabel = computed(() => STATUS_LABELS[status.value] || STATUS_LABELS.not_required)
const statusColor = computed<BadgeColor>(() => STATUS_COLORS[status.value] || 'neutral')
</script>

<template>
  <UPageCard
    title="Autorização do Encarregado de Educação"
    description="Estado informativo da autorização parental."
    variant="outline"
  >
    <template #body>
      <div class="space-y-3 text-sm text-toned">
        <div class="flex items-center gap-3">
          <span class="text-xs uppercase tracking-wide text-muted">Estado</span>
          <UBadge :color="statusColor" variant="subtle" :label="statusLabel" />
        </div>
        <p class="text-muted">
          A autorização do Encarregado de Educação será gerida pela escola. Este estado não impede a
          utilização da plataforma.
        </p>
      </div>
    </template>
  </UPageCard>
</template>
