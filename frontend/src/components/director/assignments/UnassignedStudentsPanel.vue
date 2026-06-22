<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../../stores/auth'
import { fetchPlatformContext } from '../../../utils/platformAdmin'
import {
 directorStudentLabel,
 enrollmentStatusLabel,
 fetchDirectorStudents,
 summarizeSuperDirectorError,
 type DirectorStudent
} from '../../../utils/director'

const auth = useAuthStore()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<DirectorStudent[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
 search: ''
})

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 },
 { label: '100', value: 100 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

function formatHours(value?: number | null) {
 const hours = Number(value || 0)
 if (!Number.isFinite(hours)) return '0 h'
 return `${Number.isInteger(hours) ? hours : Number(hours.toFixed(2))} h`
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

async function loadStudents() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchDirectorStudents(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search || undefined,
 has_assignment: 'false'
 })

 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os estudantes sem estágio.')
 } finally {
 loading.value = false
 }
}

function resetFilters() {
 filters.search = ''
 page.value = 1
}

function openStudentDetail(studentId?: number | string) {
 if (!studentId) return
 void router.push(`/director/students/${studentId}`)
}

watch(
 () => [page.value, pageSize.value, filters.search],
 async () => {
 await loadStudents()
 }
)

watch(
 () => filters.search,
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 await loadSupportData()
 await loadStudents()
})
</script>

<template>
 <div class="space-y-6">
 <UPageCard
 title="Estudantes sem estágio"
 description="Lista de estudantes da área atribuída sem estágio registado no ano letivo atual."
 icon="i-lucide-search-check"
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

 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome, email ou processo" />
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
 <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">
 Nome
 </th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">
 Processo
 </th>
 <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">
 Correio eletrónico
 </th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">
 Curso
 </th>
 <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">
 Turma
 </th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">
 Estado
 </th>
 <th class="w-[96px] px-4 py-3 text-left font-medium text-toned">
 Ação
 </th>
 </tr>
 </thead>

 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="7" class="px-4 py-6 text-center text-toned">
 A carregar estudantes sem estágio...
 </td>
 </tr>

 <tr v-else-if="items.length === 0">
 <td colspan="7" class="px-4 py-6 text-center text-toned">
 Não existem estudantes sem estágio na área atual.
 </td>
 </tr>

 <tr v-for="item in items" :key="item.id || item.email">
 <td class="px-4 py-3 font-medium text-highlighted">
 <div class="grid gap-1">
 <span>{{ directorStudentLabel(item) }}</span>
 <div v-if="item.placement_context === 'reassignment'" class="flex flex-wrap items-center gap-2">
 <UBadge color="warning" variant="subtle">
 Recolocação
 </UBadge>
 <span class="text-xs font-normal text-toned">Estágio anterior interrompido</span>
 </div>
 <p
 v-if="item.placement_context === 'reassignment' && item.last_interrupted_assignment?.company_name"
 class="text-xs font-normal text-toned"
 >
 Última empresa:
 <TableText :value="item.last_interrupted_assignment.company_name" class="max-w-[180px]" />
 </p>
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 {{ item.student_number || '—' }}
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.email" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.course" />
 </td>
 <td class="px-4 py-3 text-toned">
 {{ item.class_group || '—' }}
 </td>
 <td class="px-4 py-3 text-toned">
 <div class="grid gap-1">
 <span>{{ enrollmentStatusLabel(item.status) }}</span>
 <span
 v-if="item.last_interrupted_assignment?.interruption_reason"
 class="text-xs text-toned"
 >
 {{ item.last_interrupted_assignment?.interruption_reason }}
 </span>
 <span
 v-if="item.placement_context === 'reassignment'"
 class="text-xs text-toned"
 >
 Em falta: {{ formatHours(item.last_interrupted_assignment?.remaining_hours) }}
 </span>
 </div>
 </td>
 <td class="px-4 py-3">
 <TableActionButton
 v-if="item.id"
 label="Ver detalhe"
 icon="i-lucide-eye"
 @click="openStudentDetail(item.id)"
 />
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} estudante(s) sem estágio.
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
