<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { fetchPlatformContext, type SchoolYear } from '../../utils/platformAdmin'
import {
 applicationStatusLabel,
 assignmentStatusLabel,
 fetchAvailableSchoolYears,
 fetchSuperDirectorApplications,
 summarizeSuperDirectorError,
 formatSuperDirectorDateTime,
 type SuperDirectorApplication
} from '../../utils/superDirector'

const auth = useAuthStore()
const router = useRouter()
const CONTEXT_YEAR = '__context_year__'
const ALL_STATUSES = '__all_statuses__'

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<SuperDirectorApplication[]>([])
const schoolYears = ref<SchoolYear[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
 school_year: CONTEXT_YEAR,
 status: ALL_STATUSES,
 search: ''
})

const yearOptions = computed(() => {
 const options = [{ label: 'Ano letivo em contexto', value: CONTEXT_YEAR }]
 schoolYears.value.forEach(item => {
 options.push({ label: item.code, value: item.code })
 })
 return options
})

const statusOptions = [
 { label: 'Todos os estados', value: ALL_STATUSES },
 { label: 'Interesse registado', value: 'applied' },
 { label: 'Selecionado para proposta', value: 'shortlisted' },
 { label: 'Rejeitada', value: 'rejected' },
 { label: 'Retirada', value: 'withdrawn' }
]

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 },
 { label: '100', value: 100 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

async function loadSupportData() {
 if (!auth.state.accessToken) return

 try {
 const [context, years] = await Promise.all([
 fetchPlatformContext(auth.state.accessToken),
 fetchAvailableSchoolYears(auth.state.accessToken)
 ])

 activeYearCode.value = context.active_school_year?.code || ''
 schoolYears.value = years
 } catch {
 activeYearCode.value = ''
 schoolYears.value = []
 }
}

async function loadApplications() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchSuperDirectorApplications(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search || undefined,
 status: filters.status !== ALL_STATUSES ? filters.status : undefined,
 school_year: filters.school_year !== CONTEXT_YEAR ? filters.school_year : undefined
 })

 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os interesses registados.')
 } finally {
 loading.value = false
 }
}

function resetFilters() {
 filters.school_year = CONTEXT_YEAR
 filters.status = ALL_STATUSES
 filters.search = ''
 page.value = 1
}

function openStudentDetail(studentId?: number | string) {
 if (!studentId) return
 void router.push(`/super-director/students/${studentId}`)
}

function openAssignmentDetail(assignmentId?: number | string) {
 if (!assignmentId) return
 void router.push(`/super-director/assignments/${assignmentId}`)
}

watch(
 () => [page.value, pageSize.value, filters.school_year, filters.status, filters.search],
 async () => {
 await loadApplications()
 }
)

watch(
 () => [filters.school_year, filters.status, filters.search],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 await loadSupportData()
 await loadApplications()
})
</script>

<template>
 <UDashboardPanel id="super-director-applications">
 <template #header>
 <UDashboardNavbar title="Supervisão transversal">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <UPageCard
 title="Interesses dos alunos"
 description="Visão transversal dos interesses registados para identificar bloqueios, desvios e necessidade de intervenção."
 icon="i-lucide-send"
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
 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Aluno, proposta ou empresa" />
 </UFormField>

 <UFormField label="Ano letivo">
 <USelect v-model="filters.school_year" :items="yearOptions" />
 </UFormField>

 <UFormField label="Estado">
 <USelect v-model="filters.status" :items="statusOptions" />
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
 <table class="w-full min-w-[560px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Estudante</th>
 <th class="w-[27%] px-4 py-3 text-left font-medium text-toned">Proposta</th>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Contexto</th>
 <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[11%] px-4 py-3 text-left font-medium text-toned">Registado em</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>

 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="6" class="px-4 py-6 text-center text-toned">
 A carregar interesses...
 </td>
 </tr>

 <tr v-else-if="items.length === 0">
 <td colspan="6" class="px-4 py-6 text-center text-toned">
 Não existem interesses registados para apresentar.
 </td>
 </tr>

 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3">
 <div class="grid gap-1">
 <strong class="min-w-0 text-highlighted">
 <TableText :value="item.student_name || item.student_email" />
 </strong>
 <span class="text-xs text-toned">Proc. {{ item.student_number || '—' }}</span>
 </div>
 </td>
 <td class="px-4 py-3">
 <div class="grid gap-1">
 <strong class="min-w-0 text-highlighted">
 <TableText :value="item.internship_offer_title" />
 </strong>
 <TableText :value="item.company_name" class="text-xs" muted />
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="`${item.course_name || '—'} / ${item.school_year_code || '—'}`" />
 </td>
 <td class="px-4 py-3 text-toned">
 <div class="grid gap-1">
 <span>{{ applicationStatusLabel(item.status) }}</span>
 <span v-if="item.assignment_status" class="text-xs">
 Atribuição: {{ assignmentStatusLabel(item.assignment_status) }}
 </span>
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 {{ formatSuperDirectorDateTime(item.created_at) }}
 </td>
 <td class="px-4 py-3">
 <div v-if="item.student || item.assignment_id" class="flex flex-nowrap items-center gap-2">
 <TableActionButton
 v-if="item.student"
 label="Abrir estudante"
 icon="i-lucide-eye"
 color="neutral"
 variant="outline"
 @click="openStudentDetail(item.student)"
 />
 <TableActionButton
 v-if="item.assignment_id"
 label="Abrir atribuição"
 icon="i-lucide-send"
 @click="openAssignmentDetail(item.assignment_id)"
 />
 </div>
 <span v-else class="text-sm text-toned">Sem ação direta</span>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} interesse(s) encontrado(s).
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
 </UDashboardPanel>
</template>
