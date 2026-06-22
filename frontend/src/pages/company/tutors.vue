<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import { parseApiFormErrors } from '../../utils/apiForm'
import {
 activateCompanyTutor,
 deactivateCompanyTutor,
 fetchCompanyLocationsList,
 fetchCompanyInternships,
 fetchCompanySettings,
 fetchCompanyTutorsList,
 invitedByLabel,
 assignAssignmentTutor,
 assignmentOperationalStateLabel,
 companyAssignmentStatusLabel,
 summarizeCompanyResponseError,
 type CompanyInternshipListItem,
 updateCompanyTutor,
 type CompanyLocationSummary,
 type CompanyTutorSummary,
 type CompanyTutorUpdatePayload
} from '../../utils/companyArea'

const auth = useAuthStore()
const router = useRouter()
const { confirmAction } = useSystemDialog()

const loading = ref(true)
const error = ref('')
const usesTutors = ref(false)
const tutors = ref<CompanyTutorSummary[]>([])
const locations = ref<CompanyLocationSummary[]>([])
const assignments = ref<CompanyInternshipListItem[]>([])
const tutorSearch = ref('')
const tutorStatusFilter = ref('all')
const tutorPage = ref(1)
const tutorPageSize = ref(10)
const actionLoadingId = ref<number | null>(null)
const actionError = ref('')
const actionSuccess = ref('')
const tutorAssignOpen = ref(false)
const tutorDetailOpen = ref(false)
const selectedTutor = ref<CompanyTutorSummary | null>(null)
const selectedAssignmentId = ref<string | undefined>(undefined)
const assignmentActionLoading = ref(false)

const editingTutor = ref<CompanyTutorSummary | null>(null)
const editForm = reactive<Required<CompanyTutorUpdatePayload>>({
 first_name: '',
 last_name: '',
 phone: '',
 position: '',
 default_location: null
})
const editErrors = ref<Record<string, string>>({})
const editFormError = ref('')
const editModalOpen = ref(false)
const editSaving = ref(false)

const locationOptions = computed(() => [
 { label: '— Sem unidade —', value: null as number | null },
...locations.value.map(loc => ({ label: loc.name, value: loc.id }))
])
const activeAssignments = computed(() =>
 assignments.value.filter(item => ['accepted', 'interruption_requested'].includes(String(item.status || '').trim().toLowerCase()))
)
const assignmentsWithoutTutor = computed(() =>
 activeAssignments.value.filter(item => {
 const state = String(item.assignment_operational_state || '').trim().toLowerCase()
 return state === 'needs_reassignment' || (!item.company_tutor_id && state === 'institutional_company')
 })
)
const assignmentOptionsWithoutTutor = computed(() =>
 assignmentsWithoutTutor.value.map(item => ({
 label: `${item.student_name || 'Aluno'} · ${item.internship_title || 'Estágio'}`,
 value: String(item.id)
 }))
)
const tutorStatusFilterOptions = [
 { label: 'Todos os estados', value: 'all' },
 { label: 'Ativos', value: 'active' },
 { label: 'Inativos', value: 'inactive' }
]
const tutorPageSizeOptions = [
 { label: '10', value: 10 },
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]
const filteredTutors = computed(() => {
 const query = tutorSearch.value.trim().toLowerCase()
 return tutors.value.filter((tutor) => {
 if (tutorStatusFilter.value === 'active' && tutor.is_active === false) return false
 if (tutorStatusFilter.value === 'inactive' && tutor.is_active !== false) return false
 if (!query) return true
 return [
 tutor.name,
 tutor.email,
 tutor.phone,
 tutor.position,
 tutor.default_location_name
 ].some(value => String(value || '').toLowerCase().includes(query))
 })
})
const tutorTotalPages = computed(() => Math.max(1, Math.ceil(filteredTutors.value.length / tutorPageSize.value)))
const paginatedTutors = computed(() => {
 const safePage = Math.min(tutorPage.value, tutorTotalPages.value)
 const start = (safePage - 1) * tutorPageSize.value
 return filteredTutors.value.slice(start, start + tutorPageSize.value)
})

function splitName(fullName?: string | null): { first: string, last: string } {
 const trimmed = (fullName || '').trim()
 if (!trimmed) return { first: '', last: '' }
 const parts = trimmed.split(/\s+/)
 if (parts.length === 1) return { first: parts[0], last: '' }
 return { first: parts[0], last: parts.slice(1).join(' ') }
}

function tutorStatusLabel(tutor: CompanyTutorSummary) {
 return tutor.is_active === false ? 'Inativo' : 'Ativo'
}

function tutorStatusColor(tutor: CompanyTutorSummary) {
 return tutor.is_active === false ? 'error' : 'success'
}

function formatDate(value?: string | null) {
 if (!value) return '—'
 const date = new Date(value)
 return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('pt-PT')
}

function assignmentStatusColor(status?: string | null) {
 const normalized = String(status || '').trim().toLowerCase()
 if (normalized === 'accepted') return 'success'
 if (normalized === 'interruption_requested') return 'warning'
 return 'neutral'
}

function activeAssignmentsForTutor(tutor: CompanyTutorSummary | null) {
 if (!tutor?.user_id) return []
 return activeAssignments.value.filter(item => Number(item.company_tutor_id) === Number(tutor.user_id))
}

function openAssignment(id?: string | number) {
 if (!id) return
 void router.push(`/company/assignments/${id}`)
}

function openTutorDetail(tutor: CompanyTutorSummary) {
 selectedTutor.value = tutor
 tutorDetailOpen.value = true
}

function openAssignAssignment(tutor: CompanyTutorSummary) {
 selectedTutor.value = tutor
 selectedAssignmentId.value = assignmentOptionsWithoutTutor.value[0]?.value
 actionError.value = ''
 actionSuccess.value = ''
 tutorAssignOpen.value = true
}

async function loadData() {
 loading.value = true
 error.value = ''

 try {
 if (!auth.state.accessToken) {
 error.value = 'Sessão inválida.'
 return
 }

 const settings = await fetchCompanySettings(auth.state.accessToken)
 usesTutors.value = settings.uses_tutors === true

 const [list, locs, internshipRows] = await Promise.all([
 fetchCompanyTutorsList(auth.state.accessToken),
 fetchCompanyLocationsList(auth.state.accessToken),
 fetchCompanyInternships(auth.state.accessToken, { page_size: 200 })
 ])
 tutors.value = list
 locations.value = locs
 assignments.value = internshipRows.items
 } catch (caught) {
 error.value = extractApiErrorMessage(caught, 'Não foi possível carregar os tutores.')
 } finally {
 loading.value = false
 }
}

async function handleDeactivate(tutor: CompanyTutorSummary) {
 if (!auth.state.accessToken || actionLoadingId.value) return
 const confirmed = await confirmAction({
 title: 'Desativar este tutor?',
 description: (tutor.active_assignments_count ?? 0) > 0
 ? 'Ao desativar, esses estágios ficam sem tutor e requerem reatribuição.'
 : 'O tutor deixa de estar disponível para novas atribuições.',
 confirmLabel: 'Desativar tutor',
 color: 'warning'
 })
 if (!confirmed) return
 actionLoadingId.value = tutor.id
 actionError.value = ''
 actionSuccess.value = ''
 try {
 const updated = await deactivateCompanyTutor(tutor.id, auth.state.accessToken)
 tutors.value = tutors.value.map(item => (item.id === updated.id ? updated : item))
 actionSuccess.value = 'Tutor desativado.'
 await loadData()
 } catch (caught) {
 actionError.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível desativar o tutor.'
 )
 } finally {
 actionLoadingId.value = null
 }
}

async function assignSelectedAssignmentToTutor() {
 if (!auth.state.accessToken || !selectedTutor.value || !selectedAssignmentId.value || assignmentActionLoading.value) return
 assignmentActionLoading.value = true
 actionError.value = ''
 actionSuccess.value = ''
 try {
 await assignAssignmentTutor(selectedAssignmentId.value, selectedTutor.value.id, auth.state.accessToken, {
 reason: 'Atribuição pela empresa'
 })
 tutorAssignOpen.value = false
 actionSuccess.value = 'Estágio atribuído ao tutor.'
 await loadData()
 } catch (caught) {
 actionError.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível atribuir o estágio ao tutor.'
 )
 } finally {
 assignmentActionLoading.value = false
 }
}

async function handleActivate(tutor: CompanyTutorSummary) {
 if (!auth.state.accessToken || actionLoadingId.value) return
 actionLoadingId.value = tutor.id
 actionError.value = ''
 actionSuccess.value = ''
 try {
 const updated = await activateCompanyTutor(tutor.id, auth.state.accessToken)
 tutors.value = tutors.value.map(item => (item.id === updated.id ? updated : item))
 actionSuccess.value = 'Tutor reativado.'
 } catch (caught) {
 actionError.value = summarizeCompanyResponseError(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível reativar o tutor.'
 )
 } finally {
 actionLoadingId.value = null
 }
}

function openEditModal(tutor: CompanyTutorSummary) {
 editingTutor.value = tutor
 const parts = splitName(tutor.name)
 editForm.first_name = parts.first
 editForm.last_name = parts.last
 editForm.phone = tutor.phone || ''
 editForm.position = tutor.position || ''
 editForm.default_location = tutor.default_location ?? null
 editErrors.value = {}
 editFormError.value = ''
 editModalOpen.value = true
}

function closeEditModal() {
 if (editSaving.value) return
 editModalOpen.value = false
 editingTutor.value = null
}

async function submitEdit() {
 if (!auth.state.accessToken || !editingTutor.value || editSaving.value) return
 editSaving.value = true
 editErrors.value = {}
 editFormError.value = ''

 try {
 const payload: CompanyTutorUpdatePayload = {
 first_name: editForm.first_name.trim(),
 last_name: editForm.last_name.trim(),
 phone: editForm.phone.trim(),
 position: editForm.position.trim(),
 default_location: editForm.default_location
 }
 const updated = await updateCompanyTutor(editingTutor.value.id, payload, auth.state.accessToken)
 tutors.value = tutors.value.map(item => (item.id === updated.id ? updated : item))
 actionSuccess.value = 'Tutor atualizado.'
 editModalOpen.value = false
 editingTutor.value = null
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível atualizar o tutor.'
 )
 editFormError.value = parsed.formError
 editErrors.value = parsed.fieldErrors
 } finally {
 editSaving.value = false
 }
}

watch([tutorSearch, tutorStatusFilter, tutorPageSize], () => {
 tutorPage.value = 1
})

watch(tutorTotalPages, (total) => {
 if (tutorPage.value > total) tutorPage.value = total
})

onMounted(loadData)
</script>

<template>
 <UDashboardPanel id="company-tutors">
 <template #header>
 <UDashboardNavbar title="Tutores da empresa">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">Tutores da empresa</h1>
 <p class="text-sm text-toned">
 Gerir os tutores responsáveis pelo acompanhamento dos estagiários.
 </p>
 </div>
 <div class="flex flex-wrap gap-2">
 <UButton
 to="/company/tutor-invites"
 icon="i-lucide-mail-plus"
 label="Convidar tutor"
 />
 <UButton
 color="neutral"
 variant="outline"
 icon="i-lucide-rotate-ccw"
 :loading="loading"
 label="Atualizar"
 @click="loadData"
 />
 </div>
 </div>

 <UAlert
 v-if="!loading && !usesTutors"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 title="A tutoria está inativa."
 description="Ative a tutoria no painel inicial para começar a convidar tutores."
 >
 <template #actions>
 <UButton color="primary" label="Abrir dashboard" @click="router.push('/company/dashboard')" />
 </template>
 </UAlert>

 <UAlert
 v-if="error"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="error"
 />
 <UAlert
 v-if="actionError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="actionError"
 />
 <UAlert
 v-if="actionSuccess"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="actionSuccess"
 />

 <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-sm text-toned">
 A carregar tutores...
 </div>

 <template v-else-if="usesTutors">
 <UPageCard v-if="!tutors.length" title="Sem tutores" icon="i-lucide-user-round" variant="subtle">
 <template #body>
 <div class="space-y-3 text-sm text-toned">
 <p>Não existem tutores configurados.</p>
 <UButton to="/company/tutor-invites" icon="i-lucide-mail-plus" label="Convidar tutor" />
 </div>
 </template>
 </UPageCard>

 <UPageCard v-else title="Tutores" icon="i-lucide-users" variant="subtle" class="w-full">
 <template #body>
 <div class="mb-4 grid gap-3 lg:grid-cols-[minmax(260px,1fr)_220px_180px]">
 <UFormField label="Pesquisar">
 <UInput
 v-model="tutorSearch"
 icon="i-lucide-search"
 placeholder="Nome, unidade ou contacto"
 />
 </UFormField>
 <UFormField label="Estado">
 <USelect v-model="tutorStatusFilter" :items="tutorStatusFilterOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="tutorPageSize" :items="tutorPageSizeOptions" />
 </UFormField>
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[520px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Nome</th>
 <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Unidade</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estágios ativos</th>
 <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="!filteredTutors.length">
 <td colspan="5" class="px-4 py-6 text-center text-toned">Não existem tutores para os filtros selecionados.</td>
 </tr>
 <tr v-for="tutor in paginatedTutors" :key="tutor.id">
 <td class="px-4 py-3 text-toned"><TableText :value="tutor.name" /></td>
 <td class="px-4 py-3 text-toned"><TableText :value="tutor.default_location_name" /></td>
 <td class="px-4 py-3 text-toned">
 {{ tutor.active_assignments_count ?? 0 }} / {{ tutor.assigned_assignments_count ?? 0 }}
 </td>
 <td class="px-4 py-3">
 <UBadge :color="tutorStatusColor(tutor)" variant="subtle">{{ tutorStatusLabel(tutor) }}</UBadge>
 </td>
 <td class="px-4 py-3 whitespace-nowrap">
 <div class="flex flex-nowrap items-center gap-1">
 <TableActionButton
 label="Ver detalhe"
 icon="i-lucide-eye"
 size="xs"
 @click="openTutorDetail(tutor)"
 />
 <TableActionButton
 label="Atribuir estágio"
 icon="i-lucide-plus"
 color="primary"
 size="xs"
 :disabled="tutor.is_active === false || !assignmentsWithoutTutor.length"
 @click="openAssignAssignment(tutor)"
 />
 <TableActionButton
 label="Editar tutor"
 icon="i-lucide-pencil"
 size="xs"
 :disabled="Boolean(actionLoadingId)"
 @click="openEditModal(tutor)"
 />
 <TableActionButton
 v-if="tutor.is_active === false"
 label="Reativar tutor"
 icon="i-lucide-circle-play"
 color="success"
 size="xs"
 :loading="actionLoadingId === tutor.id"
 @click="handleActivate(tutor)"
 />
 <TableActionButton
 v-else
 label="Desativar tutor"
 icon="i-lucide-circle-stop"
 color="error"
 size="xs"
 :loading="actionLoadingId === tutor.id"
 @click="handleDeactivate(tutor)"
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">{{ filteredTutors.length }} tutor(es) encontrado(s).</p>
 <UPagination
 :page="tutorPage"
 :items-per-page="tutorPageSize"
 :total="filteredTutors.length"
 :sibling-count="1"
 show-edges
 @update:page="tutorPage = Math.min($event, tutorTotalPages)"
 />
 </div>
 </template>
 </UPageCard>
 </template>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-model:open="tutorDetailOpen"
 :title="selectedTutor?.name || 'Detalhe do tutor'"
 description="Dados completos e estágios ativos atribuídos a este tutor."
 >
 <template #body>
 <div v-if="selectedTutor" class="space-y-4">
 <div class="grid gap-3 rounded-xl border border-default px-4 py-4 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Nome:</span> {{ selectedTutor.name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Estado:</span> {{ tutorStatusLabel(selectedTutor) }}</p>
 <p><span class="font-medium text-highlighted">Correio eletrónico:</span> {{ selectedTutor.email || '—' }}</p>
 <p><span class="font-medium text-highlighted">Telefone:</span> {{ selectedTutor.phone || '—' }}</p>
 <p><span class="font-medium text-highlighted">Cargo:</span> {{ selectedTutor.position || '—' }}</p>
 <p><span class="font-medium text-highlighted">Unidade predefinida:</span> {{ selectedTutor.default_location_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Estágios ativos:</span> {{ selectedTutor.active_assignments_count ?? 0 }} / {{ selectedTutor.assigned_assignments_count ?? 0 }}</p>
 <p><span class="font-medium text-highlighted">Convidado por:</span> {{ invitedByLabel(selectedTutor) }}</p>
 <p><span class="font-medium text-highlighted">Criado em:</span> {{ formatDate(selectedTutor.created_at) }}</p>
 <p><span class="font-medium text-highlighted">Atualizado em:</span> {{ formatDate(selectedTutor.updated_at) }}</p>
 </div>

 <div class="space-y-2">
 <p class="font-medium text-highlighted">Estágios ativos</p>
 <p v-if="!activeAssignmentsForTutor(selectedTutor).length" class="rounded-lg border border-dashed border-default px-4 py-6 text-sm text-toned">
 Este tutor não tem estágios ativos atribuídos.
 </p>
 <div v-else class="max-h-[360px] overflow-auto rounded-xl border border-default">
 <table class="w-full min-w-[520px] divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Aluno</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Unidade</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ação</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="assignment in activeAssignmentsForTutor(selectedTutor)" :key="assignment.id">
 <td class="px-4 py-3 text-toned">{{ assignment.student_name || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ assignment.course_name || '—' }}</td>
 <td class="px-4 py-3">
 <UBadge :color="assignmentStatusColor(assignment.status)" variant="subtle">
 {{ companyAssignmentStatusLabel(assignment.status) }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">{{ assignment.company_location_name || '—' }}</td>
 <td class="px-4 py-3">
 <TableActionButton label="Abrir estágio" icon="i-lucide-arrow-up-right" size="xs" @click="openAssignment(assignment.id)" />
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="editModalOpen"
 title="Editar tutor"
 description="Atualize os dados de contacto e a unidade predefinida deste tutor."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="editFormError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="editFormError"
 />

 <p v-if="editingTutor" class="rounded-xl border border-default bg-elevated/20 px-3 py-2 text-sm text-toned">
 <span class="font-medium text-highlighted">Correio eletrónico:</span> {{ editingTutor.email || '—' }}<br>
 <span class="font-medium text-highlighted">Criado em:</span> {{ formatDate(editingTutor.created_at) }}
 </p>

 <div class="grid gap-3 md:grid-cols-2">
 <UFormField label="Primeiro nome" :error="editErrors.first_name">
 <UInput v-model="editForm.first_name" placeholder="Nome próprio" />
 </UFormField>
 <UFormField label="Último nome" :error="editErrors.last_name">
 <UInput v-model="editForm.last_name" placeholder="Apelido" />
 </UFormField>
 <UFormField label="Telefone" :error="editErrors.phone">
 <UInput v-model="editForm.phone" placeholder="Opcional" />
 </UFormField>
 <UFormField label="Cargo" :error="editErrors.position">
 <UInput v-model="editForm.position" placeholder="Por exemplo, Chefe de unidade" />
 </UFormField>
 </div>

 <UFormField label="Unidade predefinida" :error="editErrors.default_location">
 <USelect v-model="editForm.default_location" :items="locationOptions" />
 </UFormField>

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="editSaving" @click="closeEditModal" />
 <UButton label="Guardar" :loading="editSaving" @click="submitEdit" />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="tutorAssignOpen"
 :title="`Atribuir estágio a ${selectedTutor?.name || 'tutor'}`"
 description="Escolha um estágio ativo da empresa que ainda está sem tutor atribuído."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="!assignmentsWithoutTutor.length"
 color="info"
 variant="soft"
 icon="i-lucide-info"
 title="Não existem estágios ativos sem tutor."
 />

 <UFormField v-else label="Estágio sem tutor">
 <USelect v-model="selectedAssignmentId" :items="assignmentOptionsWithoutTutor" placeholder="Selecionar estágio" />
 </UFormField>

 <div v-if="selectedAssignmentId" class="rounded-lg border border-default bg-default/40 p-3 text-sm text-toned">
 <template v-for="assignment in assignmentsWithoutTutor.filter(item => String(item.id) === selectedAssignmentId)" :key="assignment.id">
 <p><span class="font-medium text-highlighted">Aluno:</span> {{ assignment.student_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Curso:</span> {{ assignment.course_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Estado:</span> {{ assignmentOperationalStateLabel(assignment.assignment_operational_state) }}</p>
 </template>
 </div>

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="assignmentActionLoading" @click="tutorAssignOpen = false" />
 <UButton
 label="Atribuir a este tutor"
 icon="i-lucide-user-check"
 :loading="assignmentActionLoading"
 :disabled="!selectedAssignmentId || !assignmentsWithoutTutor.length"
 @click="assignSelectedAssignmentToTutor"
 />
 </div>
 </div>
 </template>
 </UModal>
</template>
