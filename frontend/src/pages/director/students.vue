<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { useDirectorOperationalState } from '../../composables/useDirectorOperationalState'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
 directorStudentLabel,
 enrollmentStatusLabel,
 fetchDirectorStudents,
 summarizeSuperDirectorError,
 type DirectorStudent
} from '../../utils/director'

const auth = useAuthStore()
const router = useRouter()
const directorState = useDirectorOperationalState()
const canManageAssignments = directorState.canManageAssignments
const waitingMessage = directorState.waitingMessage
const waitingReason = directorState.waitingReason

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<DirectorStudent[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
 search: '',
 internship_status: 'all'
})

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 },
 { label: '100', value: 100 }
]
const internshipStatusOptions = [
 { label: 'Todos', value: 'all' },
 { label: 'Sem estágio', value: 'no_internship' },
 { label: 'Proposta pendente', value: 'proposal_pending' },
 { label: 'Atribuído', value: 'assigned' },
 { label: 'Em curso', value: 'in_progress' },
 { label: 'Concluído', value: 'completed' }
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

async function loadStudents() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchDirectorStudents(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search || undefined,
 internship_status: filters.internship_status === 'all' ? undefined : filters.internship_status
 })

 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os estudantes.')
 } finally {
 loading.value = false
 }
}

function resetFilters() {
 filters.search = ''
 filters.internship_status = 'all'
 page.value = 1
}

function internshipStatusLabel(item: DirectorStudent) {
 return item.internship_status_label || internshipStatusOptions.find(option => option.value === item.internship_status)?.label || 'Sem estágio'
}

function internshipStatusColor(item: DirectorStudent) {
 const status = String(item.internship_status || '').trim().toLowerCase()
 if (status === 'completed') return 'success'
 if (status === 'in_progress') return 'primary'
 if (status === 'assigned') return 'info'
 if (status === 'proposal_pending') return 'warning'
 return 'neutral'
}

function openStudentDetail(studentId?: number | string) {
 if (!studentId) return
 void router.push(`/director/students/${studentId}`)
}

watch(
 () => [page.value, pageSize.value, filters.search, filters.internship_status],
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

watch(
 () => filters.internship_status,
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
 <UDashboardPanel id="director-students">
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
 title="Estudantes"
description="Estudantes da área atribuída no ano letivo atual."
 icon="i-lucide-graduation-cap"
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

 <UAlert
 v-if="waitingReason"
 color="warning"
 variant="soft"
 icon="i-lucide-hourglass"
 :title="waitingReason === 'no_class_scope' ? 'Sem turma ' : 'Sem curso atribuído'"
 :description="waitingMessage"
 />

 <div v-if="canManageAssignments" class="flex flex-wrap justify-end gap-2">
 <UButton
 label="Transição de ano"
 icon="i-lucide-calendar-sync"
 color="neutral"
 variant="outline"
 @click="router.push('/director/students/year-transition')"
 />
 </div>

 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome, email ou processo" />
 </UFormField>

 <UFormField label="Estágio">
 <USelect v-model="filters.internship_status" :items="internshipStatusOptions" />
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
 <table class="w-full min-w-[720px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Nome</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Processo</th>
 <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Turma</th>
 <th class="w-[11%] px-4 py-3 text-left font-medium text-toned">Ano de escolaridade</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estágio</th>
 <th class="w-[5%] px-4 py-3 text-left font-medium text-toned">Ação</th>
 </tr>
 </thead>

 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 A carregar estudantes...
 </td>
 </tr>

 <tr v-else-if="items.length === 0">
 <td colspan="8" class="px-4 py-6 text-center text-toned">
 Não existem estudantes para apresentar.
 </td>
 </tr>

 <tr v-for="item in items" :key="item.id || item.email">
 <td class="px-4 py-3 font-medium text-highlighted">
 <TableText :value="directorStudentLabel(item)" />
 </td>
 <td class="px-4 py-3 text-toned">
 {{ item.student_number || '—' }}
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.course" />
 </td>
 <td class="px-4 py-3 text-toned">
 {{ item.class_group || '—' }}
 </td>
 <td class="px-4 py-3 text-toned">
 {{ item.curricular_year || '—' }}
 </td>
 <td class="px-4 py-3 text-toned">
 {{ enrollmentStatusLabel(item.status) }}
 </td>
 <td class="px-4 py-3">
 <UBadge :label="internshipStatusLabel(item)" :color="internshipStatusColor(item)" variant="soft" />
 </td>
 <td class="px-4 py-3">
 <div class="flex flex-nowrap items-center gap-2">
 <TableActionButton
 v-if="item.id"
 label="Ver detalhe"
 icon="i-lucide-eye"
 @click="openStudentDetail(item.id)"
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} estudante(s) encontrado(s).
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
