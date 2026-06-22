<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  fetchTutorAssignment,
  fetchTutorAssignmentHistory,
  type TutorAssignmentDetail,
  type TutorAssignmentHistoryItem
} from '../../utils/tutorArea'
import { companyDailyLogStatusLabel } from '../../utils/companyArea'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const assignment = ref<TutorAssignmentDetail | null>(null)
const rows = ref<TutorAssignmentHistoryItem[]>([])
const loading = ref(false)
const error = ref('')
const selectedFilter = ref('all')

const assignmentId = computed(() => String(route.params.id || ''))
const student = computed(() => assignment.value?.student_profile || null)
const internship = computed(() => assignment.value?.internship || null)
const dailyLogSummary = computed(() => assignment.value?.daily_log_summary || null)

const hourSummaryCards = computed(() => {
  const summary = dailyLogSummary.value
  return [
    { title: 'Horas previstas', value: summaryHours(summary?.total_required_hours) },
    { title: 'Horas submetidas', value: summaryHours(summary?.submitted_hours) },
    { title: 'Horas aprovadas', value: summaryHours(summary?.approved_hours) },
    { title: 'Horas pendentes', value: summaryHours(summary?.pending_hours) },
    { title: 'Horas em falta', value: summaryHours(summary?.remaining_hours) },
    { title: 'Execução', value: `${Number(summary?.execution_percentage || 0)}%` }
  ]
})

const filterOptions = [
  { label: 'Todos', value: 'all' },
  { label: 'Aprovados', value: 'approved' },
  { label: 'Pendentes', value: 'pending' },
  { label: 'Em falta', value: 'missing' },
  { label: 'Exceções', value: 'exceptions' },
  { label: 'Compensações', value: 'compensation' },
  { label: 'Extraordinários', value: 'extraordinary' }
]

const filteredRows = computed(() => rows.value.filter((row) => {
  if (selectedFilter.value === 'all') return true
  if (selectedFilter.value === 'approved') return row.status === 'approved'
  if (selectedFilter.value === 'pending') return ['pending', 'submitted'].includes(row.status)
  if (selectedFilter.value === 'missing') return row.status === 'missing'
  if (selectedFilter.value === 'exceptions') return Boolean(row.exception) || ['excused', 'not_required'].includes(row.status)
  if (selectedFilter.value === 'compensation') return row.type === 'compensation'
  if (selectedFilter.value === 'extraordinary') return row.type === 'extraordinary'
  return true
}))

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString('pt-PT')
}

function formatHours(value?: number | string | null) {
  if (value === null || value === undefined || value === '') return '—'
  return `${value} h`
}

function summaryHours(value?: number | null) {
  const hours = Number(value || 0)
  return `${Number.isInteger(hours) ? hours : hours.toFixed(1)} h`
}

function typeLabel(value?: string | null) {
  if (value === 'compensation') return 'Compensação'
  if (value === 'extraordinary') return 'Extraordinário'
  return 'Planeado'
}

function statusLabel(row: TutorAssignmentHistoryItem) {
  if (row.status === 'pending') return 'Planeado / por preencher'
  if (row.status === 'missing') return 'Em falta'
  if (row.status === 'excused') return 'Falta justificada'
  if (row.status === 'not_required') return 'Dispensado / não obrigatório'
  return companyDailyLogStatusLabel(row.status)
}

function statusColor(row: TutorAssignmentHistoryItem) {
  if (row.status === 'approved') return 'success'
  if (row.status === 'submitted') return 'warning'
  if (row.status === 'needs_changes' || row.status === 'missing') return 'error'
  if (row.status === 'excused' || row.status === 'not_required') return 'info'
  return 'neutral'
}

function observation(row: TutorAssignmentHistoryItem) {
  if (row.observation) return row.observation
  if (row.exception?.student_note) return row.exception.student_note
  if (row.entry?.extraordinary_reason) return row.entry.extraordinary_reason
  if (row.compensation_for_date) return `Compensa o dia ${formatDate(row.compensation_for_date)}`
  return '—'
}

async function load() {
  if (!assignmentId.value) return
  loading.value = true
  error.value = ''
  try {
    const [detail, history] = await Promise.all([
      fetchTutorAssignment(assignmentId.value, auth.state.accessToken),
      fetchTutorAssignmentHistory(auth.state.accessToken, assignmentId.value)
    ])
    assignment.value = detail
    rows.value = history
  } catch {
    assignment.value = null
    rows.value = []
    error.value = 'Não foi possível carregar o histórico deste estágio.'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
})

watch(() => route.params.id, () => {
  void load()
})
</script>

<template>
  <UDashboardPanel id="tutor-assignment-history">
    <template #header>
      <UDashboardNavbar title="Histórico do estágio">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-xl font-semibold text-highlighted">Histórico completo</h1>
            <p class="text-sm text-toned">{{ student?.full_name || 'Aluno' }} · {{ internship?.title || 'Estágio' }}</p>
          </div>

          <div class="flex flex-wrap gap-2">
            <UButton
              label="Pendentes de validação"
              color="neutral"
              variant="outline"
              icon="i-lucide-clipboard-check"
              @click="router.push('/tutor/review')"
            />
            <UButton
              label="Voltar"
              color="neutral"
              variant="outline"
              icon="i-lucide-arrow-left"
              @click="router.push(`/tutor/assignments/${assignmentId}`)"
            />
          </div>
        </div>

        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <UPageCard v-if="dailyLogSummary" title="Resumo de horas" icon="i-lucide-chart-column" variant="subtle">
          <template #body>
            <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-6">
              <div
                v-for="card in hourSummaryCards"
                :key="card.title"
                class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm"
              >
                <p class="font-medium text-toned">{{ card.title }}</p>
                <p class="mt-2 text-2xl font-semibold text-highlighted">{{ card.value }}</p>
              </div>
            </div>
          </template>
        </UPageCard>

        <UPageCard title="Percurso do estágio" icon="i-lucide-history" variant="subtle">
          <template #body>
            <div class="space-y-4">
              <div class="flex flex-wrap gap-2">
                <UButton
                  v-for="option in filterOptions"
                  :key="option.value"
                  :label="option.label"
                  size="sm"
                  :color="selectedFilter === option.value ? 'primary' : 'neutral'"
                  :variant="selectedFilter === option.value ? 'solid' : 'outline'"
                  @click="selectedFilter = option.value"
                />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[560px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Data</th>
                      <th class="w-[13%] px-4 py-3 text-left font-medium text-toned">Tipo</th>
                      <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Horas</th>
                      <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Resumo</th>
                      <th class="w-[21%] px-4 py-3 text-left font-medium text-toned">Observação</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">A carregar histórico...</td>
                    </tr>
                    <tr v-else-if="filteredRows.length === 0">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">Não existem acontecimentos para o filtro selecionado.</td>
                    </tr>
                    <tr v-for="row in filteredRows" :key="row.key" class="hover:bg-elevated/20">
                      <td class="px-4 py-3 text-toned">{{ formatDate(row.date) }}</td>
                      <td class="px-4 py-3 text-toned">{{ typeLabel(row.type) }}</td>
                      <td class="px-4 py-3">
                        <UBadge :color="statusColor(row)" variant="subtle">
                          {{ statusLabel(row) }}
                        </UBadge>
                      </td>
                      <td class="px-4 py-3 text-toned">{{ formatHours(row.hours) }}</td>
                      <td class="px-4 py-3 text-toned">{{ row.summary || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ observation(row) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>
</template>
