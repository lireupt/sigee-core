<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  downloadFinalDailyLogMapPdf,
  FINAL_DAILY_LOG_MAP_ACTION_LABEL,
  FINAL_DAILY_LOG_MAP_DESCRIPTION,
  FINAL_DAILY_LOG_MAP_TITLE,
  FINAL_DAILY_LOG_MAP_UNAVAILABLE_MESSAGE,
  summarizeFinalDailyLogMapError,
  triggerFinalDailyLogMapDownload
} from '../../utils/finalDailyLogMap'
import {
  companyAssignmentStatusLabel,
  companyDailyLogStatusLabel,
  companyFinalEvaluationStatusLabel,
  planningStatusColor,
  planningStatusLabel
} from '../../utils/companyArea'
import {
  fetchAssignmentFollowUpRecords,
  followUpContactTypeLabel,
  followUpParticipantLabel,
  followUpVisibilityColor,
  followUpVisibilityLabel,
  type InternshipFollowUpRecord
} from '../../utils/followUpRecords'
import { fetchTutorAssignment, type TutorAssignmentDetail } from '../../utils/tutorArea'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const detail = ref<TutorAssignmentDetail | null>(null)
const loading = ref(false)
const error = ref('')
const finalMapLoading = ref(false)
const finalMapError = ref('')
const followUpRecords = ref<InternshipFollowUpRecord[]>([])
const followUpLoading = ref(false)
const followUpError = ref('')

const assignmentId = computed(() => String(route.params.id || ''))
const planning = computed(() => detail.value?.planning_summary || null)
const internship = computed(() => detail.value?.internship || null)
const student = computed(() => detail.value?.student_profile || null)
const dailyLogSummary = computed(() => detail.value?.daily_log_summary || null)
const dailyLogEntries = computed(() => (detail.value?.daily_log_entries || []).slice(0, 10))
const finalEvaluationSummary = computed(() => detail.value?.final_evaluation_summary || null)
const hourSummaryCards = computed(() => {
  const summary = dailyLogSummary.value
  return [
    { title: 'Horas previstas', value: formatHours(summary?.total_required_hours), icon: 'i-lucide-clock' },
    { title: 'Horas submetidas', value: formatHours(summary?.submitted_hours), icon: 'i-lucide-file-clock' },
    { title: 'Horas aprovadas', value: formatHours(summary?.approved_hours), icon: 'i-lucide-circle-check-big' },
    { title: 'Horas pendentes', value: formatHours(summary?.pending_hours), icon: 'i-lucide-hourglass' },
    { title: 'Horas em falta', value: formatHours(summary?.remaining_hours), icon: 'i-lucide-calendar-x-2' },
    { title: 'Execução', value: `${Number(summary?.execution_percentage || 0)}%`, icon: 'i-lucide-gauge' }
  ]
})
const canOpenFinalDailyLogMap = computed(() =>
  ['completed', 'closed_early'].includes(String(detail.value?.assignment_status || '').trim().toLowerCase())
)

const finalDaysLabel = computed(() => {
  const days = (planning.value?.final_days || []).filter(day => day.is_active)
  return days.length ? days.map(day => weekdayLabel(day.weekday)).join(', ') : '—'
})

function formatDate(value?: string | null, withTime = false) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return withTime ? date.toLocaleString('pt-PT') : date.toLocaleDateString('pt-PT')
}

function formatFollowUpDate(value?: string | null) {
  return formatDate(value, true)
}

function formatHours(value?: number | null) {
  const hours = Number(value || 0)
  return `${Number.isInteger(hours) ? hours : hours.toFixed(1)} h`
}

function formatMinutesAsHours(value?: number | null) {
  if (value == null) return '—'
  const minutes = Number(value)
  const hours = minutes / 60
  return `${Number.isInteger(hours) ? hours : hours.toFixed(2).replace(/\.00$/, '')} horas`
}

function weekdayLabel(value?: string | null) {
  const normalized = String(value || '').trim().toLowerCase()
  const labels: Record<string, string> = {
    mon: 'Seg',
    tue: 'Ter',
    wed: 'Qua',
    thu: 'Qui',
    fri: 'Sex',
    sat: 'Sáb',
    sun: 'Dom'
  }
  return labels[normalized] || value || '—'
}

async function load(id: string) {
  loading.value = true
  followUpLoading.value = true
  error.value = ''
  finalMapError.value = ''
  followUpError.value = ''
  try {
    const [assignmentDetail, records] = await Promise.all([
      fetchTutorAssignment(id, auth.state.accessToken),
      auth.state.accessToken ? fetchAssignmentFollowUpRecords(auth.state.accessToken, id) : Promise.resolve([])
    ])
    detail.value = assignmentDetail
    followUpRecords.value = records
  } catch {
    error.value = 'Não foi possível carregar este estágio.'
    detail.value = null
    followUpRecords.value = []
  } finally {
    loading.value = false
    followUpLoading.value = false
  }
}

async function openFinalDailyLogMap() {
  if (!auth.state.accessToken || !assignmentId.value || finalMapLoading.value || !canOpenFinalDailyLogMap.value) return

  finalMapError.value = ''
  finalMapLoading.value = true
  try {
    const file = await downloadFinalDailyLogMapPdf(auth.state.accessToken, assignmentId.value)
    triggerFinalDailyLogMapDownload(file, assignmentId.value)
  } catch (caught) {
    finalMapError.value = summarizeFinalDailyLogMapError(caught, 'Não foi possível abrir o PDF do mapa final dos sumários.')
  } finally {
    finalMapLoading.value = false
  }
}

onMounted(() => {
  if (assignmentId.value) void load(assignmentId.value)
})

watch(() => route.params.id, (value) => {
  const id = String(value || '')
  if (id) void load(id)
})
</script>

<template>
  <UDashboardPanel id="tutor-assignment-detail">
    <template #header>
      <UDashboardNavbar title="Área do tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-xl font-semibold text-highlighted">Acompanhamento do estágio</h1>
            <p class="text-sm text-toned">Informação do estágio deste aluno na empresa.</p>
          </div>

          <UButton
            label="Voltar"
            color="neutral"
            variant="outline"
            icon="i-lucide-arrow-left"
            @click="router.push('/tutor/assignments')"
          />
        </div>

        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
          A carregar estágio...
        </div>

        <template v-else-if="detail">
          <div class="grid gap-4 lg:grid-cols-2">
            <UPageCard title="Identificação" icon="i-lucide-id-card" variant="subtle">
              <template #body>
                <div class="grid gap-2 text-sm">
                  <p><span class="font-medium text-highlighted">Nome do aluno:</span> {{ student?.full_name || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Email:</span> {{ student?.email || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Curso:</span> {{ internship?.course_name || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Turma:</span> {{ student?.class_group || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Ano de escolaridade:</span> {{ student?.curricular_year || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Empresa:</span> {{ internship?.company_legal_name || internship?.company_name || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Estado do estágio:</span> {{ companyAssignmentStatusLabel(detail.assignment_status) }}</p>
                </div>
              </template>
            </UPageCard>

            <UPageCard title="Responsabilidade" icon="i-lucide-users" variant="subtle">
              <template #body>
                <div class="space-y-4 text-sm">
                  <div class="rounded-xl border border-default bg-elevated/20 px-4 py-3">
                    <div class="flex flex-wrap items-start justify-between gap-3">
                      <div class="space-y-1">
                        <p class="font-medium text-highlighted">Estado</p>
                        <p class="text-toned">A operação diária está atribuída ao tutor responsável.</p>
                      </div>
                      <UBadge color="success" variant="subtle">
                        Tutor atribuído
                      </UBadge>
                    </div>
                    <div class="mt-3 grid gap-2 md:grid-cols-3">
                      <p><span class="font-medium text-highlighted">Empresa:</span> {{ internship?.company_legal_name || internship?.company_name || '—' }}</p>
                      <p><span class="font-medium text-highlighted">Tutor atual:</span> {{ detail.company_tutor_name || '—' }}</p>
                      <p><span class="font-medium text-highlighted">Unidade:</span> {{ detail.company_location_name || '—' }}</p>
                    </div>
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
                      label="Avaliação final"
                      icon="i-lucide-file-pen-line"
                      @click="router.push(`/tutor/assignments/${detail.id}/evaluation`)"
                    />
                  </div>
                </div>
              </template>
            </UPageCard>

            <UPageCard title="Planeamento do estágio" icon="i-lucide-calendar-range" variant="subtle">
              <template #body>
                <div class="space-y-3 text-sm">
                  <UBadge :color="planningStatusColor(planning?.planning_readiness?.status)" variant="subtle">
                    {{ planningStatusLabel(planning?.planning_readiness?.status) }}
                  </UBadge>
                  <p><span class="font-medium text-highlighted">Função:</span> {{ planning?.role || internship?.title || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Início:</span> {{ formatDate(planning?.start_date) }}</p>
                  <p><span class="font-medium text-highlighted">Fim:</span> {{ formatDate(planning?.end_date) }}</p>
                  <p><span class="font-medium text-highlighted">Dias planeados:</span> {{ finalDaysLabel }}</p>
                  <p><span class="font-medium text-highlighted">Horário final:</span> {{ planning?.final_time_start || '—' }} - {{ planning?.final_time_end || '—' }}</p>
                  <p><span class="font-medium text-highlighted">Pausa:</span> {{ planning?.final_break_minutes ?? 0 }} min</p>
                  <p><span class="font-medium text-highlighted">Carga diária prevista:</span> {{ formatMinutesAsHours(planning?.final_total_minutes) }}</p>
                  <p><span class="font-medium text-highlighted">Carga horária obrigatória:</span> {{ formatMinutesAsHours(planning?.required_total_minutes) }}</p>
                </div>
              </template>
            </UPageCard>

            <UPageCard title="Avaliação Final" icon="i-lucide-clipboard-check" variant="subtle">
              <template #body>
                <div class="space-y-4 text-sm">
                  <div class="rounded-xl border border-default bg-elevated/20 px-4 py-3">
                    <div class="flex flex-wrap items-center justify-between gap-3">
                      <p class="font-medium text-highlighted">
                        {{ companyFinalEvaluationStatusLabel(finalEvaluationSummary?.status) }}
                      </p>
                      <UBadge color="neutral" variant="subtle">
                        {{ companyFinalEvaluationStatusLabel(finalEvaluationSummary?.status) }}
                      </UBadge>
                    </div>
                    <p class="mt-2 text-toned">
                      <span class="font-medium text-highlighted">Classificação final:</span>
                      {{ finalEvaluationSummary?.final_grade ?? '—' }}
                    </p>
                    <p class="text-toned">
                      <span class="font-medium text-highlighted">Submetida em:</span>
                      {{ formatDate(finalEvaluationSummary?.company_submitted_at, true) }}
                    </p>
                  </div>

                  <UButton
                    label="Abrir avaliação final"
                    icon="i-lucide-file-pen-line"
                    @click="router.push(`/tutor/assignments/${detail.id}/evaluation`)"
                  />
                </div>
              </template>
            </UPageCard>
          </div>

          <UPageCard title="Resumo de horas e execução" icon="i-lucide-chart-column" variant="subtle">
            <template #body>
              <div class="space-y-4">
                <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-6">
                  <div
                    v-for="card in hourSummaryCards"
                    :key="card.title"
                    class="rounded-lg border border-default bg-elevated/30 px-4 py-3"
                  >
                    <div class="flex items-start gap-3">
                      <UIcon :name="card.icon" class="mt-1 size-4 text-toned" />
                      <div class="space-y-2">
                        <p class="text-sm font-medium text-toned">{{ card.title }}</p>
                        <p class="text-2xl font-semibold text-highlighted">{{ card.value }}</p>
                      </div>
                    </div>
                  </div>
                </div>

                <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
                  <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
                    <p class="font-medium text-highlighted">Dias esperados</p>
                    <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.expected_days_count ?? 0 }}</p>
                  </div>
                  <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
                    <p class="font-medium text-highlighted">Dias submetidos</p>
                    <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.submitted_expected_days_count ?? 0 }}</p>
                  </div>
                  <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
                    <p class="font-medium text-highlighted">Dias aprovados</p>
                    <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.approved_expected_days_count ?? 0 }}</p>
                  </div>
                  <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
                    <p class="font-medium text-highlighted">Dias em falta</p>
                    <p class="mt-2 text-2xl font-semibold text-highlighted">{{ dailyLogSummary?.missing_expected_days_count ?? 0 }}</p>
                  </div>
                  <div class="rounded-lg border border-default bg-elevated/30 px-4 py-3 text-sm">
                    <p class="font-medium text-highlighted">Estado do diário</p>
                    <p class="mt-2 text-lg font-semibold text-highlighted">{{ companyDailyLogStatusLabel(dailyLogSummary?.status) }}</p>
                  </div>
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard title="Contactos e visitas" icon="i-lucide-message-square-text" variant="subtle">
            <template #body>
              <div class="space-y-4">
                <UAlert v-if="followUpError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="followUpError" />
                <div v-if="followUpLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
                  A carregar registos partilhados...
                </div>
                <div v-else-if="!followUpRecords.length" class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">
                  Ainda não existem contactos ou visitas partilhados com o tutor.
                </div>
                <div v-else class="space-y-3">
                  <div v-for="item in followUpRecords" :key="item.id" class="rounded-xl border border-default px-4 py-3">
                    <div class="flex flex-wrap items-center gap-2">
                      <p class="font-medium text-highlighted">{{ formatFollowUpDate(item.contact_date) }}</p>
                      <UBadge color="neutral" variant="subtle">{{ followUpContactTypeLabel(item.contact_type) }}</UBadge>
                      <UBadge :color="followUpVisibilityColor(item.visibility)" variant="subtle">{{ followUpVisibilityLabel(item.visibility) }}</UBadge>
                    </div>
                    <p class="mt-2 text-sm text-toned">{{ item.summary }}</p>
                    <div class="mt-2 grid gap-1 text-sm text-toned md:grid-cols-2">
                      <p><span class="font-medium text-highlighted">Participantes:</span> {{ followUpParticipantLabel(item.participants) }}</p>
                      <p v-if="item.next_steps"><span class="font-medium text-highlighted">Próxima ação:</span> {{ item.next_steps }}</p>
                      <p v-if="item.follow_up_due_date"><span class="font-medium text-highlighted">Data prevista:</span> {{ item.follow_up_due_date }}</p>
                    </div>
                  </div>
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard title="Diário de estágio" icon="i-lucide-book-open-text" variant="subtle">
            <template #body>
              <div class="space-y-4">
                <div class="flex flex-wrap items-center justify-between gap-3">
                  <p class="text-sm text-toned">
                    Mostramos aqui os 10 registos mais recentes para manter a consulta rápida.
                  </p>

                  <UButton
                    label="Ver histórico completo"
                    color="neutral"
                    variant="outline"
                    @click="router.push(`/tutor/assignments/${detail.id}/history`)"
                  />
                </div>

                <div class="w-full overflow-x-auto rounded-xl border border-default">
                  <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
                    <thead class="bg-elevated/50">
                      <tr>
                        <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
                        <th class="px-4 py-3 text-left font-medium text-toned">Horas</th>
                        <th class="px-4 py-3 text-left font-medium text-toned">Atividades</th>
                        <th class="px-4 py-3 text-left font-medium text-toned">Observações</th>
                        <th class="px-4 py-3 text-left font-medium text-toned">Evidências</th>
                        <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                      <tr v-if="!dailyLogEntries.length">
                        <td colspan="6" class="px-4 py-6 text-center text-toned">Ainda não existem diário de estágio para apresentar.</td>
                      </tr>
                      <tr v-for="entry in dailyLogEntries" :key="entry.id">
                        <td class="px-4 py-3 text-toned">{{ formatDate(entry.entry_date) }}</td>
                        <td class="px-4 py-3 text-toned">{{ entry.hours ?? 0 }} h</td>
                        <td class="px-4 py-3 text-toned">{{ entry.activities_summary || '—' }}</td>
                        <td class="px-4 py-3 text-toned">{{ entry.observations_by_student || '—' }}</td>
                        <td class="px-4 py-3 text-toned">{{ entry.evidence_count ?? 0 }}</td>
                        <td class="px-4 py-3 text-toned">{{ companyDailyLogStatusLabel(entry.status) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard :title="FINAL_DAILY_LOG_MAP_TITLE" icon="i-lucide-file-text" variant="subtle">
            <template #body>
              <div class="space-y-4">
                <p class="text-sm text-toned">
                  {{ FINAL_DAILY_LOG_MAP_DESCRIPTION }}
                </p>

                <UAlert
                  v-if="finalMapError"
                  color="error"
                  variant="soft"
                  icon="i-lucide-circle-alert"
                  :title="finalMapError"
                />

                <UAlert
                  v-if="!canOpenFinalDailyLogMap"
                  color="info"
                  variant="soft"
                  icon="i-lucide-info"
                  :title="FINAL_DAILY_LOG_MAP_UNAVAILABLE_MESSAGE"
                />

                <div class="rounded-xl border border-default px-4 py-4 text-sm">
                  <p>
                    <span class="font-medium text-highlighted">Estado atual do estágio:</span>
                    {{ companyAssignmentStatusLabel(detail.assignment_status) }}
                  </p>
                </div>
              </div>
            </template>

            <template #footer>
              <UButton
                :label="FINAL_DAILY_LOG_MAP_ACTION_LABEL"
                icon="i-lucide-file-text"
                :loading="finalMapLoading"
                :disabled="!canOpenFinalDailyLogMap"
                block
                @click="openFinalDailyLogMap"
              />
            </template>
          </UPageCard>
        </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
