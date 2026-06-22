<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import SuperDirectorGovernanceNav from '../../components/super-director/SuperDirectorGovernanceNav.vue'
import { parseApiFormErrors } from '../../utils/apiForm'
import { useAuthStore } from '../../stores/auth'
import {
 buildDocumentTemplateCourseFilterItems,
 buildDocumentTemplateCourseFormItems,
 buildDocumentTemplateSchoolYearFilterItems,
 buildDocumentTemplateSchoolYearFormItems,
 DOCUMENT_TEMPLATE_FILTER_ALL_COURSES,
 DOCUMENT_TEMPLATE_FILTER_ALL_STATES,
 DOCUMENT_TEMPLATE_FILTER_ALL_YEARS,
 DOCUMENT_TEMPLATE_FORM_ALL_YEARS,
 DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE,
 normalizeDocumentTemplateFilterValue,
 normalizeDocumentTemplateFormValue,
} from '../../utils/documentTemplateSelectors'
import {
 createSuperDirectorDocumentTemplate,
 fetchAvailableSchoolYears,
 fetchSuperDirectorCourses,
 fetchSuperDirectorDocumentTemplates,
 formatSuperDirectorDateTime,
 summarizeSuperDirectorError,
 updateSuperDirectorDocumentTemplate,
 type SuperDirectorCourse,
 type SuperDirectorDocumentTemplate
} from '../../utils/superDirector'

const auth = useAuthStore()

const loading = ref(false)
const saving = ref(false)
const supportLoading = ref(false)
const error = ref('')
const success = ref('')
const supportWarning = ref('')
const formError = ref('')
const fieldErrors = ref<Record<string, string>>({})
const items = ref<SuperDirectorDocumentTemplate[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const schoolYears = ref<Array<{ id?: number, code?: string }>>([])
const courses = ref<SuperDirectorCourse[]>([])

const formOpen = ref(false)
const formMode = ref<'create' | 'edit'>('create')
const editingTarget = ref<SuperDirectorDocumentTemplate | null>(null)

const filters = reactive({
 course: DOCUMENT_TEMPLATE_FILTER_ALL_COURSES,
 school_year: DOCUMENT_TEMPLATE_FILTER_ALL_YEARS,
 is_active: DOCUMENT_TEMPLATE_FILTER_ALL_STATES
})

const form = reactive({
 code: '',
 name: '',
 description: '',
 course: DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE,
 school_year: DOCUMENT_TEMPLATE_FORM_ALL_YEARS,
 file: null as File | null,
 is_active: true,
 is_required: false
})

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]

const activeOptions = [
 { label: 'Todos', value: DOCUMENT_TEMPLATE_FILTER_ALL_STATES },
 { label: 'Ativos', value: 'true' },
 { label: 'Inativos', value: 'false' }
]

const hasActiveFilters = computed(() => (
 filters.course !== DOCUMENT_TEMPLATE_FILTER_ALL_COURSES
 || filters.school_year !== DOCUMENT_TEMPLATE_FILTER_ALL_YEARS
 || filters.is_active !== DOCUMENT_TEMPLATE_FILTER_ALL_STATES
))
const isEditMode = computed(() => formMode.value === 'edit')

const courseSelectItems = computed(() => buildDocumentTemplateCourseFilterItems(courses.value))
const schoolYearOptions = computed(() => buildDocumentTemplateSchoolYearFilterItems(schoolYears.value))
const formCourseSelectItems = computed(() => buildDocumentTemplateCourseFormItems(courses.value))
const formSchoolYearOptions = computed(() => buildDocumentTemplateSchoolYearFormItems(schoolYears.value))

function resetMessages() {
 error.value = ''
 success.value = ''
}

function resetFormState() {
 formError.value = ''
 fieldErrors.value = {}
}

function resetForm() {
 form.code = ''
 form.name = ''
 form.description = ''
 form.course = DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE
 form.school_year = DOCUMENT_TEMPLATE_FORM_ALL_YEARS
 form.file = null
 form.is_active = true
 form.is_required = false
 editingTarget.value = null
 resetFormState()
}

async function ensureSupportDataLoaded(force = false) {
 if (!auth.state.accessToken) return
 if (supportLoading.value) return
 if (!force && courses.value.length && schoolYears.value.length) return

 supportLoading.value = true
 try {
 await loadSupportData()
 } finally {
 supportLoading.value = false
 }
}

async function openCreate() {
 resetMessages()
 resetForm()
 formMode.value = 'create'
 await ensureSupportDataLoaded()
 formOpen.value = true
}

async function openEdit(item: SuperDirectorDocumentTemplate) {
 resetMessages()
 resetFormState()
 formMode.value = 'edit'
 await ensureSupportDataLoaded()
 editingTarget.value = item
 form.code = item.code || ''
 form.name = item.name || ''
 form.description = item.description || ''
 form.course = item.course ? String(item.course) : DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE
 form.school_year = item.school_year ? String(item.school_year) : DOCUMENT_TEMPLATE_FORM_ALL_YEARS
 form.file = null
 form.is_active = item.is_active !== false
 form.is_required = item.is_required === true
 formOpen.value = true
}

function onFileChange(event: Event) {
 const input = event.target as HTMLInputElement | null
 form.file = input?.files?.[0] || null
}

function formatScopeCourse(item: SuperDirectorDocumentTemplate) {
 if (!item.course) return 'Global'
 const match = courses.value.find(course => course.id === item.course)
 if (!match) return `Curso #${item.course}`
 return match.code ? `${match.name} (${match.code})` : match.name
}

function formatScopeSchoolYear(item: SuperDirectorDocumentTemplate) {
 if (!item.school_year) return 'Todos'
 const match = schoolYears.value.find(year => year.id === item.school_year)
 return match?.code || `Ano #${item.school_year}`
}

function activeLabel(item: SuperDirectorDocumentTemplate) {
 return item.is_active === false ? 'Inativo' : 'Ativo'
}

function selectedCourseLabel(value: string, mode: 'filter' | 'form') {
 const source = mode === 'filter' ? courseSelectItems.value : formCourseSelectItems.value
 const item = source.find(entry => entry.value === value)
 if (!item) return mode === 'filter' ? 'Todos' : 'Global'
 return item.code ? `${item.label} (${item.code})` : item.label
}

async function loadSupportData() {
 if (!auth.state.accessToken) return

 supportWarning.value = ''

 const [yearsResult, coursesResult] = await Promise.allSettled([
 fetchAvailableSchoolYears(auth.state.accessToken),
 fetchSuperDirectorCourses(auth.state.accessToken, { page_size: 200 })
 ])

 schoolYears.value = yearsResult.status === 'fulfilled' ? yearsResult.value : []
 courses.value = coursesResult.status === 'fulfilled' ? coursesResult.value.items : []

 if (yearsResult.status === 'rejected' || coursesResult.status === 'rejected') {
supportWarning.value = 'Alguns filtros ou etiquetas de área podem estar incompletos nesta sessão.'
 }
}

async function loadTemplates() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchSuperDirectorDocumentTemplates(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 course: normalizeDocumentTemplateFilterValue(filters.course, DOCUMENT_TEMPLATE_FILTER_ALL_COURSES),
 school_year: normalizeDocumentTemplateFilterValue(filters.school_year, DOCUMENT_TEMPLATE_FILTER_ALL_YEARS),
 is_active: filters.is_active !== DOCUMENT_TEMPLATE_FILTER_ALL_STATES ? filters.is_active as 'true' | 'false' : undefined
 })
 items.value = response.items
 total.value = response.count
 } catch (caught) {
 items.value = []
 total.value = 0
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a biblioteca de documentos.')
 } finally {
 loading.value = false
 }
}

async function saveForm() {
 if (!auth.state.accessToken || saving.value) return

 resetFormState()
 success.value = ''

 if (!form.code.trim()) {
 formError.value = 'Existem campos por corrigir. Verifique os erros assinalados abaixo.'
 fieldErrors.value.code = 'O código é obrigatório.'
 return
 }
 if (!form.name.trim()) {
 formError.value = 'Existem campos por corrigir. Verifique os erros assinalados abaixo.'
 fieldErrors.value.name = 'O nome é obrigatório.'
 return
 }
 if (formMode.value === 'create' && !form.file) {
 formError.value = 'Existem campos por corrigir. Verifique os erros assinalados abaixo.'
 fieldErrors.value.file = 'O ficheiro é obrigatório.'
 return
 }

 saving.value = true

 try {
 if (formMode.value === 'create') {
 await createSuperDirectorDocumentTemplate(auth.state.accessToken, {
 code: form.code,
 name: form.name,
 description: form.description,
 file: form.file as File,
 course: normalizeDocumentTemplateFormValue(form.course, DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE),
 school_year: normalizeDocumentTemplateFormValue(form.school_year, DOCUMENT_TEMPLATE_FORM_ALL_YEARS),
 is_active: form.is_active,
 is_required: form.is_required
 })
 success.value = 'Modelo criado com sucesso.'
 } else if (editingTarget.value) {
 await updateSuperDirectorDocumentTemplate(auth.state.accessToken, editingTarget.value.id, {
 name: form.name,
 description: form.description,
 file: form.file,
 course: normalizeDocumentTemplateFormValue(form.course, DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE),
 school_year: normalizeDocumentTemplateFormValue(form.school_year, DOCUMENT_TEMPLATE_FORM_ALL_YEARS),
 is_active: form.is_active,
 is_required: form.is_required
 })
 success.value = 'Modelo atualizado com sucesso.'
 }

 formOpen.value = false
 resetForm()
 await loadTemplates()
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível guardar o modelo.',
 {
 school_year: 'school_year',
 is_active: 'is_active',
 is_required: 'is_required'
 }
 )
 formError.value = parsed.formError
 fieldErrors.value = parsed.fieldErrors
 } finally {
 saving.value = false
 }
}

async function toggleActive(item: SuperDirectorDocumentTemplate) {
 if (!auth.state.accessToken || saving.value) return

 saving.value = true
 error.value = ''
 success.value = ''

 try {
 await updateSuperDirectorDocumentTemplate(auth.state.accessToken, item.id, {
 is_active: item.is_active === false
 })
 success.value = item.is_active === false
 ? 'Modelo ativado com sucesso.'
 : 'Modelo desativado com sucesso.'
 await loadTemplates()
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar o estado do modelo.')
 } finally {
 saving.value = false
 }
}

watch(
 () => [filters.course, filters.school_year, filters.is_active, pageSize.value],
 () => {
 page.value = 1
 void loadTemplates()
 }
)

watch(page, () => {
 void loadTemplates()
})

onMounted(async () => {
 await ensureSupportDataLoaded(true)
 await loadTemplates()
})
</script>

<template>
 <UDashboardPanel id="super-director-document-templates">
 <template #header>
 <UDashboardNavbar title="Governação transversal">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <SuperDirectorGovernanceNav />

 <UPageCard
 title="Biblioteca de Documentos"
description="Gira os modelos documentais usados transversalmente pela escola, com aplicação global, por curso ou por ano letivo."
 icon="i-lucide-file-text"
 variant="subtle"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="error"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="error"
 />
 <UAlert
 v-if="success"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="success"
 />
 <UAlert
 v-if="supportWarning"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 :title="supportWarning"
 />

 <div class="flex justify-end">
 <UButton
 label="Novo modelo"
 icon="i-lucide-plus"
 :loading="supportLoading"
 @click="openCreate"
 />
 </div>

 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-[minmax(16rem,2fr)_minmax(12rem,1fr)_minmax(12rem,1fr)_minmax(10rem,1fr)]">
 <UFormField label="Curso">
 <USelectMenu
 v-model="filters.course"
 :items="courseSelectItems"
 value-key="value"
 label-key="label"
 :filter-fields="['label', 'code', 'search']"
 :search-input="{ placeholder: 'Pesquisar curso ou sigla' }"
 :content="{ align: 'start', side: 'bottom', collisionPadding: 8 }"
 class="w-full min-w-[16rem]"
 :disabled="supportLoading"
 >
 <template #default>
 <span class="block text-left">
 {{ selectedCourseLabel(filters.course, 'filter') }}
 </span>
 </template>

 <template #item-label="{ item }">
 <div class="flex items-start gap-2 text-left whitespace-normal">
 <span>{{ item.label }}</span>
 <span v-if="item.code" class="shrink-0 text-xs text-toned">({{ item.code }})</span>
 </div>
 </template>
 </USelectMenu>
 </UFormField>
 <UFormField label="Ano letivo">
 <USelect v-model="filters.school_year" :items="schoolYearOptions" />
 </UFormField>
 <UFormField label="Estado">
 <USelect v-model="filters.is_active" :items="activeOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="pageSize" :items="pageSizeOptions" />
 </UFormField>
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">
 Nome
 </th>
 <th class="px-4 py-3 text-left font-medium text-toned">
 Código
 </th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">
 Curso
 </th>
 <th class="px-4 py-3 text-left font-medium text-toned">
 Ano letivo
 </th>
 <th class="px-4 py-3 text-left font-medium text-toned">
 Estado
 </th>
 <th class="px-4 py-3 text-left font-medium text-toned">
 Obrigatório
 </th>
 <th class="px-4 py-3 text-left font-medium text-toned">
 Criado em
 </th>
 <th class="w-[180px] px-4 py-3 text-left font-medium text-toned">
 Ações
 </th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 A carregar modelos de documentos...
 </td>
 </tr>
 <tr v-else-if="items.length === 0">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 {{ hasActiveFilters
 ? 'Não existem modelos de documentos para os filtros selecionados.'
 : 'Ainda não existem modelos de documentos.' }}
 </td>
 </tr>
 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3">
 <div class="font-medium text-highlighted">
 <TableText :value="item.name" fallback="Modelo sem nome" />
 </div>
 <p v-if="item.description" class="mt-1 max-w-md text-xs text-toned line-clamp-2">
 {{ item.description }}
 </p>
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.code" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="formatScopeCourse(item)" />
 </td>
 <td class="px-4 py-3 text-toned">
 {{ formatScopeSchoolYear(item) }}
 </td>
 <td class="px-4 py-3 text-toned">
 <UBadge :color="item.is_active === false ? 'warning' : 'success'" variant="subtle">
 {{ activeLabel(item) }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">
 <UBadge :color="item.is_required ? 'warning' : 'neutral'" variant="subtle">
 {{ item.is_required ? 'Sim' : 'Não' }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">
 {{ formatSuperDirectorDateTime(item.created_at) }}
 </td>
 <td class="px-4 py-3">
 <div class="flex flex-nowrap items-center gap-2">
 <TableActionButton
 label="Editar"
 icon="i-lucide-pencil"
 color="neutral"
 variant="soft"
 @click="openEdit(item)"
 />
 <TableActionButton
 :label="item.is_active === false ? 'Ativar' : 'Desativar'"
 :icon="item.is_active === false ? 'i-lucide-check' : 'i-lucide-ban'"
 :color="item.is_active === false ? 'success' : 'warning'"
 variant="soft"
 :loading="saving"
 @click="toggleActive(item)"
 />
 <TableActionButton
 v-if="item.file"
 label="Abrir modelo"
 icon="i-lucide-file-text"
 color="neutral"
 variant="outline"
 :to="item.file"
 target="_blank"
 external
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} modelo(s) encontrado(s).
 </p>

 <UPagination
 :page="page"
 :items-per-page="pageSize"
 :total="total"
 :sibling-count="1"
 show-edges
 @update:page="page = $event"
 />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-model:open="formOpen"
 :title="formMode === 'create' ? 'Novo modelo' : 'Editar modelo'"
 :description="formMode === 'create'
 ? 'Adicione um novo modelo à biblioteca documental.'
 : 'Atualize os metadados, a área de aplicação ou o estado deste modelo.'"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="formError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="formError"
 />

 <div class="grid gap-4 md:grid-cols-2">
 <UFormField
 label="Código"
 :error="fieldErrors.code"
 :help="isEditMode
 ? 'Identifica o tipo lógico de documento e mantém-se estável após a criação.'
 : 'Identifica o tipo lógico de documento.'"
 >
 <template v-if="isEditMode">
 <UInput
 :model-value="form.code"
 class="font-mono"
 readonly
 />
 </template>
 <template v-else>
 <UInput
 v-model="form.code"
 placeholder="Ex.: plano-estagio"
 class="font-mono"
 />
 </template>
 </UFormField>
 <UFormField label="Nome" :error="fieldErrors.name">
 <UInput v-model="form.name" placeholder="Ex.: Plano de estágio" />
 </UFormField>
 </div>

 <UFormField label="Descrição" :error="fieldErrors.description">
 <UTextarea v-model="form.description" :rows="4" placeholder="Descrição opcional do modelo." />
 </UFormField>

 <div class="grid gap-4 md:grid-cols-2">
 <UFormField
 label="Curso"
 :error="fieldErrors.course"
 :help="supportLoading
 ? 'A carregar cursos disponíveis.'
 : (courses.length ? undefined : 'Os cursos ainda não ficaram disponíveis. Pode voltar a tentar dentro de instantes.')"
 >
 <USelectMenu
 v-model="form.course"
 :items="formCourseSelectItems"
 value-key="value"
 label-key="label"
 :filter-fields="['label', 'code', 'search']"
 :search-input="{ placeholder: 'Pesquisar curso ou sigla' }"
 :content="{ align: 'start', side: 'bottom', collisionPadding: 8 }"
 class="w-full"
 :disabled="supportLoading"
 >
 <template #default>
 <span class="block text-left">
 {{ selectedCourseLabel(form.course, 'form') }}
 </span>
 </template>

 <template #item-label="{ item }">
 <div class="flex items-start gap-2 text-left whitespace-normal">
 <span>{{ item.label }}</span>
 <span v-if="item.code" class="shrink-0 text-xs text-toned">({{ item.code }})</span>
 </div>
 </template>
 </USelectMenu>
 </UFormField>
 <UFormField label="Ano letivo" :error="fieldErrors.school_year">
 <USelect v-model="form.school_year" :items="formSchoolYearOptions" :disabled="supportLoading" />
 </UFormField>
 </div>

 <UFormField :label="formMode === 'create' ? 'Ficheiro' : 'Novo ficheiro'" :error="fieldErrors.file">
 <input
 type="file"
 class="block w-full rounded-lg border border-default bg-default px-3 py-2 text-sm"
 @change="onFileChange"
 >
 <p v-if="formMode === 'edit' && editingTarget?.file" class="mt-2 text-xs text-toned">
 Se não selecionar um novo ficheiro, o atual será mantido.
 </p>
 </UFormField>

 <label class="flex items-center gap-3 rounded-lg border border-default px-3 py-2 text-sm">
 <input v-model="form.is_active" type="checkbox" class="size-4">
 <span>Ativo</span>
 </label>

 <label class="flex items-center gap-3 rounded-lg border border-default px-3 py-2 text-sm">
 <input v-model="form.is_required" type="checkbox" class="size-4">
 <span>Obrigatório na checklist de conclusão</span>
 </label>

 <div class="flex justify-end gap-2">
 <UButton
 label="Cancelar"
 color="neutral"
 variant="subtle"
 @click="formOpen = false"
 />
 <UButton
 :label="formMode === 'create' ? 'Criar modelo' : 'Guardar alterações'"
 :loading="saving"
 @click="saveForm"
 />
 </div>
 </div>
 </template>
 </UModal>
</template>
