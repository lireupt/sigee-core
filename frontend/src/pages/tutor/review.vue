<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import {
  fetchTutorPendingDailyLogs,
  fetchTutorPendingExceptions,
  reviewTutorDailyLogEntry,
  confirmTutorDailyLogAttendance,
  reviewTutorException,
  type TutorDailyLogEntry,
  type TutorExceptionItem
} from '../../utils/tutorArea'

const auth = useAuthStore()

const dailyLogs = ref<TutorDailyLogEntry[]>([])
const exceptions = ref<TutorExceptionItem[]>([])
const loading = ref(true)
const error = ref<string | null>(null)

const feedbackByEntry = ref<Record<number, string>>({})
const decisionRunning = ref<string | null>(null)
const decisionError = ref<Record<string, string>>({})

const noteByException = ref<Record<string, string>>({})

async function refresh() {
  loading.value = true
  error.value = null
  try {
    const [logs, exs] = await Promise.all([
      fetchTutorPendingDailyLogs(auth.state.accessToken),
      fetchTutorPendingExceptions(auth.state.accessToken)
    ])
    dailyLogs.value = logs
    exceptions.value = exs
  } catch {
    error.value = 'Não foi possível carregar as pendências.'
  } finally {
    loading.value = false
  }
}

onMounted(refresh)

const totals = computed(() => ({
  daily: dailyLogs.value.length,
  exceptions: exceptions.value.length
}))

async function rejectLog(entry: TutorDailyLogEntry) {
  const key = `log-${entry.id}`
  const feedback = (feedbackByEntry.value[entry.id] || '').trim()
  if (!feedback) {
    decisionError.value = { ...decisionError.value, [key]: 'Indica o motivo da rejeição.' }
    return
  }
  decisionRunning.value = key
  decisionError.value = { ...decisionError.value, [key]: '' }
  try {
    await reviewTutorDailyLogEntry(entry.id, 'needs_changes', feedback, auth.state.accessToken)
    dailyLogs.value = dailyLogs.value.filter(e => e.id !== entry.id)
  } catch {
    decisionError.value = { ...decisionError.value, [key]: 'Falhou a rejeição.' }
  } finally {
    decisionRunning.value = null
  }
}

async function confirmAttendance(entry: TutorDailyLogEntry, attendance: 'present' | 'absent') {
  const key = `log-${entry.id}`
  const note = (feedbackByEntry.value[entry.id] || '').trim()
  if (attendance === 'absent' && !note) {
    decisionError.value = { ...decisionError.value, [key]: 'Indica o motivo/observação da ausência.' }
    return
  }
  decisionRunning.value = key
  decisionError.value = { ...decisionError.value, [key]: '' }
  try {
    await confirmTutorDailyLogAttendance(entry.id, attendance, note, auth.state.accessToken)
    dailyLogs.value = dailyLogs.value.filter(e => e.id !== entry.id)
  } catch {
    decisionError.value = { ...decisionError.value, [key]: 'Falhou a confirmação de presença.' }
  } finally {
    decisionRunning.value = null
  }
}

async function approveException(item: TutorExceptionItem) {
  const key = `exc-${item.id}`
  decisionRunning.value = key
  decisionError.value = { ...decisionError.value, [key]: '' }
  try {
    await reviewTutorException(item.id, 'approved', noteByException.value[item.id] || '', auth.state.accessToken)
    exceptions.value = exceptions.value.filter(e => e.id !== item.id)
  } catch {
    decisionError.value = { ...decisionError.value, [key]: 'Falhou a aprovação.' }
  } finally {
    decisionRunning.value = null
  }
}

async function rejectException(item: TutorExceptionItem) {
  const key = `exc-${item.id}`
  const note = (noteByException.value[item.id] || '').trim()
  if (!note) {
    decisionError.value = { ...decisionError.value, [key]: 'Indica o motivo da rejeição.' }
    return
  }
  decisionRunning.value = key
  decisionError.value = { ...decisionError.value, [key]: '' }
  try {
    await reviewTutorException(item.id, 'rejected', note, auth.state.accessToken)
    exceptions.value = exceptions.value.filter(e => e.id !== item.id)
  } catch {
    decisionError.value = { ...decisionError.value, [key]: 'Falhou a rejeição.' }
  } finally {
    decisionRunning.value = null
  }
}
</script>

<template>
  <UDashboardPanel id="tutor-review">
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
            <h1 class="text-xl font-semibold text-highlighted">Revisões pendentes</h1>
            <p class="text-sm text-toned">Valide sumários diários e justificações submetidas pelos alunos.</p>
          </div>
        </div>

      <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">A carregar revisões...</div>
      <UAlert v-else-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
      <template v-else>
        <UPageCard title="Sumários diários por rever" icon="i-lucide-book-open-text" variant="subtle">
          <template #body>
            <div class="flex items-center justify-between">
              <h2 class="text-base font-semibold text-highlighted">Sumários diários por rever</h2>
              <UBadge variant="subtle">{{ totals.daily }}</UBadge>
            </div>
          <div v-if="dailyLogs.length === 0" class="mt-4 rounded-lg border border-dashed border-default px-4 py-8 text-center text-sm text-toned">
            Sem sumários pendentes.
          </div>
          <ul v-else class="mt-4 divide-y divide-default rounded-xl border border-default px-4">
            <li v-for="entry in dailyLogs" :key="entry.id" class="py-4 space-y-3">
              <div class="flex items-start justify-between gap-3">
                <div>
                  <div class="font-medium text-highlighted">
                    {{ entry.student_name || 'Aluno' }}
                    <span class="text-muted text-sm"> · {{ entry.entry_date }} · {{ entry.hours }} h</span>
                  </div>
                  <div class="text-sm text-toned" v-if="entry.internship_title">
                    {{ entry.internship_title }}
                  </div>
                  <p class="text-sm whitespace-pre-wrap mt-1 text-toned">
                    {{ entry.activities_summary || '—' }}
                  </p>
                  <p v-if="entry.observations_by_student" class="text-sm text-muted mt-1">
                    Observações: {{ entry.observations_by_student }}
                  </p>
                </div>
              </div>
              <UTextarea
                v-model="feedbackByEntry[entry.id]"
                placeholder="Motivo da divergência/ausência (obrigatório)"
                :rows="2"
              />
              <p
                v-if="decisionError[`log-${entry.id}`]"
                class="text-sm text-red-600"
              >
                {{ decisionError[`log-${entry.id}`] }}
              </p>
              <p class="text-xs text-muted">
                O tutor confirma a presença e sinaliza divergências. A validação pedagógica do sumário é do Diretor de Curso.
              </p>
              <div class="flex flex-wrap gap-2">
                <UButton
                  size="sm"
                  color="success"
                  icon="i-lucide-user-check"
                  :loading="decisionRunning === `log-${entry.id}`"
                  @click="confirmAttendance(entry, 'present')"
                >
                  Confirmar presença
                </UButton>
                <UButton
                  size="sm"
                  color="error"
                  variant="soft"
                  icon="i-lucide-user-x"
                  :loading="decisionRunning === `log-${entry.id}`"
                  @click="confirmAttendance(entry, 'absent')"
                >
                  Reportar ausência
                </UButton>
                <UButton
                  size="sm"
                  color="warning"
                  variant="ghost"
                  icon="i-lucide-flag"
                  :loading="decisionRunning === `log-${entry.id}`"
                  @click="rejectLog(entry)"
                >
                  Sinalizar divergência
                </UButton>
              </div>
            </li>
          </ul>
          </template>
        </UPageCard>

        <UPageCard title="Justificações pendentes" icon="i-lucide-triangle-alert" variant="subtle">
          <template #body>
            <div class="flex items-center justify-between">
              <h2 class="text-base font-semibold text-highlighted">Justificações pendentes</h2>
              <UBadge variant="subtle">{{ totals.exceptions }}</UBadge>
            </div>
          <div v-if="exceptions.length === 0" class="mt-4 rounded-lg border border-dashed border-default px-4 py-8 text-center text-sm text-toned">
            Sem justificações pendentes.
          </div>
          <ul v-else class="mt-4 divide-y divide-default rounded-xl border border-default px-4">
            <li v-for="item in exceptions" :key="item.id" class="py-4 space-y-3">
              <div>
                <div class="font-medium text-highlighted">
                  {{ item.assignment?.student_name || 'Aluno' }}
                  <span class="text-muted text-sm">
                    · {{ item.expected_day?.expected_date || '—' }} ·
                    {{ item.exception_type === 'absence' ? 'Falta' : 'Dia não obrigatório' }}
                  </span>
                </div>
                <div v-if="item.assignment?.internship_title" class="text-sm">
                  {{ item.assignment.internship_title }}
                </div>
                <p v-if="item.has_attachments" class="text-xs text-muted mt-1">
                  Tem documentos anexados.
                </p>
              </div>
              <UTextarea
                v-model="noteByException[item.id]"
                placeholder="Nota da decisão (obrigatório para rejeitar)"
                :rows="2"
              />
              <p
                v-if="decisionError[`exc-${item.id}`]"
                class="text-sm text-red-600"
              >
                {{ decisionError[`exc-${item.id}`] }}
              </p>
              <div class="flex gap-2">
                <UButton
                  size="sm"
                  color="success"
                  :loading="decisionRunning === `exc-${item.id}`"
                  @click="approveException(item)"
                >
                  Aprovar
                </UButton>
                <UButton
                  size="sm"
                  color="error"
                  variant="ghost"
                  :loading="decisionRunning === `exc-${item.id}`"
                  @click="rejectException(item)"
                >
                  Rejeitar
                </UButton>
              </div>
            </li>
          </ul>
          </template>
        </UPageCard>
      </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
