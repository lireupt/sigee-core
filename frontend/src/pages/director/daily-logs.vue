<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
 fetchAllDirectorAssignments,
 fetchAllDirectorDailyLogs,
 fetchAllDirectorExpectedDayExceptions,
 formatDirectorDateTime,
 summarizeDirectorDailyLogError,
 type DirectorAssignmentListItem,
 type DirectorDailyLogQueueItem,
 type DirectorExpectedDayExceptionListItem
} from '../../utils/director'
import {
 buildDirectorDailyLogOverviewRows,
 directorDailyLogOverviewStatusColor,
 directorDailyLogOverviewStatusLabel,
 filterDirectorDailyLogOverviewRows,
 type DirectorDailyLogOverviewFilter
} from '../../utils/directorDailyLogOverview'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const assignments = ref<DirectorAssignmentListItem[]>([])
const entries = ref<DirectorDailyLogQueueItem[]>([])
const exceptions = ref<DirectorExpectedDayExceptionListItem[]>([])

const page = ref(1)
const pageSize = ref(10)
const filters = reactive({
 scope: (typeof route.query.scope === 'string' ? route.query.scope : 'all') as DirectorDailyLogOverviewFilter,
 search: typeof route.query.search === 'string' ? route.query.search : ''
})

const scopeOptions: Array<{ label: string, value: DirectorDailyLogOverviewFilter }> = [
 { label: 'Todos', value: 'all' },
 { label: 'Com pendentes', value: 'pending' },
 { label: 'Com faltas', value: 'missing' },
 { label: 'Com justificações', value: 'exceptions' },
 { label: 'Sem problemas', value: 'clean' }
]

const tabsUi = {
 trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}

const pageSizeOptions = [
 { label: '10', value: 10 }
]

const currentSchoolYearCode = computed(() => auth.state.contextScopeSummary?.school_year || '')

const aggregatedRows = computed(() => buildDirectorDailyLogOverviewRows({
 assignments: assignments.value,
 entries: entries.value,
 exceptions: exceptions.value
}))

const filteredRows = computed(() => filterDirectorDailyLogOverviewRows({
 rows: aggregatedRows.value,
 query: filters.search,
 scope: filters.scope
}))

const total = computed(() => filteredRows.value.length)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const paginatedRows = computed(() => {
 const start = (page.value - 1) * pageSize.value
 return filteredRows.value.slice(start, start + pageSize.value)
})

const summaryCards = computed(() => {
 const rows = filteredRows.value
 return [
 {
 title: 'Alunos em acompanhamento',
 value: String(rows.length),
 icon: 'i-lucide-users'
 },
 {
 title: 'Registos por validar',
 value: String(rows.reduce((sum, row) => sum + row.pending_logs_count, 0)),
 icon: 'i-lucide-file-text'
 },
 {
 title: 'Dias em falta',
 value: String(rows.reduce((sum, row) => sum + row.missing_days_count, 0)),
 icon: 'i-lucide-calendar-range'
 },
 {
 title: 'Justificações pendentes',
 value: String(rows.reduce((sum, row) => sum + row.pending_exceptions_count, 0)),
 icon: 'i-lucide-file-warning'
 }
 ]
})

const queueEmptyMessage = computed(() => {
 if (loading.value) return 'A carregar acompanhamento...'
 if (filters.scope === 'pending') return 'Não existem estágios com registos por validar.'
 if (filters.scope === 'missing') return 'Não existem estágios com dias em falta.'
 if (filters.scope === 'exceptions') return 'Não existem estágios com justificações pendentes.'
 if (filters.scope === 'clean') return 'Não existem estágios totalmente resolvidos para os filtros atuais.'
 if (filters.search) return 'Nenhum estágio corresponde à pesquisa indicada.'
 return 'Não existem alunos para os filtros selecionados.'
})

function queueRowClass(row: { overall_status: string }) {
 if (row.overall_status === 'action_required') return 'cursor-pointer bg-error/5 hover:bg-error/10'
 if (row.overall_status === 'pending_review') return 'cursor-pointer bg-warning/5 hover:bg-warning/10'
 if (row.overall_status === 'missing_days') return 'cursor-pointer bg-warning/5 hover:bg-warning/10'
 return 'cursor-pointer hover:bg-elevated/30'
}

async function loadOverview() {
 if (!auth.state.accessToken) return
 const actingContext = auth.state.selectedContext || 'director'

 loading.value = true
 error.value = ''

 try {
 const [assignmentItems, dailyLogItems, exceptionItems] = await Promise.all([
 fetchAllDirectorAssignments(auth.state.accessToken, {
 school_year: currentSchoolYearCode.value || undefined
 }),
 fetchAllDirectorDailyLogs(auth.state.accessToken, {
 school_year: currentSchoolYearCode.value || undefined
 }, { actingContext }),
 fetchAllDirectorExpectedDayExceptions(auth.state.accessToken, {
 status: 'pending',
 school_year: currentSchoolYearCode.value || undefined
 }, { actingContext })
 ])

 assignments.value = assignmentItems
 entries.value = dailyLogItems
 exceptions.value = exceptionItems
 } catch (caught) {
 assignments.value = []
 entries.value = []
 exceptions.value = []
 error.value = summarizeDirectorDailyLogError(caught, 'Não foi possível carregar o acompanhamento.')
 } finally {
 loading.value = false
 }
}

function openAssignment(id?: number | string) {
 if (!id) return
 void router.push(`/director/daily-logs/assignments/${id}`)
}

watch(
 () => [filters.scope, filters.search, page.value, pageSize.value],
 () => {
 router.replace({
 query: {
...route.query,
 scope: filters.scope,
 search: filters.search || undefined,
 page: String(page.value),
 page_size: String(pageSize.value)
 }
 })
 }
)

watch(
 () => [filters.scope, filters.search, pageSize.value],
 () => {
 page.value = 1
 }
)

watch(totalPages, (value) => {
 if (page.value > value) {
 page.value = value
 }
})

onMounted(async () => {
 if (typeof route.query.page === 'string' && Number(route.query.page) > 0) {
 page.value = Number(route.query.page)
 }
 if (typeof route.query.page_size === 'string' && Number(route.query.page_size) > 0) {
 pageSize.value = Number(route.query.page_size)
 }
 await loadOverview()
})
</script>

<template>
 <UDashboardPanel id="director-daily-logs">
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
	 title="Diário de Estágio"
description="Vista centrada por aluno para acompanhar pendentes, faltas e justificações de cada estágio."
 icon="i-lucide-file-text"
 variant="subtle"
 class="w-full"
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

 <div class="grid gap-4 lg:grid-cols-4">
 <UPageCard
 v-for="card in summaryCards"
 :key="card.title"
 :title="card.title"
 :icon="card.icon"
 variant="outline"
 >
 <template #body>
 <div class="space-y-2">
 <p class="text-sm font-medium text-toned">{{ card.title }}</p>
 <p class="text-2xl font-semibold text-highlighted">
 {{ loading ? '—' : card.value }}
 </p>
 </div>
 </template>
 </UPageCard>
 </div>

 <UTabs
 v-model="filters.scope"
 :items="scopeOptions"
 :content="false"
 :ui="tabsUi"
 class="w-full"
 />

 <div class="grid gap-3 md:grid-cols-[minmax(0,1fr)_180px]">
 <UFormField label="Pesquisar">
 <UInput
 v-model="filters.search"
 icon="i-lucide-search"
 placeholder="Aluno ou empresa"
 />
 </UFormField>

 <UFormField label="Linhas por página">
 <USelect v-model="pageSize" :items="pageSizeOptions" />
 </UFormField>
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[800px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Aluno</th>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
 <th class="w-[11%] px-4 py-3 text-left font-medium text-toned">Registos por validar</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Dias em falta</th>
 <th class="w-[13%] px-4 py-3 text-left font-medium text-toned">Justificações pendentes</th>
 <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Estado geral</th>
 <th class="w-[11%] px-4 py-3 text-left font-medium text-toned">Última atividade</th>
 <th class="w-[170px] px-4 py-3 text-left font-medium text-toned">Ação</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 A carregar acompanhamento...
 </td>
 </tr>
 <tr v-else-if="paginatedRows.length === 0">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 {{ queueEmptyMessage }}
 </td>
 </tr>
 <tr
 v-for="row in paginatedRows"
 :key="row.assignment_id"
 :class="queueRowClass(row)"
 @click="openAssignment(row.assignment_id)"
 >
 <td class="px-4 py-3 text-toned">
 <TableText :value="row.student_name" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="row.company_name" />
 </td>
 <td class="px-4 py-3 text-toned">
 <UBadge :color="row.pending_logs_count > 0 ? 'warning' : 'neutral'" variant="subtle">
 {{ row.pending_logs_count }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">
 <UBadge :color="row.missing_days_count > 0 ? 'warning' : 'neutral'" variant="subtle">
 {{ row.missing_days_count }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">
 <UBadge :color="row.pending_exceptions_count > 0 ? 'error' : 'neutral'" variant="subtle">
 {{ row.pending_exceptions_count }}
 </UBadge>
 </td>
 <td class="px-4 py-3">
 <UBadge :color="directorDailyLogOverviewStatusColor(row.overall_status)" variant="subtle">
 {{ directorDailyLogOverviewStatusLabel(row.overall_status) }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">
 {{ row.latest_activity_at ? formatDirectorDateTime(row.latest_activity_at) : '—' }}
 </td>
 <td class="px-4 py-3">
 <TableActionButton
 label="Ver acompanhamento"
 icon="i-lucide-eye"
 @click.stop="openAssignment(row.assignment_id)"
 />
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex items-center justify-between text-sm text-toned">
 <span>{{ total }} aluno(s)</span>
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
