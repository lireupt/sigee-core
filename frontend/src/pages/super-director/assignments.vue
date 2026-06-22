<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
  assignmentStatusLabel,
  exportSuperDirectorAssignmentsCsv,
  fetchSuperDirectorAssignments,
  formatSuperDirectorDate,
  summarizeSuperDirectorError,
  type SuperDirectorAssignment
} from '../../utils/superDirector'

const auth = useAuthStore()
const router = useRouter()
const ALL_STATUSES = 'all'

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<SuperDirectorAssignment[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
  search: '',
  status: ALL_STATUSES
})

const statusOptions = [
  { label: 'Todos os estados', value: ALL_STATUSES },
  { label: 'Por aceitar', value: 'proposed' },
  { label: 'Aceites', value: 'accepted' },
  { label: 'Interrupção pedida', value: 'interruption_requested' },
  { label: 'Interrompidos', value: 'interrupted' },
  { label: 'Recusadas', value: 'declined' },
  { label: 'Canceladas', value: 'cancelled' },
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

async function loadAssignments() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorAssignments(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      search: filters.search || undefined,
      status: filters.status !== ALL_STATUSES ? filters.status : undefined
    })

    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os estágios.')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.search = ''
  filters.status = ALL_STATUSES
  page.value = 1
}

function openDetail(id?: number | string) {
  if (!id) return
  void router.push(`/super-director/assignments/${id}`)
}

async function exportCsv() {
  if (!auth.state.accessToken) return

  error.value = ''

  try {
    const blob = await exportSuperDirectorAssignmentsCsv(auth.state.accessToken, {
      search: filters.search || undefined,
      status: filters.status !== ALL_STATUSES ? filters.status : undefined
    })

    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'assignments.csv'
    link.click()
    URL.revokeObjectURL(url)
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível exportar os estágios.')
  }
}

watch(
  () => [page.value, pageSize.value, filters.search, filters.status],
  async () => {
    await loadAssignments()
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
  await loadAssignments()
})
</script>

<template>
  <UDashboardPanel id="super-director-assignments">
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
          title="Estágios em curso"
          description="Leitura transversal dos estágios para acompanhar estado, desvios e eventuais intervenções."
          icon="i-lucide-briefcase-business"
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
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Aluno, empresa ou curso" />
                </UFormField>

                <UFormField label="Estado">
                  <USelect v-model="filters.status" :items="statusOptions" />
                </UFormField>

                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="flex justify-end">
                <div class="flex flex-wrap gap-2">
                  <UButton
                    label="Registos de horas"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-clock-3"
                    to="/super-director/assignments/timesheets"
                  />
                  <UButton
                    label="Export CSV"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-download"
                    @click="exportCsv"
                  />
                  <UButton
                    label="Limpar filtros"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-rotate-ccw"
                    @click="resetFilters"
                  />
                </div>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Aluno</th>
                      <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Curso</th>
                      <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Datas</th>
                      <th class="w-[96px] px-4 py-3 text-left font-medium text-toned">Ação</th>
                    </tr>
                  </thead>

                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        A carregar estágios...
                      </td>
                    </tr>

                    <tr v-else-if="items.length === 0">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        Não existem estágios para apresentar.
                      </td>
                    </tr>

                    <tr v-for="item in items" :key="item.id">
                      <td class="px-4 py-3 font-medium text-highlighted">
                        <TableText :value="item.student_label || item.student_email" fallback="Aluno" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.internship?.course_name || item.internship?.course?.name" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.internship?.company_name || item.internship?.company?.name" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ assignmentStatusLabel(item.status) }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="grid gap-1">
                          <span>Proposta: {{ formatSuperDirectorDate(item.proposed_at) }}</span>
                          <span>Resposta: {{ formatSuperDirectorDate(item.responded_at) }}</span>
                        </div>
                      </td>
                      <td class="px-4 py-3">
                        <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openDetail(item.id)" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">
                  {{ total }} estágio(ões) encontrada(s).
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
