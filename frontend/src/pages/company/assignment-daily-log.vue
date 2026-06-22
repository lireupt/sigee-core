<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  companyDailyLogStatusLabel,
  fetchCompanyInternshipDetail,
  fetchCompanyInternshipDailyLogEntries,
  reviewCompanyInternshipDailyLogEntry,
  confirmCompanyInternshipDailyLogAttendance,
  summarizeCompanyResponseError,
  type CompanyInternshipDetail,
  type CompanyDailyLogHistoryEntry
} from '../../utils/companyArea'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const success = ref('')
const detail = ref<CompanyInternshipDetail | null>(null)
const items = ref<CompanyDailyLogHistoryEntry[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const selectedStatus = ref('all')
const search = ref('')
const feedbackByEntry = ref<Record<string, string>>({})
const decisionRunning = ref<string | null>(null)
const decisionError = ref<Record<string, string>>({})

const assignmentId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const canValidateAttendance = computed(() => detail.value?.permissions?.can_validate_attendance === true)

const statusOptions = [
  { label: 'Todos', value: 'all' },
  { label: 'Submetidos', value: 'submitted' },
  { label: 'Aprovados', value: 'approved' },
  { label: 'Com alterações', value: 'needs_changes' },
  { label: 'Rascunhos', value: 'draft' }
]

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

function formatDate(value?: string | null, withTime = false) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return withTime ? date.toLocaleString('pt-PT') : date.toLocaleDateString('pt-PT')
}

async function loadHistory() {
  if (!auth.state.accessToken || !assignmentId.value) return

  loading.value = true
  error.value = ''
  success.value = ''

  try {
    const [assignmentDetail, response] = await Promise.all([
      fetchCompanyInternshipDetail(auth.state.accessToken, assignmentId.value),
      fetchCompanyInternshipDailyLogEntries(auth.state.accessToken, assignmentId.value, {
        page: page.value,
        page_size: pageSize.value,
        status: selectedStatus.value !== 'all' ? selectedStatus.value : undefined,
        search: search.value.trim() || undefined
      })
    ])
    detail.value = assignmentDetail
    items.value = response.items
    total.value = response.count
  } catch (caught) {
    items.value = []
    total.value = 0
    error.value = summarizeCompanyResponseError(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível carregar o histórico dos sumários.'
    )
  } finally {
    loading.value = false
  }
}

async function reviewEntry(entry: CompanyDailyLogHistoryEntry, decision: 'approved' | 'needs_changes') {
  if (!auth.state.accessToken || !assignmentId.value || !canValidateAttendance.value) return

  const key = String(entry.id)
  const feedback = (feedbackByEntry.value[key] || '').trim()
  if (decision === 'needs_changes' && !feedback) {
    decisionError.value = { ...decisionError.value, [key]: 'Indica o motivo do pedido de alterações.' }
    return
  }

  decisionRunning.value = key
  decisionError.value = { ...decisionError.value, [key]: '' }
  success.value = ''

  try {
    const updated = await reviewCompanyInternshipDailyLogEntry(auth.state.accessToken, assignmentId.value, entry.id, {
      decision,
      director_feedback: feedback
    })
    items.value = items.value.map(item => item.id === entry.id ? updated : item)
    feedbackByEntry.value = { ...feedbackByEntry.value, [key]: '' }
    success.value = 'Divergência sinalizada. O Diretor de Curso foi notificado para revisão.'
  } catch (caught) {
    decisionError.value = {
      ...decisionError.value,
      [key]: summarizeCompanyResponseError(
        typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
        'Não foi possível rever este sumário.'
      )
    }
  } finally {
    decisionRunning.value = null
  }
}

async function confirmAttendance(entry: CompanyDailyLogHistoryEntry, attendance: 'present' | 'absent') {
  if (!auth.state.accessToken || !assignmentId.value || !canValidateAttendance.value) return

  const key = String(entry.id)
  const note = (feedbackByEntry.value[key] || '').trim()
  if (attendance === 'absent' && !note) {
    decisionError.value = { ...decisionError.value, [key]: 'Indica o motivo/observação da ausência.' }
    return
  }

  decisionRunning.value = key
  decisionError.value = { ...decisionError.value, [key]: '' }
  success.value = ''

  try {
    const updated = await confirmCompanyInternshipDailyLogAttendance(auth.state.accessToken, assignmentId.value, entry.id, {
      attendance,
      note
    })
    items.value = items.value.map(item => item.id === entry.id ? updated : item)
    feedbackByEntry.value = { ...feedbackByEntry.value, [key]: '' }
    success.value = attendance === 'present'
      ? 'Presença confirmada. O Diretor de Curso mantém a validação pedagógica.'
      : 'Ausência reportada. O Diretor de Curso foi notificado.'
  } catch (caught) {
    decisionError.value = {
      ...decisionError.value,
      [key]: summarizeCompanyResponseError(
        typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
        'Não foi possível confirmar a presença.'
      )
    }
  } finally {
    decisionRunning.value = null
  }
}

watch(
  () => [page.value, pageSize.value, selectedStatus.value],
  async () => {
    await loadHistory()
  }
)

watch(
  () => [pageSize.value, selectedStatus.value],
  () => {
    page.value = 1
  }
)

onMounted(async () => {
  await loadHistory()
})
</script>

<template>
  <UDashboardPanel id="company-assignment-daily-log">
    <template #header>
      <UDashboardNavbar title="Área da empresa">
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
            <p class="text-sm text-toned">Consulta paginada dos diário de estágio associados a este estágio.</p>
          </div>

          <UButton
            label="Voltar ao estágio"
            color="neutral"
            variant="outline"
            icon="i-lucide-arrow-left"
            @click="router.push(`/company/assignments/${assignmentId}`)"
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
              <UAlert
                v-if="success"
                color="success"
                variant="soft"
                icon="i-lucide-circle-check"
                :title="success"
              />

              <div class="flex flex-wrap items-end justify-between gap-3">
                <div class="grid gap-3 md:grid-cols-2">
                  <UFormField label="Estado">
                    <USelect v-model="selectedStatus" :items="statusOptions" />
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
                      @keyup.enter="loadHistory"
                    />
                  </UFormField>
                </div>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[800px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Horas</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Atividades</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Observações</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Evidências</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Submetido</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Revisto</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Validador</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th v-if="canValidateAttendance" class="px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td :colspan="canValidateAttendance ? 10 : 9" class="px-4 py-6 text-center text-toned">A carregar histórico...</td>
                    </tr>
                    <tr v-else-if="items.length === 0">
                      <td :colspan="canValidateAttendance ? 10 : 9" class="px-4 py-6 text-center text-toned">Não existem registos que correspondam aos filtros selecionados.</td>
                    </tr>
                    <tr v-for="entry in items" :key="entry.id">
                      <td class="px-4 py-3 text-toned">{{ formatDate(entry.entry_date) }}</td>
                      <td class="px-4 py-3 text-toned">{{ entry.hours ?? 0 }} h</td>
                      <td class="px-4 py-3 text-toned">{{ entry.activities_summary || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ entry.observations_by_student || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ entry.evidence_count ?? 0 }}</td>
                      <td class="px-4 py-3 text-toned">{{ formatDate(entry.submitted_at, true) }}</td>
                      <td class="px-4 py-3 text-toned">{{ formatDate(entry.reviewed_at, true) }}</td>
                      <td class="px-4 py-3 text-toned">
                        {{ entry.reviewed_by?.full_name || '—' }}
                        <span v-if="entry.reviewed_by_role" class="block text-xs text-muted">
                          {{ entry.reviewed_by_role === 'company' ? 'Empresa' : entry.reviewed_by_role === 'company_tutor' ? 'Tutor da empresa' : entry.reviewed_by_role }}
                        </span>
                      </td>
                      <td class="px-4 py-3 text-toned">{{ companyDailyLogStatusLabel(entry.status) }}</td>
                      <td v-if="canValidateAttendance" class="px-4 py-3">
                        <div v-if="entry.status === 'submitted'" class="min-w-56 space-y-2">
                          <UTextarea
                            v-model="feedbackByEntry[String(entry.id)]"
                            placeholder="Motivo da ausência/divergência"
                            :rows="2"
                          />
                          <p v-if="decisionError[String(entry.id)]" class="text-xs text-red-600">
                            {{ decisionError[String(entry.id)] }}
                          </p>
                          <p class="text-xs text-muted">
                            A empresa confirma a presença e sinaliza divergências. A validação pedagógica do sumário é do Diretor de Curso.
                          </p>
                          <div class="flex flex-wrap gap-2">
                            <UButton
                              size="xs"
                              color="success"
                              icon="i-lucide-user-check"
                              :loading="decisionRunning === String(entry.id)"
                              @click="confirmAttendance(entry, 'present')"
                            >
                              Confirmar presença
                            </UButton>
                            <UButton
                              size="xs"
                              color="error"
                              variant="soft"
                              icon="i-lucide-user-x"
                              :loading="decisionRunning === String(entry.id)"
                              @click="confirmAttendance(entry, 'absent')"
                            >
                              Reportar ausência
                            </UButton>
                            <UButton
                              size="xs"
                              color="warning"
                              variant="ghost"
                              icon="i-lucide-flag"
                              :loading="decisionRunning === String(entry.id)"
                              @click="reviewEntry(entry, 'needs_changes')"
                            >
                              Sinalizar divergência
                            </UButton>
                          </div>
                        </div>
                        <span v-else class="text-sm text-muted">
                          {{ entry.attendance_status === 'present' ? 'Presença confirmada' : entry.attendance_status === 'absent' ? 'Ausência reportada' : '—' }}
                        </span>
                      </td>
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
