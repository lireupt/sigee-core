<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { HttpError } from '../../lib/http'
import { useAuthStore } from '../../stores/auth'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
 createDirectorInvite,
 deleteDirectorInvite,
 fetchDirectorCourses,
 fetchDirectorInvites,
 formatDirectorDate,
 resendDirectorInvite,
 revokeDirectorInvite,
 summarizeSuperDirectorError,
 type DirectorCourse,
 type DirectorInvite
} from '../../utils/director'
import {
 companyInviteStatusLabel,
 fetchSuperDirectorClassGroups,
 type SuperDirectorClassGroup
} from '../../utils/superDirector'
import { getInstitutionConfig } from '../../composables/useInstitutionConfig'
import { formatStudentEmailFromTemplate, studentEmailPlaceholder } from '../../utils/studentEmail'

const auth = useAuthStore()
const router = useRouter()
const { withLoading } = useLoading()
const { confirmAction } = useSystemDialog()
const institutionState = getInstitutionConfig()
const ALL_STATUSES = '__all_statuses__'
const selectedTab = ref('single')

const loading = ref(false)
const saving = ref(false)
const actingId = ref<string | number | null>(null)
const error = ref('')
const success = ref('')
const activeYearCode = ref('')
const courses = ref<DirectorCourse[]>([])
const items = ref<DirectorInvite[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)

const singleForm = reactive({
 process_number: '',
 nif: '',
 course_id: '',
 class_group_id: undefined as number | undefined,
 curricular_year: undefined as number | undefined
})

const classGroups = ref<SuperDirectorClassGroup[]>([])

const filters = reactive({
 status: ALL_STATUSES,
 batch_id: '',
 search: ''
})

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]

const tabItems = [
 { label: 'Convite único', value: 'single', icon: 'i-lucide-send' },
 { label: 'Convites em lote', value: 'bulk', icon: 'i-lucide-upload' },
 { label: 'Histórico', value: 'history', icon: 'i-lucide-history' }
]

const fullWidthCardUi = {
 wrapper: 'w-full',
 body: 'w-full'
}

const statusOptions = [
 { label: 'Todos os estados', value: ALL_STATUSES },
 { label: 'Pendente', value: 'pending' },
 { label: 'Aceite', value: 'accepted' },
 { label: 'Revogado', value: 'revoked' },
 { label: 'Expirado', value: 'expired' },
 { label: 'Falhado', value: 'failed' }
]

const courseOptions = computed(() =>
 courses.value.map(course => ({
 label: course.code ? `${course.name} (${course.code})` : course.name,
 value: String(course.id)
 }))
)

const curricularYearOptions = computed(() => {
 const course = courses.value.find(item => String(item.id) === String(singleForm.course_id))
 return (course?.curricular_years || []).map(item => ({
 label: item.label || `${item.value}.º ano`,
 value: item.value
 }))
})

const classGroupOptions = computed(() =>
 classGroups.value
.filter(item =>
 item.is_active !== false
 && Number(item.course) === Number(singleForm.course_id)
 && Number(item.curricular_year) === Number(singleForm.curricular_year)
 && (!activeYearCode.value || item.school_year_code === activeYearCode.value)
 )
.map(item => ({ label: item.label || item.code, value: item.id }))
)

const derivedStudentEmail = computed(() =>
 formatStudentEmailFromTemplate(
  institutionState.config.student_email_preview_template,
  singleForm.process_number
 )
)

const canSubmitSingleInvite = computed(() => (
 Boolean(derivedStudentEmail.value)
 && /^\d{9}$/.test(singleForm.nif.trim())
 && Boolean(singleForm.course_id)
 && Boolean(singleForm.curricular_year)
 && Boolean(singleForm.class_group_id)
 && Boolean(activeYearCode.value)
 && !saving.value
))

function canResendInvite(item: DirectorInvite) {
 const status = String(item.status || '').trim().toLowerCase()
 return ['pending', 'failed', 'expired', 'revoked'].includes(status)
}

function canRevokeInvite(item: DirectorInvite) {
 return String(item.status || '').trim().toLowerCase() === 'pending'
}

function canDeleteInvite(item: DirectorInvite) {
 return String(item.status || '').trim().toLowerCase() !== 'pending'
}

function summarizeInviteCreateError(caught: unknown) {
 if (caught instanceof HttpError) {
 const data = caught.data

 if (typeof data === 'object' && data !== null) {
 if ('detail' in data && typeof data.detail === 'string' && data.detail) {
 return data.detail
 }

 const messages = Object.values(data as Record<string, unknown>)
.flatMap(value => {
 if (typeof value === 'string' && value) {
 return [value]
 }
 if (Array.isArray(value)) {
 return value.filter(item => typeof item === 'string' && item)
 }
 if (typeof value === 'object' && value !== null) {
 return Object.values(value as Record<string, unknown>).flatMap(nestedValue => {
 if (typeof nestedValue === 'string' && nestedValue) {
 return [nestedValue]
 }
 if (Array.isArray(nestedValue)) {
 return nestedValue.filter(item => typeof item === 'string' && item)
 }
 return []
 })
 }
 return []
 })

 if (messages.length) {
 return messages.join(' | ')
 }
 }
 }

 return summarizeSuperDirectorError(caught, 'Não foi possível criar o convite.')
}

function summarizeInviteActionError(caught: unknown, fallback: string) {
 if (caught instanceof HttpError) {
 const data = caught.data as { detail?: unknown } | null | undefined
 if (caught.status === 400 && typeof data?.detail === 'string' && data.detail === 'Convite não está ativo.') {
 return 'Só é possível reenviar ou revogar convites pendentes.'
 }
 if (caught.status === 400 && typeof data?.detail === 'string' && data.detail === 'Convite já aceite.') {
 return 'Não é possível reenviar um convite já aceite.'
 }
 if (caught.status === 400 && typeof data?.detail === 'string' && data.detail === 'Use revogar para cancelar convites pendentes.') {
 return 'Só é possível apagar convites inativos.'
 }
 }

 return summarizeSuperDirectorError(caught, fallback)
}

async function loadSupportData() {
 if (!auth.state.accessToken) return

 try {
 const context = await fetchPlatformContext(auth.state.accessToken)
 activeYearCode.value = context.active_school_year?.code || ''
 const courseItems = await fetchDirectorCourses(auth.state.accessToken, activeYearCode.value || undefined)
 courses.value = courseItems
 if (activeYearCode.value) {
 const classGroupResponse = await fetchSuperDirectorClassGroups(auth.state.accessToken, {
 active: '1',
 page_size: 1000,
 school_year: activeYearCode.value
 })
 classGroups.value = classGroupResponse.items
 } else {
 classGroups.value = []
 }
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os dados de apoio.')
 }
}

async function loadHistory() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchDirectorInvites(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 target_role: 'student',
 status: filters.status !== ALL_STATUSES ? filters.status : undefined,
 batch_id: filters.batch_id || undefined,
 search: filters.search || undefined
 })
 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os convites.')
 } finally {
 loading.value = false
 }
}

async function submitSingleInvite() {
 if (!auth.state.accessToken) return

 if (!/^\d+$/.test(singleForm.process_number.trim())) {
 error.value = 'Número de processo inválido.'
 return
 }
 if (!activeYearCode.value) {
 error.value = 'Não existe um ano letivo ativo no contexto atual.'
 return
 }
 if (!/^\d{9}$/.test(singleForm.nif.trim())) {
 error.value = 'NIF inválido. Introduza 9 dígitos.'
 return
 }
 if (!singleForm.curricular_year) {
 error.value = 'Selecione o ano de escolaridade.'
 return
 }
 if (!singleForm.class_group_id) {
error.value = 'Selecione uma turma válida dentro da sua área atribuída.'
 return
 }

 saving.value = true
 error.value = ''
 success.value = ''

 try {
 await withLoading('A criar convite de estudante...', async () => {
 const course = courses.value.find(item => String(item.id) === String(singleForm.course_id))
 await createDirectorInvite(auth.state.accessToken as string, {
 email: derivedStudentEmail.value,
 process_number: singleForm.process_number.trim(),
 role: 'student',
 meta: {
 course_id: singleForm.course_id ? Number(singleForm.course_id) : '',
 course_name: course?.name || '',
 class_group_id: singleForm.class_group_id,
 school_year: activeYearCode.value,
 curricular_year: singleForm.curricular_year,
 nif: singleForm.nif.trim()
 }
 })

 success.value = 'Convite de estudante criado com sucesso.'
 singleForm.process_number = ''
 singleForm.nif = ''
 singleForm.course_id = ''
 singleForm.class_group_id = undefined
 singleForm.curricular_year = undefined
 await loadHistory()
 })
 } catch (caught) {
 error.value = summarizeInviteCreateError(caught)
 } finally {
 saving.value = false
 }
}

async function resendInvite(item: DirectorInvite) {
 if (!auth.state.accessToken || !item.id) return

 actingId.value = item.id
 error.value = ''
 success.value = ''

 try {
 await withLoading('A reenviar convite de estudante...', async () => {
 await resendDirectorInvite(auth.state.accessToken as string, item.id)
 success.value = 'Convite reenviado com sucesso.'
 await loadHistory()
 })
 } catch (caught) {
 error.value = summarizeInviteActionError(caught, 'Não foi possível reenviar o convite.')
 } finally {
 actingId.value = null
 }
}

async function revokeInvite(item: DirectorInvite) {
 if (!auth.state.accessToken || !item.id) return
 const confirmed = await confirmAction({
 title: `Revogar o convite de ${item.email}?`,
      description: 'A ligação enviada ao aluno deixa de funcionar.',
 confirmLabel: 'Revogar convite',
 color: 'warning'
 })
 if (!confirmed) return

 actingId.value = item.id
 error.value = ''
 success.value = ''

 try {
 await revokeDirectorInvite(auth.state.accessToken, item.id)
 success.value = 'Convite revogado com sucesso.'
 await loadHistory()
 } catch (caught) {
 error.value = summarizeInviteActionError(caught, 'Não foi possível revogar o convite.')
 } finally {
 actingId.value = null
 }
}

async function deleteInvite(item: DirectorInvite) {
 if (!auth.state.accessToken || !item.id) return
 const confirmed = await confirmAction({
 title: `Apagar o convite de ${item.email}?`,
 description: 'Esta ação é irreversível. O convite será removido do histórico.',
 confirmLabel: 'Apagar convite',
 color: 'error',
 icon: 'i-lucide-trash'
 })
 if (!confirmed) return

 actingId.value = item.id
 error.value = ''
 success.value = ''

 try {
 await deleteDirectorInvite(auth.state.accessToken, item.id)
 success.value = 'Convite apagado com sucesso.'
 await loadHistory()
 } catch (caught) {
 error.value = summarizeInviteActionError(caught, 'Não foi possível apagar o convite.')
 } finally {
 actingId.value = null
 }
}

function openGuidedImport() {
 void router.push('/director/students/import')
}

watch(
 () => singleForm.course_id,
 () => {
 const options = curricularYearOptions.value
 singleForm.curricular_year = options.length === 1 ? options[0].value : undefined
 singleForm.class_group_id = undefined
 }
)

watch(
 () => singleForm.curricular_year,
 () => {
 singleForm.class_group_id = undefined
 }
)

watch(
 () => [page.value, pageSize.value, filters.status, filters.batch_id, filters.search],
 async () => {
 await loadHistory()
 }
)

watch(
 () => [filters.status, filters.batch_id, filters.search],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 await loadSupportData()
 await loadHistory()
})
</script>

<template>
 <UDashboardPanel id="director-invites">
 <template #header>
 <UDashboardNavbar title="Direção de curso">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <UPageCard
 title="Convites de estudantes"
 description="Gerir convites individuais, em lote e respetivo histórico."
 icon="i-lucide-user-plus"
 variant="subtle"
 class="w-full"
 :ui="fullWidthCardUi"
 >
 <template #body>
 <div class="space-y-6">
 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <UTabs
 v-model="selectedTab"
 :items="tabItems"
 :content="false"
 class="w-full"
 />

 <UPageCard v-if="selectedTab === 'single'" title="Convite único" icon="i-lucide-send" variant="outline" class="w-full" :ui="fullWidthCardUi">
 <template #body>
 <div class="max-w-2xl space-y-4">
 <UFormField label="N.º de processo">
 <UInput v-model="singleForm.process_number" placeholder="12345" />
 </UFormField>
 <p class="text-sm text-toned">
 Email derivado: <strong>{{ derivedStudentEmail || studentEmailPlaceholder(institutionState.config.student_email_preview_template) }}</strong>
 </p>
 <UFormField label="NIF">
 <UInput v-model="singleForm.nif" inputmode="numeric" maxlength="9" placeholder="123456789" />
 </UFormField>
 <UFormField label="Curso">
 <USelect v-model="singleForm.course_id" :items="courseOptions" placeholder="Selecionar curso" />
 </UFormField>
 <UFormField label="Ano de escolaridade">
 <USelect
 v-model="singleForm.curricular_year"
 :items="curricularYearOptions"
 placeholder="Selecionar ano de escolaridade"
 :disabled="!singleForm.course_id || curricularYearOptions.length === 0"
 />
 </UFormField>
 <UFormField label="Turma">
 <USelect
 v-model="singleForm.class_group_id"
 :items="classGroupOptions"
 placeholder="Selecionar turma"
 :disabled="!singleForm.curricular_year || classGroupOptions.length === 0"
 />
 <p v-if="singleForm.curricular_year && classGroupOptions.length === 0" class="mt-1 text-xs text-toned">
 A turma deve ser criada previamente pelo Super Diretor.
 </p>
 </UFormField>
 <div class="rounded-xl border border-default bg-elevated/30 px-4 py-3">
 <p class="text-sm font-medium text-highlighted">Ano letivo ativo</p>
 <div class="mt-2 flex items-center gap-2">
 <UBadge color="info" variant="soft" :label="activeYearCode || 'Sem ano letivo ativo'" />
 <span class="text-sm text-toned">O convite será criado neste ano letivo e no ano de escolaridade selecionado.</span>
 </div>
 </div>
 <div class="flex justify-end">
 <UButton label="Enviar convite" :loading="saving" :disabled="!canSubmitSingleInvite" @click="submitSingleInvite" />
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-else-if="selectedTab === 'bulk'" title="Convites em lote" icon="i-lucide-upload" variant="outline" class="w-full" :ui="fullWidthCardUi">
 <template #body>
 <div class="space-y-4">
 <div class="rounded-2xl border border-default bg-elevated/20 p-5">
 <div class="space-y-3">
 <p class="text-sm font-medium text-highlighted">Importação guiada obrigatória para estudantes</p>
 <p class="text-sm text-toned">
 O envio em lote de estudantes usa um fluxo próprio com validação de curso, ano letivo, ano de escolaridade,
 modelo oficial, pré-visualização e confirmação.
 </p>
 <p class="text-sm text-toned">
 Antes de importar, o curso e o ano de escolaridade têm de estar dentro da tua área atribuída.
 </p>
 <div class="flex justify-end">
 <UButton
 label="Abrir importação guiada"
 icon="i-lucide-arrow-right"
 @click="openGuidedImport"
 />
 </div>
 </div>
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-else title="Histórico" icon="i-lucide-history" variant="outline" class="w-full" :ui="fullWidthCardUi">
 <template #body>
 <div class="space-y-4">
 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
 <UFormField label="Estado">
 <USelect v-model="filters.status" :items="statusOptions" />
 </UFormField>
 <UFormField label="Lote">
 <UInput v-model="filters.batch_id" placeholder="ID do lote" />
 </UFormField>
 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Correio eletrónico" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="pageSize" :items="pageSizeOptions" />
 </UFormField>
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[520px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[38%] px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Lote</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Criado</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="5" class="px-4 py-6 text-center text-toned">A carregar convites...</td>
 </tr>
 <tr v-else-if="items.length === 0">
 <td colspan="5" class="px-4 py-6 text-center text-toned">Não existem convites para apresentar.</td>
 </tr>
 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.email" />
 </td>
 <td class="px-4 py-3 text-toned">{{ companyInviteStatusLabel(item.status) }}</td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.batch_id" />
 </td>
 <td class="px-4 py-3 text-toned">{{ formatDirectorDate(item.created_at) }}</td>
 <td class="px-4 py-3">
 <div v-if="canResendInvite(item) || canRevokeInvite(item) || canDeleteInvite(item)" class="flex gap-2">
 <TableActionButton
 v-if="canResendInvite(item)"
 label="Reenviar convite"
 icon="i-lucide-send"
 :loading="actingId === item.id"
 @click="resendInvite(item)"
 />
 <TableActionButton
 v-if="canRevokeInvite(item)"
 label="Revogar convite"
 icon="i-lucide-circle-x"
 color="error"
 :loading="actingId === item.id"
 @click="revokeInvite(item)"
 />
 <TableActionButton
 v-if="canDeleteInvite(item)"
 label="Apagar convite"
 icon="i-lucide-trash"
 color="error"
 :loading="actingId === item.id"
 @click="deleteInvite(item)"
 />
 </div>
 <span v-else class="text-sm text-toned">
 Sem ações disponíveis
 </span>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex justify-between text-sm text-toned">
 <span>{{ total }} convite(s) encontrado(s).</span>
 <UPagination :page="page" :items-per-page="pageSize" :total="total" @update:page="page = $event" />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
 </template>
 </UPageCard>
 </div>
 </template>
 </UDashboardPanel>
</template>
