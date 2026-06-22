<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  formatStudentDateTime,
  studentDailyLogEvidenceTypeLabel,
  type DailyLogEvidence
} from '../../utils/student'

export type DailyLogEntryFormState = {
  entry_date: string
  hours: number | null
  source_type: 'planned' | 'compensation' | 'extraordinary'
  extraordinary_reason: string
  activities_summary: string
  observations_by_student: string
  status: 'draft' | 'submitted'
}

type DailyLogEntryFormInput = Partial<DailyLogEntryFormState>
type DailyLogFieldErrors = Partial<Record<keyof DailyLogEntryFormState | 'assignment' | 'non_field_errors', string>>

const props = withDefaults(defineProps<{
  entry?: DailyLogEntryFormInput | null
  entryId?: number | string | null
  lockDate?: boolean
  evidences?: DailyLogEvidence[]
  evidenceLoading?: boolean
  evidenceUploading?: boolean
  evidenceError?: string
  readonly?: boolean
  saving?: boolean
  error?: string
  fieldErrors?: DailyLogFieldErrors
}>(), {
  entry: null,
  entryId: null,
  lockDate: false,
  evidences: () => [],
  evidenceLoading: false,
  evidenceUploading: false,
  evidenceError: '',
  readonly: false,
  saving: false,
  error: '',
  fieldErrors: () => ({})
})

const emit = defineEmits<{
  cancel: []
  save: [payload: DailyLogEntryFormState]
  submit: [payload: DailyLogEntryFormState]
  uploadEvidence: [payload: { file: File, caption?: string, draftState?: DailyLogEntryFormState }]
  removeEvidence: [evidenceId: number | string]
}>()

const state = reactive<DailyLogEntryFormState>({
  entry_date: '',
  hours: null,
  source_type: 'planned',
  extraordinary_reason: '',
  activities_summary: '',
  observations_by_student: '',
  status: 'draft'
})
const evidenceCaption = ref('')
const selectedEvidenceFile = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const isDragging = ref(false)

function normalizeHours(value: unknown) {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function hydrate(entry?: DailyLogEntryFormInput | null) {
  state.entry_date = entry?.entry_date || ''
  state.hours = normalizeHours(entry?.hours)
  state.source_type = entry?.source_type === 'extraordinary' ? 'extraordinary' : entry?.source_type === 'compensation' ? 'compensation' : 'planned'
  state.extraordinary_reason = entry?.extraordinary_reason || ''
  state.activities_summary = entry?.activities_summary || ''
  state.observations_by_student = entry?.observations_by_student || ''
  state.status = entry?.status === 'submitted' ? 'submitted' : 'draft'
}

watch(
  () => props.entry,
  (entry) => {
    hydrate(entry)
  },
  { immediate: true }
)

const validationMessage = computed(() => {
  if (!state.entry_date) return 'Indique a data do registo.'
  if (state.hours === null || state.hours <= 0) return 'O número de horas deve ser superior a zero.'
  if (state.source_type === 'extraordinary' && !state.extraordinary_reason.trim()) return 'Indique o motivo do registo extraordinário.'
  if (!state.activities_summary.trim()) return 'Descreva as atividades realizadas.'
  return ''
})

const isValid = computed(() => !validationMessage.value)
const canManageEvidence = computed(() => !props.readonly && Boolean(props.entryId))
const canUploadEvidence = computed(() => Boolean(selectedEvidenceFile.value) && (Boolean(props.entryId) || isValid.value))
const evidenceHint = computed(() => {
  if (props.readonly) return 'Pode consultar aqui as evidências anexadas a este registo.'
  if (!props.entryId) return 'Ao anexar ficheiros num registo novo, o rascunho é guardado automaticamente.'
  return 'Pode anexar imagens ou documentos que comprovem as atividades realizadas.'
})

function payloadFor(status: 'draft' | 'submitted'): DailyLogEntryFormState {
  return {
    entry_date: state.entry_date,
    hours: state.hours,
    source_type: state.source_type,
    extraordinary_reason: state.source_type === 'extraordinary' ? state.extraordinary_reason.trim() : '',
    activities_summary: state.activities_summary.trim(),
    observations_by_student: state.observations_by_student.trim(),
    status
  }
}

function saveDraft() {
  if (!isValid.value || props.readonly) return
  emit('save', payloadFor('draft'))
}

function submitEntry() {
  if (!isValid.value || props.readonly) return
  emit('submit', payloadFor('submitted'))
}

function onFileSelected(event: Event) {
  const input = event.target as HTMLInputElement
  selectedEvidenceFile.value = input.files?.[0] || null
  isDragging.value = false
}

function openFilePicker() {
  if (props.readonly || props.saving || props.evidenceUploading) return
  fileInput.value?.click()
}

function onDrop(event: DragEvent) {
  isDragging.value = false
  if (props.readonly || props.saving || props.evidenceUploading) return
  const file = event.dataTransfer?.files?.[0] || null
  selectedEvidenceFile.value = file
}

function resetEvidenceSelection() {
  selectedEvidenceFile.value = null
  evidenceCaption.value = ''
  if (fileInput.value) {
    fileInput.value.value = ''
  }
}

function uploadEvidence() {
  if (!selectedEvidenceFile.value || !canUploadEvidence.value) return
  emit('uploadEvidence', {
    file: selectedEvidenceFile.value,
    caption: evidenceCaption.value.trim(),
    draftState: props.entryId ? undefined : payloadFor('draft')
  })
  resetEvidenceSelection()
}
</script>

<template>
  <div class="space-y-4">
    <UAlert
      v-if="error"
      color="error"
      variant="soft"
      icon="i-lucide-circle-alert"
      :title="error"
    />

    <UAlert
      v-else-if="validationMessage && !readonly"
      color="warning"
      variant="soft"
      icon="i-lucide-triangle-alert"
      :title="validationMessage"
    />

    <div class="grid gap-4 md:grid-cols-2">
    <UFormField label="Data" required class="w-full" :error="fieldErrors.entry_date">
      <UInput
        v-model="state.entry_date"
        type="date"
        class="w-full"
        :disabled="readonly || saving || lockDate"
      />
    </UFormField>

      <UFormField label="Número de horas" required class="w-full" :error="fieldErrors.hours">
        <UInput
          v-model="state.hours"
          type="number"
          min="1"
          step="1"
          class="w-full"
          :disabled="readonly || saving"
        />
      </UFormField>
    </div>

    <UFormField
      v-if="state.source_type === 'extraordinary'"
      label="Motivo do registo extraordinário"
      required
      class="w-full"
      :error="fieldErrors.extraordinary_reason"
    >
      <UInput
        v-model="state.extraordinary_reason"
        class="w-full"
        :disabled="readonly || saving"
        placeholder="Ex.: apoio a evento solicitado pela empresa"
      />
    </UFormField>

    <UFormField label="Atividades realizadas" required class="w-full" :error="fieldErrors.activities_summary">
      <UTextarea
        v-model="state.activities_summary"
        :rows="5"
        class="w-full"
        :disabled="readonly || saving"
        placeholder="Descreva o trabalho realizado neste dia."
      />
    </UFormField>

    <UFormField label="Observações" class="w-full" :error="fieldErrors.observations_by_student">
      <UTextarea
        v-model="state.observations_by_student"
        :rows="3"
        class="w-full"
        :disabled="readonly || saving"
        placeholder="Opcional"
      />
    </UFormField>

    <UPageCard title="Evidências" icon="i-lucide-paperclip" variant="outline">
      <template #body>
        <div class="space-y-4">
          <p class="text-sm text-toned">{{ evidenceHint }}</p>

          <UAlert
            v-if="evidenceError"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="evidenceError"
          />

          <div v-if="!readonly" class="space-y-4">
            <div
              class="rounded-2xl border-2 border-dashed p-6 text-center transition"
              :class="isDragging || selectedEvidenceFile
                ? 'border-primary bg-primary/10 ring-1 ring-primary/20'
                : 'border-default bg-elevated/20 hover:border-primary/60 hover:bg-primary/5'"
              @dragenter.prevent="isDragging = true"
              @dragover.prevent="isDragging = true"
              @dragleave.prevent="isDragging = false"
              @drop.prevent="onDrop"
            >
              <p class="mb-2 text-sm font-medium text-highlighted">
                Arraste uma imagem ou documento para aqui, ou escolha um ficheiro manualmente.
              </p>
              <p class="mb-4 text-sm text-toned">
                Clique na área destacada ou use o botão abaixo para selecionar o ficheiro.
              </p>
              <input
                ref="fileInput"
                type="file"
                accept=".jpg,.jpeg,.png,.webp,.pdf,.doc,.docx"
                class="hidden"
                :disabled="saving || evidenceUploading"
                @change="onFileSelected"
              >

              <div class="flex justify-center">
                <UButton
                  label="Escolher ficheiro"
                  icon="i-lucide-folder-open"
                  color="primary"
                  variant="solid"
                  :disabled="saving || evidenceUploading"
                  @click="openFilePicker"
                />
              </div>

              <p class="mt-3 text-sm text-toned">
                {{ selectedEvidenceFile ? `Ficheiro selecionado: ${selectedEvidenceFile.name}` : 'Nenhum ficheiro selecionado.' }}
              </p>
            </div>

            <div class="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
              <UFormField label="Legenda" class="w-full">
                <UInput
                  v-model="evidenceCaption"
                  class="w-full"
                  placeholder="Opcional"
                  :disabled="saving || evidenceUploading"
                />
              </UFormField>

              <div class="flex md:justify-end">
                <UButton
                  label="Adicionar ficheiro"
                  icon="i-lucide-upload"
                  :disabled="!canUploadEvidence"
                  :loading="evidenceUploading"
                  @click="uploadEvidence"
                />
              </div>
            </div>
          </div>

          <div v-if="evidenceLoading" class="rounded-xl border border-default px-4 py-4 text-sm text-toned">
            A carregar evidências...
          </div>

          <div v-else-if="!evidences.length" class="rounded-xl border border-dashed border-default px-4 py-4 text-sm text-toned">
            Ainda não existem evidências para este registo.
          </div>

          <div v-else class="space-y-3">
            <div
              v-for="evidence in evidences"
              :key="evidence.id"
              class="rounded-xl border border-default bg-elevated/20 p-3"
            >
              <div class="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                <div class="min-w-0 flex-1 space-y-2">
                  <div class="flex flex-wrap items-center gap-2">
                    <UBadge color="neutral" variant="subtle">
                      {{ studentDailyLogEvidenceTypeLabel(evidence.file_type) }}
                    </UBadge>
                    <span class="truncate text-sm text-highlighted">{{ evidence.file_name || 'Ficheiro' }}</span>
                  </div>

                  <a
                    v-if="evidence.file_url"
                    :href="evidence.file_url"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="inline-flex text-sm text-primary hover:underline"
                  >
                    Abrir ficheiro
                  </a>

                  <img
                    v-if="String(evidence.file_type || '').toLowerCase() === 'image' && evidence.file_url"
                    :src="evidence.file_url"
                    :alt="evidence.caption || evidence.file_name || 'Imagem anexada'"
                    class="max-h-48 rounded-lg border border-default object-cover"
                  >

                  <p v-if="evidence.caption" class="text-sm text-toned">
                    {{ evidence.caption }}
                  </p>

                  <p class="text-xs text-toned">
                    {{ formatStudentDateTime(evidence.created_at) }}
                  </p>
                </div>

                <div v-if="canManageEvidence" class="flex shrink-0 items-start">
                  <UButton
                    label="Remover"
                    color="error"
                    variant="ghost"
                    size="sm"
                    :disabled="saving || evidenceUploading"
                    @click="emit('removeEvidence', evidence.id)"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      </template>
    </UPageCard>

    <div class="flex justify-end gap-2">
      <UButton
        label="Cancelar"
        color="neutral"
        variant="subtle"
        @click="emit('cancel')"
      />
      <UButton
        v-if="!readonly"
        label="Guardar rascunho"
        color="neutral"
        variant="outline"
        :disabled="!isValid"
        :loading="saving"
        @click="saveDraft"
      />
      <UButton
        v-if="!readonly"
        label="Submeter"
        icon="i-lucide-send"
        :disabled="!isValid"
        :loading="saving"
        @click="submitEntry"
      />
    </div>
  </div>
</template>
