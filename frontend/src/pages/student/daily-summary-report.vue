<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import {
  fetchStudentDailyLog,
  fetchStudentDailySummaryReport,
  formatStudentDate,
  formatStudentDateTime,
  studentDailySummaryReportStatusColor,
  studentDailySummaryReportStatusLabel,
  submitStudentDailySummaryReport,
  summarizeStudentDailyLogError,
  type StudentDailyLog,
  type StudentDailySummaryReport
} from '../../utils/student'

const auth = useAuthStore()
const router = useRouter()
const { confirmAction } = useSystemDialog()

const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const success = ref('')
const dailyLog = ref<StudentDailyLog | null>(null)
const dailySummaryReport = ref<StudentDailySummaryReport | null>(null)

const dailySummaryRows = computed(() => dailySummaryReport.value?.snapshot?.rows || [])
const latestDailySummaryRows = computed(() => dailySummaryRows.value.slice(-10).reverse())
const readiness = computed(() => dailySummaryReport.value?.readiness || null)
const blockedReasons = computed(() => readiness.value?.reasons || [])
const reportStatus = computed(() => String(dailySummaryReport.value?.status || '').trim().toLowerCase())
const canSubmitReport = computed(() =>
  Boolean(readiness.value?.is_ready) && ['draft', 'needs_changes'].includes(reportStatus.value)
)
const approvedHours = computed(() =>
  dailySummaryReport.value?.source_approved_hours ?? dailySummaryReport.value?.snapshot?.totals?.approved_hours ?? 0
)
const approvedEntryCount = computed(() =>
  dailySummaryReport.value?.source_entry_count ?? dailySummaryRows.value.length
)
const reportStatusDescription = computed(() => {
  if (reportStatus.value === 'approved') return 'O mapa final foi aprovado e o PDF fica disponível para consulta.'
  if (reportStatus.value === 'submitted') return 'O mapa final foi submetido e aguarda revisão pela direção.'
  if (reportStatus.value === 'needs_changes') return 'A direção pediu alterações antes da submissão final.'
  if (readiness.value?.is_ready) return 'Já reúne as condições para submeter o mapa final.'
  return 'Ainda existem condições por cumprir antes da submissão.'
})
const readinessMetrics = computed(() => [
  {
    label: 'Horas exigidas',
    value: `${readiness.value?.required_hours ?? 0} h`,
    icon: 'i-lucide-clock-3'
  },
  {
    label: 'Horas aprovadas',
    value: `${readiness.value?.approved_hours ?? 0} h`,
    icon: 'i-lucide-circle-check-big'
  },
  {
    label: 'Sumários aprovados',
    value: String(readiness.value?.approved_entry_count ?? 0),
    icon: 'i-lucide-badge-check'
  },
  {
    label: 'Pendentes de revisão',
    value: String(readiness.value?.pending_review_count ?? 0),
    icon: 'i-lucide-hourglass'
  }
])

async function loadPage() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const [log, report] = await Promise.all([
      fetchStudentDailyLog(auth.state.accessToken),
      fetchStudentDailySummaryReport(auth.state.accessToken)
    ])
    dailyLog.value = log
    dailySummaryReport.value = report
  } catch (caught) {
    dailyLog.value = null
    dailySummaryReport.value = null
    error.value = summarizeStudentDailyLogError(caught, 'Não foi possível carregar o mapa final dos sumários.')
  } finally {
    loading.value = false
  }
}

async function submitDailySummary() {
  if (!auth.state.accessToken) return
  const confirmed = await confirmAction({
    title: 'Submeter Mapa Final dos Sumários?',
    description: 'Depois de submetido, o mapa fica em revisão pela direção.',
    confirmLabel: 'Submeter mapa',
    color: 'success'
  })
  if (!confirmed) return

  submitting.value = true
  error.value = ''
  success.value = ''

  try {
    dailySummaryReport.value = await submitStudentDailySummaryReport(auth.state.accessToken)
    success.value = 'Mapa Final dos Sumários submetido com sucesso.'
  } catch (caught) {
    error.value = summarizeStudentDailyLogError(caught, 'Não foi possível submeter o mapa final dos sumários.')
  } finally {
    submitting.value = false
  }
}

function openPdf(url?: string | null) {
  if (!url) return
  window.open(url, '_blank', 'noopener')
}

onMounted(async () => {
  await loadPage()
})
</script>

<template>
  <UDashboardPanel id="student-daily-summary-report">
    <template #header>
      <UDashboardNavbar title="Área do aluno">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-5">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="space-y-1">
            <h1 class="text-2xl font-semibold text-highlighted">Mapa final dos sumários</h1>
            <p class="text-sm text-toned">
              Consolidação dos sumários aprovados para fecho formal do estágio.
            </p>
          </div>
          <UButton
            label="Atualizar"
            color="neutral"
            variant="outline"
            icon="i-lucide-rotate-ccw"
            :loading="loading"
            @click="loadPage"
          />
        </div>

        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <UAlert
          v-if="success"
          color="success"
          variant="soft"
          icon="i-lucide-circle-check"
          :title="success"
        />

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
          A carregar mapa final...
        </div>

        <template v-else-if="dailySummaryReport">
          <section class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <div class="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
              <div class="min-w-0 space-y-4">
                <div class="flex flex-wrap items-center gap-2">
                  <UBadge :color="studentDailySummaryReportStatusColor(dailySummaryReport.status)" variant="subtle">
                    {{ studentDailySummaryReportStatusLabel(dailySummaryReport.status) }}
                  </UBadge>
                  <UBadge :color="readiness?.is_ready ? 'success' : 'warning'" variant="soft">
                    {{ readiness?.is_ready ? 'Pronto para submissão' : 'Com pendências' }}
                  </UBadge>
                </div>

                <div>
                  <h2 class="text-xl font-semibold text-highlighted">
                    {{ dailyLog?.assignment.internship?.title || 'Estágio' }}
                  </h2>
                  <p class="text-sm text-toned">
                    {{ dailyLog?.assignment.company_name || 'Empresa' }}
                  </p>
                </div>

                <p class="max-w-3xl text-sm text-toned">
                  {{ reportStatusDescription }}
                </p>

                <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                    <p class="text-xs font-medium uppercase text-toned">Entradas aprovadas</p>
                    <p class="mt-1 text-xl font-semibold text-highlighted">{{ approvedEntryCount }}</p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                    <p class="text-xs font-medium uppercase text-toned">Horas aprovadas</p>
                    <p class="mt-1 text-xl font-semibold text-highlighted">{{ approvedHours }} h</p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                    <p class="text-xs font-medium uppercase text-toned">Submetido em</p>
                    <p class="mt-1 font-semibold text-highlighted">{{ formatStudentDateTime(dailySummaryReport.submitted_at) }}</p>
                  </div>
                  <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
                    <p class="text-xs font-medium uppercase text-toned">Revisto em</p>
                    <p class="mt-1 font-semibold text-highlighted">{{ formatStudentDateTime(dailySummaryReport.reviewed_at) }}</p>
                  </div>
                </div>
              </div>

              <div class="flex shrink-0 flex-wrap gap-3 lg:justify-end">
                <UButton
                  label="Submeter mapa final"
                  icon="i-lucide-send"
                  :disabled="!canSubmitReport"
                  :loading="submitting"
                  @click="submitDailySummary"
                />
                <UButton
                  v-if="dailySummaryReport.pdf_url"
                  label="Abrir PDF"
                  icon="i-lucide-file-text"
                  color="neutral"
                  variant="outline"
                  @click="openPdf(dailySummaryReport.pdf_url)"
                />
              </div>
            </div>
          </section>

          <UAlert
            v-if="reportStatus === 'needs_changes' && dailySummaryReport.review_feedback"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            title="A direção pediu alterações."
            :description="dailySummaryReport.review_feedback"
          />

          <section class="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <div class="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div class="space-y-2">
                  <h2 class="text-base font-semibold text-highlighted">Condições para submissão</h2>
                  <p class="text-sm text-toned">
                    Pode submeter quando tiver horas aprovadas suficientes e nenhum registo pendente de revisão.
                  </p>
                </div>
                <UBadge
                  :label="readiness?.is_ready ? 'Pronto' : 'Ainda não pronto'"
                  :color="readiness?.is_ready ? 'success' : 'warning'"
                  variant="subtle"
                />
              </div>

              <div class="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <div
                  v-for="item in readinessMetrics"
                  :key="item.label"
                  class="rounded-lg border border-default bg-default/40 px-4 py-3"
                >
                  <div class="flex items-start justify-between gap-3">
                    <div>
                      <p class="text-xs font-medium uppercase text-toned">{{ item.label }}</p>
                      <p class="mt-1 text-xl font-semibold text-highlighted">{{ item.value }}</p>
                    </div>
                    <UIcon :name="item.icon" class="size-5 text-primary" />
                  </div>
                </div>
              </div>

              <div v-if="blockedReasons.length > 0" class="mt-5 rounded-lg border border-warning/30 bg-warning/5 px-4 py-3">
                <p class="text-sm font-medium text-highlighted">O que falta resolver</p>
                <ul class="mt-2 list-disc space-y-1 pl-5 text-sm text-toned">
                  <li v-for="reason in blockedReasons" :key="reason">{{ reason }}</li>
                </ul>
              </div>
            </div>

            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <h2 class="text-base font-semibold text-highlighted">Contexto do estágio</h2>
              <div class="mt-4 grid gap-3 text-sm">
                <p><span class="font-medium text-highlighted">Empresa:</span> {{ dailyLog?.assignment.company_name || '—' }}</p>
                <p><span class="font-medium text-highlighted">Estágio:</span> {{ dailyLog?.assignment.internship?.title || '—' }}</p>
                <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-1">
                  <p><span class="font-medium text-highlighted">Início:</span> {{ formatStudentDate(dailyLog?.assignment.internship?.start_date) }}</p>
                  <p><span class="font-medium text-highlighted">Fim:</span> {{ formatStudentDate(dailyLog?.assignment.internship?.end_date) }}</p>
                </div>
              </div>
            </div>
          </section>

          <section class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <div class="space-y-4">
              <UIcon name="i-lucide-book-open-text" class="size-6 text-primary" />

              <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <p class="text-sm text-toned">
                  Mostramos aqui os {{ latestDailySummaryRows.length }} sumários mais recentes para manter a consulta rápida. O histórico completo fica numa vista própria.
                </p>
                <UButton
                  label="Ver histórico completo"
                  color="neutral"
                  variant="outline"
                  :disabled="dailySummaryRows.length === 0"
                  @click="router.push('/student/daily-summary-report/history')"
                />
              </div>
            </div>

            <div class="mt-4 w-full overflow-x-auto rounded-xl border border-default">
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
                  <tr v-if="latestDailySummaryRows.length === 0">
                    <td colspan="5" class="px-4 py-6 text-center text-toned">
                      Ainda não existem sumários aprovados para consolidar.
                    </td>
                  </tr>
                  <tr v-for="row in latestDailySummaryRows" :key="row.entry_id || row.entry_date">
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
          </section>
        </template>

        <div v-else class="rounded-xl border border-dashed border-default px-4 py-6 text-center text-toned">
          Ainda não existem dados disponíveis para o mapa final dos sumários.
        </div>
      </div>
    </template>
  </UDashboardPanel>
</template>
