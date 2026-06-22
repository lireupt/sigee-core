<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../../stores/auth'
import { fetchPlatformContext } from '../../../utils/platformAdmin'
import {
 assignmentStatusLabel,
 fetchDirectorAssignments,
 formatDirectorDate,
 summarizeSuperDirectorError,
 type DirectorAssignmentListItem
} from '../../../utils/director'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const DEFAULT_MODE = 'low'

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<DirectorAssignmentListItem[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
 mode: DEFAULT_MODE,
 search: ''
})

const modeOptions = [
 { label: 'Progressão baixa', value: 'low' },
 { label: 'Quase concluídas', value: 'near_complete' }
]

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 },
 { label: '100', value: 100 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const pageTitle = computed(() => filters.mode === 'near_complete' ? 'Estágios quase concluídos' : 'Estágios com progressão baixa')
const pageDescription = computed(() => (
 filters.mode === 'near_complete'
 ? 'Lista de estágios aceites próximos da conclusão.'
 : 'Lista de estágios aceites com progresso reduzido.'
))

function syncModeFromRoute() {
 const requested = String(route.query.mode || '').trim().toLowerCase()
 filters.mode = requested === 'near_complete' ? 'near_complete' : DEFAULT_MODE
}

async function loadSupportData() {
 if (!auth.state.accessToken) return

 try {
 const context = await fetchPlatformContext(auth.state.accessToken)
 activeYearCode.value = context.active_school_year?.code || ''
 } catch {
 activeYearCode.value = ''
 }
}

async function loadAssignments() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchDirectorAssignments(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search || undefined,
 progress: filters.mode as 'low' | 'near_complete'
 })

 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a lista de atenção.')
 } finally {
 loading.value = false
 }
}

function resetFilters() {
 filters.search = ''
 page.value = 1
}

function updateMode(mode: string) {
 const normalized = mode === 'near_complete' ? 'near_complete' : DEFAULT_MODE
 if (filters.mode === normalized) return
 filters.mode = normalized
 void router.replace({ query: {...route.query, mode: normalized } })
}

function openAssignment(id?: number | string) {
 if (!id) return
 void router.push(`/director/assignments/${id}`)
}

function openStudent(studentId?: number | string) {
 if (!studentId) return
 void router.push(`/director/students/${studentId}`)
}

watch(
 () => route.query.mode,
 () => {
 syncModeFromRoute()
 }
)

watch(
 () => [page.value, pageSize.value, filters.mode, filters.search],
 async () => {
 await loadAssignments()
 }
)

watch(
 () => [filters.mode, filters.search],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 syncModeFromRoute()
 await loadSupportData()
 await loadAssignments()
})
</script>

<template>
 <div class="space-y-6">
 <UPageCard
 :title="pageTitle"
 :description="pageDescription"
 icon="i-lucide-triangle-alert"
 variant="subtle"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="activeYearCode"
 color="info"
 variant="soft"
 icon="i-lucide-calendar-check-2"
 :title="`Ano letivo em contexto: ${activeYearCode}`"
 />

 <UAlert
 v-if="error"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="error"
 />

 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
 <UFormField label="Vista">
 <USelect
 :model-value="filters.mode"
 :items="modeOptions"
 @update:model-value="updateMode(String($event))"
 />
 </UFormField>

 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Aluno, empresa ou estágio" />
 </UFormField>

 <UFormField label="Linhas por página">
 <USelect v-model="pageSize" :items="pageSizeOptions" />
 </UFormField>
 </div>

 <div class="flex justify-end">
 <UButton
 label="Limpar filtros"
 color="neutral"
 variant="outline"
 icon="i-lucide-rotate-ccw"
 @click="resetFilters"
 />
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[700px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">
 Aluno
 </th>
 <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">
 Estágio
 </th>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">
 Empresa
 </th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">
 Curso
 </th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">
 Estado
 </th>
 <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">
 Datas
 </th>
 <th class="w-[96px] px-4 py-3 text-left font-medium text-toned">
 Ações
 </th>
 </tr>
 </thead>

 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="7" class="px-4 py-6 text-center text-toned">
 A carregar lista de atenção...
 </td>
 </tr>

 <tr v-else-if="items.length === 0">
 <td colspan="7" class="px-4 py-6 text-center text-toned">
 Não existem estágios nesta lista para o área atual.
 </td>
 </tr>

 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3">
 <div class="grid gap-1">
 <strong class="min-w-0 text-highlighted">
 <TableText :value="item.student_label || item.student_email" fallback="Aluno" />
 </strong>
 <button
 v-if="item.student"
 type="button"
 class="text-left text-xs text-primary hover:underline"
 @click="openStudent(item.student)"
 >
 Abrir estudante
 </button>
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.internship?.title" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.internship?.company_name || item.internship?.company?.name" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.internship?.course_name || item.internship?.course?.name" />
 </td>
 <td class="px-4 py-3 text-toned">
 {{ assignmentStatusLabel(item.status) }}
 </td>
 <td class="px-4 py-3 text-toned">
 <div class="grid gap-1">
 <span>Proposta: {{ formatDirectorDate(item.proposed_at) }}</span>
 <span>Resposta: {{ formatDirectorDate(item.responded_at) }}</span>
 </div>
 </td>
 <td class="px-4 py-3">
 <TableActionButton label="Abrir estágio" icon="i-lucide-arrow-up-right" @click="openAssignment(item.id)" />
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} estágio(ões) nesta fila.
 </p>

 <UPagination
 :page="page"
 :items-per-page="pageSize"
 :total="total"
 :sibling-count="1"
 show-edges
 @update:page="page = Math.min($event, totalPages)"
 />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
</template>
