<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useAuthStore } from '../../stores/auth'
import {
  fetchTutorFinalEvaluation,
  saveTutorFinalEvaluation,
  submitTutorFinalEvaluation,
  type TutorFinalEvaluation,
  type TutorFinalEvaluationPayload
} from '../../utils/tutorArea'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { withLoading } = useLoading()

const loading = ref(true)
const saving = ref(false)
const submitting = ref(false)
const error = ref<string | null>(null)
const successMessage = ref<string | null>(null)
const evaluation = ref<TutorFinalEvaluation | null>(null)

const form = reactive<TutorFinalEvaluationPayload>({
  tutor_name: '',
  tutor_phone: '',
  orientador_name: '',
  attendance_punctuality: 0,
  interpersonal_relationship: 0,
  integration_company_culture: 0,
  initiative: 0,
  technical_domain: 0,
  rigor_quality: 0,
  safety_rules: 0,
  technical_competences: 0,
  report: 0,
  observations: ''
})

const scoreFields: Array<{ key: keyof TutorFinalEvaluationPayload; label: string }> = [
  { key: 'attendance_punctuality', label: 'Assiduidade e pontualidade' },
  { key: 'interpersonal_relationship', label: 'Relacionamento interpessoal' },
  { key: 'integration_company_culture', label: 'Integração na cultura da empresa' },
  { key: 'initiative', label: 'Iniciativa' },
  { key: 'technical_domain', label: 'Domínio técnico' },
  { key: 'rigor_quality', label: 'Rigor e qualidade' },
  { key: 'safety_rules', label: 'Cumprimento de regras de segurança' },
  { key: 'technical_competences', label: 'Competências técnicas' },
  { key: 'report', label: 'Relatório/Sumário' }
]

const assignmentId = () => String(route.params.id || '')

const isLocked = (status?: string | null) =>
  ['submitted_by_company', 'reviewed_by_director', 'finalized'].includes((status || '').toLowerCase())

function hydrateForm(payload: TutorFinalEvaluation | null) {
  if (!payload) return
  form.tutor_name = payload.tutor_name || ''
  form.tutor_phone = payload.tutor_phone || ''
  form.orientador_name = payload.orientador_name || ''
  for (const { key } of scoreFields) {
    const raw = (payload as Record<string, unknown>)[key as string]
    ;(form as Record<string, unknown>)[key as string] = typeof raw === 'number' ? raw : 0
  }
  form.observations = payload.observations || ''
}

async function load() {
  loading.value = true
  error.value = null
  try {
    evaluation.value = await fetchTutorFinalEvaluation(assignmentId(), auth.state.accessToken)
    hydrateForm(evaluation.value)
  } catch {
    error.value = 'Não foi possível carregar a avaliação final.'
  } finally {
    loading.value = false
  }
}

onMounted(load)

watch(() => route.params.id, load)

async function save() {
  saving.value = true
  error.value = null
  successMessage.value = null
  try {
    evaluation.value = await saveTutorFinalEvaluation(assignmentId(), { ...form }, auth.state.accessToken)
    successMessage.value = 'Rascunho guardado.'
  } catch {
    error.value = 'Falhou a gravação do rascunho.'
  } finally {
    saving.value = false
  }
}

async function submit() {
  submitting.value = true
  error.value = null
  successMessage.value = null
  try {
    await withLoading('A submeter avaliação...', async () => {
      await saveTutorFinalEvaluation(assignmentId(), { ...form }, auth.state.accessToken)
      evaluation.value = await submitTutorFinalEvaluation(assignmentId(), auth.state.accessToken)
      successMessage.value = 'Avaliação submetida. A empresa institucional foi notificada.'
    })
  } catch {
    error.value = 'Falhou a submissão. Confirma que todos os campos obrigatórios estão preenchidos.'
  } finally {
    submitting.value = false
  }
}

function backToAssignment() {
  void router.push(`/tutor/assignments/${assignmentId()}`)
}
</script>

<template>
  <UDashboardPanel id="tutor-assignment-evaluation">
    <template #header>
      <UDashboardNavbar title="Área do tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold text-highlighted">Avaliação final do estágio</h1>
          <p class="text-sm text-toned">Preencha, guarde e submeta a avaliação final do aluno.</p>
        </div>

        <UButton
          label="Voltar"
          color="neutral"
          variant="outline"
          icon="i-lucide-arrow-left"
          @click="backToAssignment"
        />
      </div>

      <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">A carregar avaliação...</div>
      <template v-else>
        <UPageCard title="Submissão pelo tutor" icon="i-lucide-clipboard-check" variant="subtle">
          <template #body>
            <div class="flex items-center justify-between">
              <h2 class="text-base font-semibold text-highlighted">Submissão pelo tutor</h2>
              <UBadge v-if="evaluation?.status" variant="subtle">
                {{ evaluation.status }}
              </UBadge>
            </div>
          <p class="mt-3 text-sm text-toned">
            Submete a avaliação final. A empresa institucional fica em modo de consulta e
            é notificada quando a submissão for concluída. Não é necessária validação
            adicional da empresa nesta fase.
          </p>
          </template>
        </UPageCard>

        <UPageCard title="Identificação" icon="i-lucide-id-card" variant="subtle">
          <template #body>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <UFormField label="Nome do tutor" required>
              <UInput v-model="form.tutor_name" :disabled="isLocked(evaluation?.status)" />
            </UFormField>
            <UFormField label="Contacto do tutor">
              <UInput v-model="form.tutor_phone" :disabled="isLocked(evaluation?.status)" />
            </UFormField>
            <UFormField label="Orientador (escola)" required>
              <UInput v-model="form.orientador_name" :disabled="isLocked(evaluation?.status)" />
            </UFormField>
          </div>
          </template>
        </UPageCard>

        <UPageCard title="Critérios (0-5)" icon="i-lucide-list-checks" variant="subtle">
          <template #body>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <UFormField v-for="field in scoreFields" :key="String(field.key)" :label="field.label" required>
              <UInput
                type="number"
                :min="0"
                :max="5"
                :model-value="form[field.key] as number"
                :disabled="isLocked(evaluation?.status)"
                @update:model-value="(value: unknown) => ((form as Record<string, unknown>)[field.key as string] = Number(value))"
              />
            </UFormField>
          </div>
          </template>
        </UPageCard>

        <UPageCard title="Observações" icon="i-lucide-file-text" variant="subtle">
          <template #body>
          <UTextarea
            v-model="form.observations"
            :rows="4"
            :disabled="isLocked(evaluation?.status)"
            placeholder="Comentários gerais sobre o estágio (opcional)"
          />
          </template>
        </UPageCard>

        <div class="flex flex-wrap items-center gap-3">
          <UButton
            color="neutral"
            variant="outline"
            :loading="saving"
            :disabled="isLocked(evaluation?.status)"
            @click="save"
          >
            Guardar rascunho
          </UButton>
          <UButton
            color="primary"
            :loading="submitting"
            :disabled="isLocked(evaluation?.status)"
            @click="submit"
          >
            Submeter avaliação
          </UButton>
        </div>

        <p v-if="successMessage" class="text-sm text-green-600">{{ successMessage }}</p>
        <p v-if="error" class="text-sm text-red-600">{{ error }}</p>
      </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
