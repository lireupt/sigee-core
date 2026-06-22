<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
 fetchDirectorDailySummaryReportDetail,
 fetchDirectorDailySummaryReports,
 formatDirectorDate,
 formatDirectorDateTime,
 reviewDirectorDailySummaryReport,
 summarizeDirectorDailySummaryReportError,
 type DirectorDailySummaryReportRow
} from '../../utils/director'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const ALL_STATUSES = '__all_statuses__'

const loading = ref(false)
const reviewing = ref(false)
const error = ref('')
const success = ref('')
const items = ref<DirectorDailySummaryReportRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)

const detailOpen = ref(false)
const detailLoading = ref(false)
const detailError = ref('')
const detailItem = ref<DirectorDailySummaryReportRow | null>(null)
const reviewFeedback = ref('')

const filters = reactive({
 status: typeof route.query.status === 'string' ? route.query.status : ALL_STATUSES,
 student: typeof route.query.student === 'string' ? route.query.student : '',
 company: typeof route.query.company === 'string' ? route.query.company : '',
 search: typeof route.query.search === 'string' ? route.query.search : ''
})

const statusOptions = [
 { label: 'Todos os estados', value: ALL_STATUSES },
 { label: 'Submetido', value: 'submitted' },
 { label: 'Necessita de alterações', value: 'needs_changes' },
 { label: 'Aprovado', value: 'approved' },
]

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const canReview = computed(() => String(detailItem.value?.status || '').toLowerCase() === 'submitted')

function reportStatusLabel(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'draft') return 'Rascunho'
 if (normalized === 'submitted') return 'Submetido'
 if (normalized === 'needs_changes') return 'Necessita de alterações'
 if (normalized === 'approved') return 'Aprovado'
 return value || '—'
}

function reportStatusColor(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'submitted') return 'warning'
 if (normalized === 'needs_changes') return 'error'
 if (normalized === 'approved') return 'success'
 return 'neutral'
}

function openPdf(url?: string | null) {
 if (!url) return
 window.open(url, '_blank', 'noopener')
}

async function loadReports() {
 if (!auth.state.accessToken) return
 const actingContext = auth.state.selectedContext || 'director'

 loading.value = true
 error.value = ''

 try {
 const response = await fetchDirectorDailySummaryReports(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 status: filters.status !== ALL_STATUSES ? filters.status : undefined,
 student: filters.student || undefined,
 company: filters.company || undefined,
 search: filters.search || undefined
 }, {
 actingContext
 })
 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeDirectorDailySummaryReportError(caught)
 } finally {
 loading.value = false
 }
}

async function openDetail(item: DirectorDailySummaryReportRow) {
 if (!auth.state.accessToken) return
 const actingContext = auth.state.selectedContext || 'director'

 detailOpen.value = true
 detailLoading.value = true
 detailError.value = ''
 detailItem.value = null
 reviewFeedback.value = ''

 try {
 detailItem.value = await fetchDirectorDailySummaryReportDetail(auth.state.accessToken, item.id, { actingContext })
 reviewFeedback.value = detailItem.value.review_feedback || ''
 } catch (caught) {
 detailError.value = summarizeDirectorDailySummaryReportError(caught, 'Não foi possível carregar o detalhe do mapa final.')
 } finally {
 detailLoading.value = false
 }
}

async function reviewReport(decision: 'approved' | 'needs_changes') {
 if (!auth.state.accessToken || !detailItem.value?.id) return
 const actingContext = auth.state.selectedContext || 'director'

 reviewing.value = true
 detailError.value = ''
 success.value = ''

 try {
 detailItem.value = await reviewDirectorDailySummaryReport(auth.state.accessToken, detailItem.value.id, {
 decision,
 review_feedback: reviewFeedback.value
 }, {
 actingContext
 })
 success.value = decision === 'approved'
 ? 'Mapa final aprovado com sucesso.'
 : 'Pedido de alterações enviado com sucesso.'
 await loadReports()
 } catch (caught) {
 detailError.value = summarizeDirectorDailySummaryReportError(caught, 'Não foi possível rever o mapa final.')
 } finally {
 reviewing.value = false
 }
}

watch(
 () => [page.value, pageSize.value, filters.status, filters.student, filters.company, filters.search],
 async () => {
 router.replace({
 query: {
...route.query,
 page: String(page.value),
 page_size: String(pageSize.value),
 status: filters.status,
 student: filters.student || undefined,
 company: filters.company || undefined,
 search: filters.search || undefined
 }
 })
 await loadReports()
 }
)

watch(
 () => [pageSize.value, filters.status, filters.student, filters.company, filters.search],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 if (typeof route.query.page === 'string' && Number(route.query.page) > 0) page.value = Number(route.query.page)
 if (typeof route.query.page_size === 'string' && Number(route.query.page_size) > 0) pageSize.value = Number(route.query.page_size)
 await loadReports()
})
</script>

<template>
 <UDashboardPanel id="director-daily-summary-reports">
 <template #header>
 <UDashboardNavbar title="Direção de curso">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="max-h-[80dvh] space-y-6 overflow-y-auto">
 <UPageCard
 title="Mapa Final dos Sumários"
 description="Reveja os mapas finais gerados apenas a partir dos sumários diários já aprovados e submetidos formalmente pelos alunos."
 icon="i-lucide-file-text"
 variant="subtle"
 class="w-full"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <div class="grid gap-4 md:grid-cols-4">
 <div>
 <p class="mb-2 text-sm font-medium text-toned">Estado</p>
 <USelect v-model="filters.status" :items="statusOptions" class="w-full" />
 </div>
 <div>
 <p class="mb-2 text-sm font-medium text-toned">Aluno</p>
 <UInput v-model="filters.student" placeholder="ID do aluno" />
 </div>
 <div>
 <p class="mb-2 text-sm font-medium text-toned">Empresa</p>
 <UInput v-model="filters.company" placeholder="Empresa" />
 </div>
 <div>
 <p class="mb-2 text-sm font-medium text-toned">Linhas por página</p>
 <USelect v-model="pageSize" :items="pageSizeOptions" class="w-full" />
 </div>
 </div>

 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Pesquisar aluno, estágio ou empresa" />

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[740px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Aluno</th>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
 <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Estágio</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Submetido</th>
 <th class="w-[6%] px-4 py-3 text-left font-medium text-toned">Horas</th>
 <th class="w-[170px] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="7" class="px-4 py-6 text-center text-toned">A carregar mapas finais...</td>
 </tr>
 <tr v-else-if="items.length === 0">
<td colspan="7" class="px-4 py-6 text-center text-toned">Ainda não existem mapas finais submetidos nesta área.</td>
 </tr>
 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.student?.full_name" fallback="Aluno" />
 <TableText :value="item.student?.email" class="text-xs" muted />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.assignment?.company_name" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.assignment?.internship_title" />
 </td>
 <td class="px-4 py-3">
 <UBadge :color="reportStatusColor(item.status)" variant="subtle">
 {{ reportStatusLabel(item.status) }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">{{ formatDirectorDateTime(item.submitted_at) }}</td>
 <td class="px-4 py-3 text-toned">{{ item.source_approved_hours ?? 0 }} h</td>
 <td class="px-4 py-3">
 <div class="flex flex-nowrap items-center gap-2">
 <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openDetail(item)" />
 <TableActionButton
 v-if="item.pdf_url"
 label="Abrir PDF"
 icon="i-lucide-download"
 @click="openPdf(item.pdf_url)"
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex items-center justify-between text-sm text-toned">
 <p>{{ total }} mapa(s)</p>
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

 <UModal
 v-model:open="detailOpen"
 title="Detalhe do Mapa Final dos Sumários"
 description="Consulta do mapa formal consolidado exclusivamente a partir dos sumários diários aprovados."
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <UAlert v-if="detailError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="detailError" />

 <div v-if="detailLoading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
 A carregar detalhe...
 </div>

 <template v-else-if="detailItem">
 <UPageCard title="Contexto" icon="i-lucide-briefcase-business" variant="outline">
 <template #body>
 <div class="grid gap-2 text-sm md:grid-cols-2">
 <p><span class="font-medium text-highlighted">Aluno:</span> {{ detailItem.student?.full_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Empresa:</span> {{ detailItem.assignment?.company_name || '—' }}</p>
 <p><span class="font-medium text-highlighted">Estágio:</span> {{ detailItem.assignment?.internship_title || '—' }}</p>
 <p><span class="font-medium text-highlighted">Ano letivo:</span> {{ detailItem.assignment?.school_year_code || '—' }}</p>
 <p><span class="font-medium text-highlighted">Submetido:</span> {{ formatDirectorDateTime(detailItem.submitted_at) }}</p>
 <p><span class="font-medium text-highlighted">Horas aprovadas:</span> {{ detailItem.source_approved_hours ?? 0 }} h</p>
 </div>
 </template>
 </UPageCard>

 <div class="flex flex-wrap gap-3">
 <UButton
 v-if="detailItem.pdf_url"
 label="Abrir PDF"
 icon="i-lucide-file-text"
 @click="openPdf(detailItem.pdf_url)"
 />
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[380px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Horas</th>
 <th class="w-[45%] px-4 py-3 text-left font-medium text-toned">Atividades</th>
 <th class="w-[35%] px-4 py-3 text-left font-medium text-toned">Observações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="row in detailItem.snapshot?.rows || []" :key="row.entry_id || row.entry_date">
 <td class="px-4 py-3 text-toned">{{ formatDirectorDate(row.entry_date) }}</td>
 <td class="px-4 py-3 text-toned">{{ row.hours || 0 }} h</td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="row.activities_summary" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="row.observations_by_student" />
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <UTextarea
 v-model="reviewFeedback"
 :rows="4"
 placeholder="Feedback para o aluno"
 />

 <div class="flex flex-wrap justify-end gap-3">
 <UButton
 v-if="canReview"
 label="Pedir alterações"
 color="warning"
 variant="soft"
 :loading="reviewing"
 @click="reviewReport('needs_changes')"
 />
 <UButton
 v-if="canReview"
 label="Aprovar"
 :loading="reviewing"
 @click="reviewReport('approved')"
 />
 </div>
 </template>
 </div>
 </template>
 </UModal>
</template>
