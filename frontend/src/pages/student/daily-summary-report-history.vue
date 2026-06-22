<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  fetchStudentDailySummaryReport,
  formatStudentDate,
  summarizeStudentDailyLogError,
  type StudentDailySummaryReport
} from '../../utils/student'

type DailySummaryRow = NonNullable<NonNullable<StudentDailySummaryReport['snapshot']>['rows']>[number]

const auth = useAuthStore()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const dailySummaryReport = ref<StudentDailySummaryReport | null>(null)
const page = ref(1)
const pageSize = ref(20)
const search = ref('')

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

const rows = computed<DailySummaryRow[]>(() => dailySummaryReport.value?.snapshot?.rows || [])
const orderedRows = computed(() => [...rows.value].reverse())
const filteredRows = computed(() => {
  const query = search.value.trim().toLowerCase()
  if (!query) return orderedRows.value

  return orderedRows.value.filter(row => [
    row.entry_date,
    row.activities_summary,
    row.observations_by_student
  ].some(value => String(value || '').toLowerCase().includes(query)))
})
const total = computed(() => filteredRows.value.length)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const paginatedRows = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filteredRows.value.slice(start, start + pageSize.value)
})

async function loadHistory() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    dailySummaryReport.value = await fetchStudentDailySummaryReport(auth.state.accessToken)
  } catch (caught) {
    dailySummaryReport.value = null
    error.value = summarizeStudentDailyLogError(caught, 'Não foi possível carregar o histórico dos sumários.')
  } finally {
    loading.value = false
  }
}

watch(
  () => [pageSize.value, search.value],
  () => {
    page.value = 1
  }
)

watch(totalPages, () => {
  page.value = Math.min(page.value, totalPages.value)
})

onMounted(async () => {
  await loadHistory()
})
</script>

<template>
  <UDashboardPanel id="student-daily-summary-report-history">
    <template #header>
      <UDashboardNavbar title="Área do aluno">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-xl font-semibold text-highlighted">Histórico dos sumários</h1>
            <p class="text-sm text-toned">Consulta paginada dos sumários aprovados incluídos no mapa final.</p>
          </div>

          <UButton
            label="Voltar ao mapa final"
            color="neutral"
            variant="outline"
            icon="i-lucide-arrow-left"
            @click="router.push('/student/daily-summary-report')"
          />
        </div>

        <UPageCard title="Histórico completo" icon="i-lucide-history" variant="subtle">
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="error"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="error"
              />

              <div class="flex flex-wrap items-end justify-between gap-3">
                <div class="grid gap-3 md:grid-cols-2">
                  <UFormField label="Estado">
                    <USelect :model-value="'approved'" :items="[{ label: 'Aprovados', value: 'approved' }]" disabled />
                  </UFormField>
                  <UFormField label="Linhas por página">
                    <USelect v-model="pageSize" :items="pageSizeOptions" />
                  </UFormField>
                </div>

                <div class="w-full max-w-md">
                  <UFormField label="Pesquisar">
                    <UInput
                      v-model="search"
                      icon="i-lucide-search"
                      placeholder="Pesquisar atividades ou observações"
                    />
                  </UFormField>
                </div>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[540px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Data</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Horas</th>
                      <th class="w-[38%] px-4 py-3 text-left font-medium text-toned">Atividades</th>
                      <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Observações</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">A carregar histórico...</td>
                    </tr>
                    <tr v-else-if="paginatedRows.length === 0">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">Não existem sumários que correspondam aos filtros selecionados.</td>
                    </tr>
                    <tr v-for="row in paginatedRows" :key="row.entry_id || row.entry_date">
                      <td class="px-4 py-3 text-toned">{{ formatStudentDate(row.entry_date) }}</td>
                      <td class="px-4 py-3 text-toned">{{ row.hours || 0 }} h</td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="row.activities_summary" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="row.observations_by_student" />
                      </td>
                      <td class="px-4 py-3 text-toned">Aprovado</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3">
                <p class="text-sm text-toned">Total de registos: {{ total }}</p>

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
