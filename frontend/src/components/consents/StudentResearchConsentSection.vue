<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import TableActionButton from '../TableActionButton.vue'
import {
 fetchStudentResearchConsent,
 saveStudentResearchConsent,
 type StudentResearchConsent
} from '../../utils/consents'
import { HttpError } from '../../lib/http'

const props = defineProps<{
 studentId: number | string
}>()

const STATUS_ITEMS = [
 { label: 'Pendente', value: 'pending' },
 { label: 'Recolhida', value: 'collected' },
 { label: 'Revogada', value: 'revoked' },
 { label: 'Não aplicável', value: 'not_required' }
]

// Reka UI (Nuxt UI v3) proíbe SelectItem com value === '' (lança
// "<SelectItem /> must have a value prop that is not an empty string").
// Usamos um sentinela 'none' na UI e convertemos para '' ao gravar.
const NO_METHOD = 'none'
const METHOD_ITEMS = [
 { label: '— Sem método —', value: NO_METHOD },
 { label: 'Documento assinado em papel', value: 'paper_signed' },
 { label: 'Assinatura digital', value: 'digital' },
 { label: 'Outro', value: 'other' }
]

const loading = ref(true)
const saving = ref(false)
const modalOpen = ref(false)
const errorMessage = ref('')
const successMessage = ref('')
const record = ref<StudentResearchConsent | null>(null)
const selectedFile = ref<File | null>(null)

const form = reactive({
 status: 'pending',
 guardian_name: '',
 guardian_email: '',
 guardian_phone: '',
 consent_method: NO_METHOD,
 collected_at: '',
 notes: ''
})

const statusLabel = computed(() => record.value?.status_display || findItemLabel(STATUS_ITEMS, record.value?.status) || 'Pendente')
const methodLabel = computed(() => record.value?.consent_method_display || findItemLabel(METHOD_ITEMS, record.value?.consent_method || NO_METHOD) || '—')
const hasConsentRecord = computed(() => Boolean(record.value?.exists || record.value))
const modalTitle = computed(() => record.value?.exists ? 'Editar consentimento' : 'Registar consentimento')

function findItemLabel(items: Array<{ label: string, value: string }>, value?: string | null) {
 return items.find(item => item.value === value)?.label
}

function applyRecord(data: StudentResearchConsent) {
 record.value = data
 form.status = data.status || 'pending'
 form.guardian_name = data.guardian_name || ''
 form.guardian_email = data.guardian_email || ''
 form.guardian_phone = data.guardian_phone || ''
 form.consent_method = data.consent_method || NO_METHOD
 form.collected_at = toDateTimeLocalValue(data.collected_at)
 form.notes = data.notes || ''
}

function resetFormFromRecord() {
 if (record.value) {
 applyRecord(record.value)
 } else {
 form.status = 'pending'
 form.guardian_name = ''
 form.guardian_email = ''
 form.guardian_phone = ''
 form.consent_method = NO_METHOD
 form.collected_at = ''
 form.notes = ''
 }
 selectedFile.value = null
}

function onFileChange(event: Event) {
 const input = event.target as HTMLInputElement
 selectedFile.value = input?.files?.[0] || null
}

function formatDate(value?: string | null) {
 if (!value) return '—'
 try {
 return new Date(value).toLocaleString('pt-PT', { dateStyle: 'medium', timeStyle: 'short' })
 } catch {
 return value
 }
}

function toDateTimeLocalValue(value?: string | null) {
 if (!value) return ''
 const date = new Date(value)
 if (Number.isNaN(date.getTime())) return ''
 const offsetMs = date.getTimezoneOffset() * 60_000
 return new Date(date.getTime() - offsetMs).toISOString().slice(0, 16)
}

async function load() {
 loading.value = true
 errorMessage.value = ''
 try {
 const data = await fetchStudentResearchConsent(Number(props.studentId))
 applyRecord(data)
 } catch (error) {
 errorMessage.value
 = error instanceof HttpError ? error.message : 'Não foi possível carregar o consentimento de investigação.'
 } finally {
 loading.value = false
 }
}

function statusColor(status?: string | null) {
 if (status === 'collected') return 'success'
 if (status === 'revoked') return 'error'
 if (status === 'not_required') return 'neutral'
 return 'warning'
}

function openFormModal() {
 errorMessage.value = ''
 successMessage.value = ''
 resetFormFromRecord()
 modalOpen.value = true
}

function closeFormModal() {
 modalOpen.value = false
 resetFormFromRecord()
}

function openDocument() {
 if (!record.value?.document_file) return
 window.open(record.value.document_file, '_blank', 'noopener,noreferrer')
}

function downloadDocument() {
 if (!record.value?.document_file) return
 const link = document.createElement('a')
 link.href = record.value.document_file
 link.download = record.value.document_filename || 'consentimento'
 link.target = '_blank'
 document.body.appendChild(link)
 link.click()
 document.body.removeChild(link)
}

async function save() {
 if (saving.value) return
 saving.value = true
 errorMessage.value = ''
 successMessage.value = ''
 try {
 const payload = {
 ...form,
 // Backend espera consent_method em branco quando não há método.
 consent_method: form.consent_method === NO_METHOD ? '' : form.consent_method,
 collected_at: form.collected_at || null
 }
 const data = await saveStudentResearchConsent(
 Number(props.studentId),
 payload,
 selectedFile.value
 )
 applyRecord(data)
 selectedFile.value = null
 modalOpen.value = false
 successMessage.value = 'Consentimento de investigação atualizado.'
 } catch (error) {
 if (error instanceof HttpError) {
 const fields = (error.data as { error?: { fields?: Record<string, string[]> } })?.error?.fields
 if (fields?.document_file?.length) {
 errorMessage.value = fields.document_file[0]
 } else {
 errorMessage.value = error.message
 }
 } else {
 errorMessage.value = 'Não foi possível guardar as alterações.'
 }
 } finally {
 saving.value = false
 }
}

watch(() => props.studentId, load)
onMounted(load)
</script>

<template>
 <UPageCard
 title="Consentimento de investigação"
 description="Gestão documental da autorização do Encarregado de Educação. Não afeta o acesso do aluno à plataforma."
 variant="subtle"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <p v-if="loading" class="text-sm text-muted">
 A carregar...
 </p>

 <template v-else>
 <UAlert
 icon="i-lucide-info"
 color="neutral"
 variant="soft"
 description="Esta secção é apenas administrativa. O estado registado aqui nunca bloqueia o acesso, o painel ou os diários de estágio do aluno."
 />

 <div class="flex flex-wrap items-center justify-between gap-3">
 <UButton
 :label="record?.exists ? 'Editar consentimento' : 'Registar consentimento'"
 icon="i-lucide-shield-plus"
 @click="openFormModal"
 />
 <UButton
 icon="i-lucide-refresh-cw"
 color="neutral"
 variant="outline"
 :loading="loading"
 aria-label="Atualizar consentimento"
 @click="load"
 />
 </div>

 <UAlert v-if="errorMessage" color="error" variant="soft" icon="i-lucide-circle-alert" :title="errorMessage" />
 <UAlert v-if="successMessage" color="success" variant="soft" icon="i-lucide-check-circle" :title="successMessage" />

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[560px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Método</th>
 <th class="w-[25%] px-4 py-3 text-left font-medium text-toned">Encarregado de Educação</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Documento</th>
 <th class="w-[15%] px-4 py-3 text-left font-medium text-toned">Recolha</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!hasConsentRecord">
 <td colspan="6" class="px-4 py-6 text-center text-toned">
 Ainda não existe consentimento registado para este aluno.
 </td>
 </tr>
 <tr v-else>
 <td class="px-4 py-3">
 <UBadge :color="statusColor(record?.status)" variant="subtle">
 {{ statusLabel }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">{{ methodLabel }}</td>
 <td class="px-4 py-3">
 <p class="font-medium text-highlighted">{{ record?.guardian_name || '—' }}</p>
 <p class="text-xs text-toned">{{ record?.guardian_email || 'Sem email' }}</p>
 <p class="text-xs text-toned">{{ record?.guardian_phone || 'Sem telefone' }}</p>
 </td>
 <td class="px-4 py-3 text-toned">
 {{ record?.document_filename || 'Sem documento' }}
 </td>
 <td class="px-4 py-3 text-toned">
 <p>{{ formatDate(record?.collected_at) }}</p>
 <p v-if="record?.collected_by" class="text-xs">
 {{ record.collected_by.name }}
 </p>
 </td>
 <td class="px-4 py-3">
 <div class="flex items-center gap-2">
 <TableActionButton
 v-if="record?.document_file"
 label="Ver documento"
 icon="i-lucide-eye"
 @click="openDocument"
 />
 <TableActionButton
 v-if="record?.document_file"
 label="Descarregar documento"
 icon="i-lucide-download"
 @click="downloadDocument"
 />
 <TableActionButton
 label="Editar consentimento"
 icon="i-lucide-pencil"
 @click="openFormModal"
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 </template>
 </div>
 </template>
 </UPageCard>

 <UModal
 v-model:open="modalOpen"
 :title="modalTitle"
 description="Atualize o estado administrativo e o documento assinado."
 :ui="{ content: 'sm:max-w-2xl' }"
 @update:open="value => { if (!value) closeFormModal() }"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <UFormField label="Estado">
 <USelect v-model="form.status" :items="STATUS_ITEMS" class="w-full" />
 </UFormField>

 <UFormField label="Método de recolha">
 <USelect v-model="form.consent_method" :items="METHOD_ITEMS" class="w-full" />
 </UFormField>

 <UFormField label="Nome do Encarregado de Educação">
 <UInput v-model="form.guardian_name" placeholder="Nome completo" />
 </UFormField>

 <UFormField label="Correio eletrónico">
 <UInput v-model="form.guardian_email" type="email" placeholder="email@exemplo.pt" />
 </UFormField>

 <UFormField label="Telefone">
 <UInput v-model="form.guardian_phone" placeholder="910000000" />
 </UFormField>

 <UFormField label="Data de recolha">
 <UInput v-model="form.collected_at" type="datetime-local" />
 </UFormField>

 <UFormField label="Notas">
 <UTextarea
 v-model="form.notes"
 :rows="4"
 placeholder="Notas internas"
 class="w-full"
 />
 </UFormField>

 <UFormField label="Documento assinado">
 <input
 type="file"
 class="block w-full rounded-lg border border-default bg-default px-3 py-2 text-sm"
 accept=".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx"
 @change="onFileChange"
 >
 <p v-if="record?.document_file" class="mt-2 text-xs text-toned">
 Documento atual: {{ record.document_filename || 'documento carregado' }}
 </p>
 </UFormField>
 </div>
 </template>

 <template #footer>
 <div class="flex w-full justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="saving" @click="closeFormModal" />
 <UButton
 label="Guardar consentimento"
 icon="i-lucide-save"
 :loading="saving"
 @click="save"
 />
 </div>
 </template>
 </UModal>
</template>
