<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
 directorOfferStatusLabel,
 fetchDirectorOffers,
 summarizeSuperDirectorError,
 type DirectorOffer
} from '../../utils/director'

const auth = useAuthStore()
const router = useRouter()
const ALL_STATUS = 'all'

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<DirectorOffer[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
 search: '',
 status: ALL_STATUS
})

const statusOptions = [
 { label: 'Todas', value: ALL_STATUS },
 { label: 'Submetidas', value: 'submitted' },
 { label: 'Aprovadas', value: 'approved' },
 { label: 'Rejeitadas', value: 'rejected' },
 { label: 'Ativas', value: 'active' },
 { label: 'Concluídas', value: 'completed' }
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
 const context = await fetchPlatformContext(auth.state.accessToken)
 activeYearCode.value = context.active_school_year?.code || ''
 } catch {
 activeYearCode.value = ''
 }
}

async function loadOffers() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchDirectorOffers(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search || undefined,
 status: filters.status !== ALL_STATUS ? filters.status : undefined
 })

 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as propostas de estágio.')
 } finally {
 loading.value = false
 }
}

function resetFilters() {
 filters.search = ''
 filters.status = ALL_STATUS
 page.value = 1
}

function openReview(id?: number | string) {
 if (!id) return
 void router.push(`/director/offers/${id}/review`)
}

function planningStatusLabel(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'ready_for_daily_log') return 'Pronto para diário'
 if (normalized === 'validated') return 'Planeamento validado'
 return 'Planeamento final por fechar'
}

function planningStatusColor(value?: string | null) {
 const normalized = String(value || '').trim().toLowerCase()
 if (normalized === 'ready_for_daily_log') return 'success'
 if (normalized === 'validated') return 'primary'
 return 'warning'
}

watch(
 () => [page.value, pageSize.value, filters.search, filters.status],
 async () => {
 await loadOffers()
 }
)

watch(
 () => [filters.search, filters.status],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 await loadSupportData()
 await loadOffers()
})
</script>

<template>
 <UDashboardPanel id="director-offers">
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
 title="Propostas de estágio"
 description="Consulta das propostas de estágio dentro da área de responsabilidade do diretor."
 icon="i-lucide-briefcase-business"
 variant="subtle"
 class="w-full"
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
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Proposta, empresa ou curso" />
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
 <table class="w-full min-w-[760px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Proposta</th>
 <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="w-[9%] px-4 py-3 text-left font-medium text-toned">Ano letivo</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[11%] px-4 py-3 text-left font-medium text-toned">Planeamento</th>
 <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Rejeição</th>
 <th class="w-[110px] px-4 py-3 text-left font-medium text-toned">Ação</th>
 </tr>
 </thead>

 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 A carregar propostas de estágio...
 </td>
 </tr>

 <tr v-else-if="items.length === 0">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 Não existem propostas de estágio para apresentar.
 </td>
 </tr>

 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3 font-medium text-highlighted">
 <TableText :value="item.title" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.company_name" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.course_name" />
 </td>
 <td class="px-4 py-3 text-toned">
 {{ item.school_year_code || '—' }}
 </td>
 <td class="px-4 py-3 text-toned">
 {{ directorOfferStatusLabel(item.status) }}
 </td>
 <td class="px-4 py-3 text-toned">
 <UBadge :color="planningStatusColor(item.planning_readiness?.status)" variant="subtle">
 {{ planningStatusLabel(item.planning_readiness?.status) }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.rejection_reason" />
 </td>
 <td class="px-4 py-3">
 <TableActionButton label="Rever proposta" icon="i-lucide-search-check" @click="openReview(item.id)" />
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} proposta(s) encontrada(s).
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
