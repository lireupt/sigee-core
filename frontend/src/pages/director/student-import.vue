<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { HttpError, httpRequest } from '../../lib/http'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import { fetchDirectorCourses, summarizeSuperDirectorError } from '../../utils/director'
import {
 downloadSuperDirectorStudentImportTemplate,
 fetchSuperDirectorClassGroups,
 type CurricularYearOption,
 type SuperDirectorClassGroup
} from '../../utils/superDirector'
import {
 computePreviewCounts,
 createEditablePreviewRows,
 getValidPreviewRows,
 removePreviewRow
} from '../../utils/studentImportPreview'

const TEMPLATE_ROWS = [
 { process_number: '15379', nif: '291957064' },
 { process_number: '16046', nif: '254823416' },
 { process_number: '13114', nif: '274789566' }
]

const auth = useAuthStore()
const router = useRouter()
const fileInput = ref<HTMLInputElement | null>(null)

const pageError = ref('')
const activeYearCode = ref('')
const selectedCourseId = ref<number | undefined>(undefined)
const selectedCurricularYear = ref<number | undefined>(undefined)
const selectedClassGroupId = ref<number | undefined>(undefined)
const selectedFile = ref<File | null>(null)
const previewLoading = ref(false)
const confirmLoading = ref(false)
const previewResult = ref<Record<string, any> | null>(null)
const previewRowsState = ref<Array<Record<string, any>>>([])
const confirmResult = ref<Record<string, any> | null>(null)
const courseOptions = ref<Array<{ label: string, value: number }>>([])
const courseScopeOptions = ref<Array<{ id: number, curricular_years?: CurricularYearOption[] }>>([])
const classGroups = ref<SuperDirectorClassGroup[]>([])
const removedRowsCount = ref(0)
const isDragging = ref(false)

const templateRows = TEMPLATE_ROWS
const selectedCourseLabel = computed(
 () => courseOptions.value.find(item => item.value === selectedCourseId.value)?.label || ''
)
const curricularYearOptions = computed(() => {
 const course = courseScopeOptions.value.find(item => item.id === selectedCourseId.value)
 return (course?.curricular_years || []).map(item => ({
 label: item.label || `${item.value}.º ano`,
 value: item.value
 }))
})
const selectedCurricularYearLabel = computed(
 () => curricularYearOptions.value.find(item => item.value === selectedCurricularYear.value)?.label || ''
)
const classGroupOptions = computed(() =>
 classGroups.value
.filter(item =>
 item.is_active !== false
 && Number(item.course) === Number(selectedCourseId.value)
 && Number(item.curricular_year) === Number(selectedCurricularYear.value)
 && (!activeYearCode.value || item.school_year_code === activeYearCode.value)
 )
.map(item => ({ label: item.label || item.code, value: item.id }))
)
const selectedClassGroupLabel = computed(
 () => classGroupOptions.value.find(item => item.value === selectedClassGroupId.value)?.label || ''
)
const canPreview = computed(() => Boolean(selectedCourseId.value && selectedCurricularYear.value && selectedClassGroupId.value && selectedFile.value && activeYearCode.value))
const previewRows = computed(() => previewRowsState.value)
const previewCounts = computed(() => computePreviewCounts(previewRowsState.value))
const canConfirm = computed(() => Boolean(previewResult.value && previewCounts.value.valid > 0))

async function loadCourses() {
 if (!auth.state.accessToken) return

 pageError.value = ''

 try {
 const [context, courses, classGroupResponse] = await Promise.all([
 fetchPlatformContext(auth.state.accessToken),
 fetchDirectorCourses(auth.state.accessToken),
 fetchSuperDirectorClassGroups(auth.state.accessToken, { active: '1', page_size: 1000 })
 ])

 activeYearCode.value = context.active_school_year?.code || ''
 classGroups.value = classGroupResponse.items
 courseScopeOptions.value = courses.map(course => ({
 id: course.id,
 curricular_years: course.curricular_years || []
 }))
 courseOptions.value = courses.map(course => ({
 label: course.code ? `${course.name} (${course.code})` : course.name,
 value: course.id
 }))
 } catch (caught) {
 pageError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar cursos ativos.')
 }
}

function onFileChange(event: Event) {
 const input = event.target as HTMLInputElement
 selectedFile.value = input.files?.[0] || null
 previewResult.value = null
 previewRowsState.value = []
 confirmResult.value = null
 removedRowsCount.value = 0
}

function onDrop(event: DragEvent) {
 isDragging.value = false
 selectedFile.value = event.dataTransfer?.files?.[0] || null
 previewResult.value = null
 previewRowsState.value = []
 confirmResult.value = null
 removedRowsCount.value = 0
}

function openFilePicker() {
 fileInput.value?.click()
}

function resetPreview() {
 previewResult.value = null
 previewRowsState.value = []
 confirmResult.value = null
 removedRowsCount.value = 0
}

watch(selectedCourseId, () => {
 previewResult.value = null
 previewRowsState.value = []
 confirmResult.value = null
 removedRowsCount.value = 0
 const options = curricularYearOptions.value
 selectedCurricularYear.value = options.length === 1 ? options[0].value : undefined
 selectedClassGroupId.value = undefined
})

watch(selectedCurricularYear, () => {
 selectedClassGroupId.value = classGroupOptions.value.length === 1 ? classGroupOptions.value[0].value : undefined
})

function removeRow(rowNumber: number) {
 previewRowsState.value = removePreviewRow(previewRowsState.value, rowNumber)
 removedRowsCount.value += 1
}

async function previewImport() {
 if (!auth.state.accessToken || !selectedFile.value || !selectedCourseId.value || !selectedCurricularYear.value || !selectedClassGroupId.value || !activeYearCode.value) return

 previewLoading.value = true
 pageError.value = ''
 confirmResult.value = null

 try {
 const formData = new FormData()
 formData.append('file', selectedFile.value)
 formData.append('course_id', String(selectedCourseId.value))
 formData.append('school_year', activeYearCode.value)
 formData.append('curricular_year', String(selectedCurricularYear.value))
 formData.append('class_group_id', String(selectedClassGroupId.value))

 const response = await fetch(`${new URL('/api/student-imports/preview/', import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000')}`, {
 method: 'POST',
 credentials: 'include',
 headers: {
 Authorization: `Bearer ${auth.state.accessToken}`
 },
 body: formData
 })

 const data = await response.json()

 if (!response.ok) {
 throw new HttpError(typeof data?.detail === 'string' ? data.detail : `HTTP ${response.status}`, response.status, data)
 }

 previewResult.value = data
 previewRowsState.value = createEditablePreviewRows(data)
 removedRowsCount.value = 0
 } catch (caught) {
 pageError.value = summarizeSuperDirectorError(caught, 'Não foi possível gerar a pré-visualização.')
 } finally {
 previewLoading.value = false
 }
}

async function confirmImport() {
 if (!auth.state.accessToken || !previewResult.value || !selectedCourseId.value || !selectedCurricularYear.value || !selectedClassGroupId.value || !activeYearCode.value) return

 confirmLoading.value = true
 pageError.value = ''

 try {
 const data = await httpRequest<Record<string, any>>('/api/student-imports/confirm/', {
 method: 'POST',
 token: auth.state.accessToken,
 globalLoading: true,
 loadingMessage: 'A criar alunos...',
 body: {
 preview_id: previewResult.value.preview_id,
 course_id: selectedCourseId.value,
 school_year: activeYearCode.value,
 curricular_year: selectedCurricularYear.value,
 class_group_id: selectedClassGroupId.value,
 rows: getValidPreviewRows(previewRowsState.value).map(row => ({
 row_number: row.row_number,
 process_number: row.process_number,
 nif: row.nif,
 email: row.email
 }))
 }
 })

 confirmResult.value = data
 } catch (caught) {
 pageError.value = summarizeSuperDirectorError(caught, 'Não foi possível confirmar a importação.')
 } finally {
 confirmLoading.value = false
 }
}

async function downloadTemplate(format: 'csv' | 'xlsx') {
 if (!auth.state.accessToken) return

 pageError.value = ''

 try {
 const blob = await downloadSuperDirectorStudentImportTemplate(auth.state.accessToken, format)
 const url = URL.createObjectURL(blob)
 const link = document.createElement('a')
 link.href = url
 link.download = format === 'xlsx' ? 'student-import-template.xlsx' : 'student-import-template.csv'
 link.click()
 URL.revokeObjectURL(url)
 } catch (caught) {
 pageError.value = summarizeSuperDirectorError(caught, 'Não foi possível descarregar o template.')
 }
}

function statusLabel(status?: string) {
 if (status === 'valid') return 'Válida'
 if (status === 'invalid') return 'Inválida'
 if (status === 'duplicate_in_file') return 'Duplicada no ficheiro'
 if (status === 'already_exists') return 'Já existe'
 if (status === 'conflicting_invite') return 'Convite em conflito'
if (status === 'out_of_scope') return 'Fora da área atribuída'
 return status || '—'
}

function statusColor(status?: string) {
 if (status === 'valid') return 'success'
 if (status === 'invalid') return 'error'
 if (['duplicate_in_file', 'already_exists', 'conflicting_invite'].includes(String(status || ''))) return 'warning'
 return 'neutral'
}

onMounted(async () => {
 await loadCourses()
})
</script>

<template>
 <UDashboardPanel id="director-student-import">
 <template #header>
 <UDashboardNavbar title="Direção de curso">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">Importação guiada de estudantes</h1>
 <p class="text-sm text-toned">Fluxo próprio para convites em lote por curso e ano letivo.</p>
 </div>

 <UButton
 label="Voltar aos convites"
 color="neutral"
 variant="outline"
 icon="i-lucide-arrow-left"
 @click="router.push('/director/invites')"
 />
 </div>

 <UAlert v-if="pageError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="pageError" />
 <UAlert
 v-if="removedRowsCount > 0"
 color="info"
 variant="soft"
 icon="i-lucide-info"
 :title="`Linhas removidas: ${removedRowsCount}`"
 />

 <UPageCard title="Passos" icon="i-lucide-list-checks" variant="subtle" class="w-full">
 <template #body>
 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3 text-sm font-medium text-highlighted">1. Escolher o curso</div>
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3 text-sm font-medium text-highlighted">2. Descarregar o modelo</div>
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3 text-sm font-medium text-highlighted">3. Preencher o ficheiro</div>
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3 text-sm font-medium text-highlighted">4. Pré-visualizar os dados</div>
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3 text-sm font-medium text-highlighted">5. Confirmar a importação</div>
 </div>
 </template>
 </UPageCard>

 <UPageCard title="Contexto atual" icon="i-lucide-settings-2" variant="outline" class="w-full">
 <template #body>
 <input type="hidden" :value="activeYearCode || ''">

 <div class="grid gap-4 md:grid-cols-3">
 <UFormField label="Curso ativo">
 <USelect v-model="selectedCourseId" :items="courseOptions" placeholder="Selecionar curso" />
 </UFormField>
 <UFormField label="Ano de escolaridade">
 <USelect
 v-model="selectedCurricularYear"
 :items="curricularYearOptions"
 placeholder="Selecionar ano de escolaridade"
 :disabled="!selectedCourseId || curricularYearOptions.length === 0"
 />
 </UFormField>
 <UFormField label="Turma">
 <USelect
 v-model="selectedClassGroupId"
 :items="classGroupOptions"
 placeholder="Selecionar turma"
 :disabled="!selectedCourseId || !selectedCurricularYear || classGroupOptions.length === 0"
 />
 </UFormField>
 </div>

 <p class="mt-3 text-sm text-toned">
 O curso, o ano letivo, o ano de escolaridade e a turma não são lidos do ficheiro. O importador usa sempre o contexto selecionado aqui.
 </p>
 <p class="mt-2 text-sm text-toned">
 É necessário que o curso e o ano de escolaridade estejam dentro da tua área atribuída antes de confirmar o envio em lote.
 </p>
 </template>
 </UPageCard>

 <UPageCard title="Modelos" icon="i-lucide-file-spreadsheet" variant="outline" class="w-full">
 <template #body>
 <div class="space-y-4">
 <div class="flex flex-wrap gap-2">
 <UButton label="Descarregar CSV" icon="i-lucide-download" color="neutral" variant="outline" @click="downloadTemplate('csv')" />
 <UButton label="Descarregar Excel" icon="i-lucide-file-spreadsheet" color="neutral" variant="outline" @click="downloadTemplate('xlsx')" />
 </div>

 <div class="rounded-xl border border-default bg-elevated/30 p-4 text-sm">
 <p><strong>Formatos aceites:</strong> CSV e XLSX</p>
 <p class="mt-2"><strong>Cabeçalhos obrigatórios:</strong></p>
 <ul class="mt-2 list-disc pl-5">
 <li><code>process_number</code></li>
 <li><code>nif</code></li>
 </ul>
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard title="Exemplo de ficheiro" icon="i-lucide-table-properties" variant="outline" class="w-full">
 <template #body>
 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[800px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">process_number</th>
 <th class="px-4 py-3 text-left font-medium text-toned">nif</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="row in templateRows" :key="row.process_number">
 <td class="px-4 py-3 text-toned">{{ row.process_number }}</td>
 <td class="px-4 py-3 text-toned">{{ row.nif }}</td>
 </tr>
 </tbody>
 </table>
 </div>
 </template>
 </UPageCard>

 <UPageCard title="Upload" icon="i-lucide-upload" variant="outline" class="w-full">
 <template #body>
 <div class="space-y-4">
 <div
 class="rounded-2xl border-2 border-dashed p-6 text-center transition"
 :class="isDragging || selectedFile
 ? 'border-primary bg-primary/10 ring-1 ring-primary/20'
 : 'border-default bg-elevated/20 hover:border-primary/60 hover:bg-primary/5'"
 @dragenter.prevent="isDragging = true"
 @dragover.prevent="isDragging = true"
 @dragleave.prevent="isDragging = false"
 @drop.prevent="onDrop"
 >
 <p class="mb-2 text-sm font-medium text-highlighted">
 Arraste um ficheiro CSV ou XLSX para aqui, ou escolha um ficheiro manualmente.
 </p>
 <p class="mb-4 text-sm text-toned">
 Clique na área destacada ou use o botão abaixo para selecionar o ficheiro.
 </p>
 <input
 ref="fileInput"
 type="file"
 accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
 class="hidden"
 @change="onFileChange"
 >

 <div class="flex justify-center">
 <UButton
 label="Escolher ficheiro"
 icon="i-lucide-folder-open"
 color="primary"
 variant="solid"
 @click="openFilePicker"
 />
 </div>

 <p class="mt-3 text-sm text-toned">
 {{ selectedFile ? `Ficheiro selecionado: ${selectedFile.name}` : 'Nenhum ficheiro selecionado.' }}
 </p>
 </div>

 <div class="flex flex-wrap justify-center gap-2">
 <UButton label="Pré-visualizar" icon="i-lucide-search" :disabled="!canPreview" :loading="previewLoading" @click="previewImport" />
 </div>
 </div>
 </template>
 </UPageCard>

 <template v-if="previewResult">
 <div class="grid gap-3 md:grid-cols-4">
 <UPageCard title="Total de linhas" description="Total de registos lidos do ficheiro." variant="subtle" class="w-full">
 <template #body><p class="text-2xl font-semibold">{{ previewCounts.total }}</p></template>
 </UPageCard>
 <UPageCard title="Linhas válidas" description="Prontas para seguir para confirmação." variant="subtle" class="w-full">
 <template #body><p class="text-2xl font-semibold">{{ previewCounts.valid }}</p></template>
 </UPageCard>
 <UPageCard title="Linhas inválidas" description="Têm erros e precisam de correção." variant="subtle" class="w-full">
 <template #body><p class="text-2xl font-semibold">{{ previewCounts.invalid }}</p></template>
 </UPageCard>
 <UPageCard title="Linhas duplicadas" description="Já existem ou entram em conflito." variant="subtle" class="w-full">
 <template #body><p class="text-2xl font-semibold">{{ previewCounts.duplicates }}</p></template>
 </UPageCard>
 </div>

 <UPageCard title="Pré-visualização" icon="i-lucide-search-check" variant="outline" class="w-full">
 <template #body>
 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[800px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Linha</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Processo</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Email derivado</th>
 <th class="px-4 py-3 text-left font-medium text-toned">NIF</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Turma</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ano de escolaridade</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Erros</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="row in previewRows" :key="row.row_number">
 <td class="px-4 py-3 text-toned">{{ row.row_number }}</td>
 <td class="px-4 py-3 text-toned">{{ row.process_number }}</td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="row.email" />
 </td>
 <td class="px-4 py-3 text-toned">{{ row.nif }}</td>
 <td class="px-4 py-3 text-toned">{{ selectedClassGroupLabel }}</td>
 <td class="px-4 py-3 text-toned">{{ selectedCurricularYearLabel }}</td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="selectedCourseLabel" />
 </td>
 <td class="px-4 py-3 text-toned">
 <UBadge :label="statusLabel(row.status)" :color="statusColor(row.status)" variant="subtle" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="Array.isArray(row.errors) ? row.errors.join(' | ') : ''" />
 </td>
 <td class="px-4 py-3">
 <TableActionButton
 v-if="row.status !== 'valid'"
 label="Remover linha"
 icon="i-lucide-trash"
 @click="removeRow(row.row_number)"
 />
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="mt-4 flex flex-wrap justify-end gap-2">
 <UButton label="Limpar pré-visualização" color="neutral" variant="outline" @click="resetPreview" />
 <UButton label="Confirmar importação" icon="i-lucide-check" :disabled="!canConfirm" :loading="confirmLoading" @click="confirmImport" />
 </div>
 </template>
 </UPageCard>
 </template>

 <UPageCard v-if="confirmResult" title="Resultado da importação" icon="i-lucide-badge-check" variant="subtle" class="w-full">
 <template #body>
 <div class="grid gap-4 md:grid-cols-3">
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3">
 <p class="text-sm text-toned">Convites criados</p>
 <p class="text-2xl font-semibold text-highlighted">{{ confirmResult.created || 0 }}</p>
 </div>
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3">
 <p class="text-sm text-toned">Duplicados</p>
 <p class="text-2xl font-semibold text-highlighted">{{ confirmResult.duplicate_count || confirmResult.duplicates?.length || 0 }}</p>
 </div>
 <div class="rounded-xl border border-default bg-default/40 px-4 py-3">
 <p class="text-sm text-toned">Falhados</p>
 <p class="text-2xl font-semibold text-highlighted">{{ confirmResult.failed_count || confirmResult.failed_rows?.length || 0 }}</p>
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
 </template>
 </UDashboardPanel>
</template>
