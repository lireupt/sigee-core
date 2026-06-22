<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import DailyLogForm, { type DailyLogEntryFormState } from '../../components/daily-log/DailyLogForm.vue'
import {
  canEditStudentDailyLogEntry,
  canSubmitStudentExpectedDayException,
  createStudentDailyLogEntry,
  deleteStudentDailyLogEvidence,
  fetchStudentAssignmentCompletionChecklist,
  fetchStudentDailyLog,
  fetchStudentDailyLogEvidences,
  formatStudentDate,
  formatStudentDateTime,
  normalizeStudentExpectedDayExceptionFieldErrors,
  studentExpectedDayActionLabel,
  studentExpectedDayExceptionReasonLabel,
  studentExpectedDayExceptionStatusColor,
  studentExpectedDayExceptionStatusLabel,
  studentExpectedDayExceptionTypeLabel,
  studentDailyLogSourceTypeLabel,
  studentExpectedDayHasBlockingException,
  studentExpectedDayStatusColor,
  studentExpectedDayStatusLabel,
  studentDailyLogStatusColor,
  studentDailyLogStatusLabel,
  studentAssignmentStatusLabel,
  normalizeStudentDailyLogFieldErrors,
  summarizeStudentExpectedDayExceptionError,
  summarizeStudentDailyLogError,
  uploadStudentExpectedDayExceptionAttachment,
  uploadStudentDailyLogEvidence,
  upsertStudentExpectedDayException,
  updateStudentDailyLogEntry,
  type StudentAssignmentCompletionChecklist,
  type StudentAssignmentCompletionChecklistItem,
  type DailyLogEvidence,
  type StudentDailyLog,
  type StudentDailyLogEntry,
  type StudentExpectedDayException,
  type StudentExpectedLogDay
} from '../../utils/student'

type AlertColor = 'warning' | 'error'
type ExceptionType = 'absence' | 'non_required'
type ExceptionReason = 'medical' | 'personal' | 'family' | 'company' | 'school' | 'other'
type ExceptionFormState = {
  exception_type: ExceptionType
  reason_code: ExceptionReason
  student_note: string
  requires_compensation: boolean
  compensation_date: string
}

const auth = useAuthStore()
const { confirmAction } = useSystemDialog()
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const checklistLoading = ref(false)
const checklistError = ref('')
const completionChecklist = ref<StudentAssignmentCompletionChecklist | null>(null)
const modalError = ref('')
const modalFieldErrors = ref<Record<string, string>>({})
const evidenceError = ref('')
const evidenceLoading = ref(false)
const evidenceUploading = ref(false)
const evidences = ref<DailyLogEvidence[]>([])
const dailyLog = ref<StudentDailyLog | null>(null)
const selectedTab = ref<'today' | 'pending' | 'history' | 'manual'>('today')
const entryModalOpen = ref(false)
const selectedEntry = ref<StudentDailyLogEntry | null>(null)
const modalMode = ref<'new' | 'edit' | 'view'>('new')
const guidedExpectedDay = ref<StudentExpectedLogDay | null>(null)
const exceptionModalOpen = ref(false)
const exceptionSaving = ref(false)
const exceptionUploading = ref(false)
const exceptionModalError = ref('')
const exceptionFieldErrors = ref<Record<string, string>>({})
const selectedExceptionDay = ref<StudentExpectedLogDay | null>(null)
const selectedExceptionFile = ref<File | null>(null)
const exceptionForm = ref<ExceptionFormState>({
  exception_type: 'absence',
  reason_code: 'medical',
  student_note: '',
  requires_compensation: false,
  compensation_date: ''
})

const selectedEntryFeedback = computed(() => {
  const entry = selectedEntry.value
  if (!entry || !entry.director_feedback) return ''
  return entry.director_feedback.trim()
})

const missingAlert = computed(() => {
  const count = dailyLog.value?.missing_expected_days_count || 0
  if (count <= 0) return null
  return {
    title: count === 1
      ? 'Tem 1 sumário diário de estágio em falta.'
      : `Tem ${count} sumários diários de estágio em falta.`,
    color: (dailyLog.value?.escalation_threshold_reached ? 'error' : 'warning') as AlertColor,
    icon: dailyLog.value?.escalation_threshold_reached ? 'i-lucide-circle-alert' : 'i-lucide-triangle-alert',
    description: dailyLog.value?.escalation_threshold_reached
      ? 'A situação exige atenção imediata para regularizar os registos em atraso.'
      : 'Regularize os dias em falta para manter o diário de estágio atualizado.'
  }
})

const planningAlert = computed(() => {
  const readiness = dailyLog.value?.assignment?.internship?.planning_readiness
  if (!readiness || readiness.final_planning_complete !== false) return null
  return {
    title: 'Falta fechar o planeamento final antes de iniciar a fase de acompanhamento do diário.',
    description: 'O estágio já tem estágio aceite, mas o planeamento final ainda não ficou validado pela direção de curso.'
  }
})
const isCompletedAssignment = computed(() => ['completed', 'closed_early'].includes(String(dailyLog.value?.assignment?.status || '').trim().toLowerCase()))
const isArchivedAssignment = computed(() => dailyLog.value?.assignment?.archived_at !== null && dailyLog.value?.assignment?.archived_at !== undefined)
const isReadOnlyAssignment = computed(() => isCompletedAssignment.value || isArchivedAssignment.value)
const studentChecklistItems = computed(() => {
  const desired = [
    { key: 'daily_logs', label: 'Sumários' },
    { key: 'exceptions', label: 'Faltas e justificações' },
    { key: 'documents', label: 'Documentos' },
    { key: 'assignment_state', label: 'Estado geral' }
  ]
  const source = completionChecklist.value?.items || []
  return desired
    .map((definition) => {
      const match = source.find(item => item.key === definition.key)
      return match ? { ...match, label: definition.label } : null
    })
    .filter((item): item is StudentAssignmentCompletionChecklistItem => item !== null)
})

const modalTitle = computed(() => {
  if (modalMode.value === 'new' && guidedExpectedDay.value) return 'Preencher registo diário'
  if (modalMode.value === 'new') return 'Registo extraordinário'
  if (modalMode.value === 'edit' && guidedExpectedDay.value) return 'Corrigir registo diário'
  if (modalMode.value === 'edit') return 'Editar registo diário'
  return 'Ver registo diário'
})

const exceptionTypeOptions = [
  { label: 'Comunicar ausência', value: 'absence' },
  { label: 'Comunicar folga/dispensa', value: 'non_required' }
]

const filteredExceptionReasonOptions = computed(() => {
  if (exceptionForm.value.exception_type === 'non_required') {
    return [
      { label: 'Feriado', value: 'school' },
      { label: 'Pausa ou encerramento', value: 'company' },
      { label: 'Outro motivo', value: 'other' }
    ]
  }

  return [
    { label: 'Motivo médico', value: 'medical' },
    { label: 'Motivo pessoal', value: 'personal' },
    { label: 'Motivo familiar', value: 'family' },
    { label: 'Outro motivo', value: 'other' }
  ]
})

const exceptionAllowsAttachment = computed(() => exceptionForm.value.exception_type !== 'non_required')

const selectedException = computed<StudentExpectedDayException | null>(() => selectedExceptionDay.value?.exception || null)

const exceptionModalTitle = computed(() => {
  const day = selectedExceptionDay.value
  const exception = day?.exception
  if (exception?.status === 'rejected') return 'Reenviar justificação'
  if (exception?.status === 'pending') return 'Editar justificação'
  return exceptionForm.value.exception_type === 'non_required' ? 'Comunicar folga/dispensa' : 'Comunicar ausência'
})

const exceptionModalDescription = computed(() => {
  const day = selectedExceptionDay.value
  if (!day) return 'Indique a justificação relativa a este dia esperado.'
  return `Justificação relativa a ${formatStudentDate(day.expected_date)}.`
})

const selectedEntryForm = computed(() => {
  if (!selectedEntry.value && guidedExpectedDay.value) {
    return {
      entry_date: guidedExpectedDay.value.expected_date,
      hours: guidedExpectedDay.value.expected_hours,
      source_type: guidedExpectedDay.value.source_type === 'compensation' ? 'compensation' : 'planned',
      extraordinary_reason: '',
      activities_summary: '',
      observations_by_student: '',
      status: 'draft'
    } satisfies Partial<DailyLogEntryFormState>
  }
  if (!selectedEntry.value) {
    return {
      entry_date: '',
      hours: null,
      source_type: 'extraordinary',
      extraordinary_reason: '',
      activities_summary: '',
      observations_by_student: '',
      status: 'draft'
    } satisfies Partial<DailyLogEntryFormState>
  }
  return {
    entry_date: selectedEntry.value.entry_date,
    hours: selectedEntry.value.hours,
    source_type: selectedEntry.value.source_type === 'extraordinary' ? 'extraordinary' : selectedEntry.value.source_type === 'compensation' ? 'compensation' : 'planned',
    extraordinary_reason: selectedEntry.value.extraordinary_reason || '',
    activities_summary: selectedEntry.value.activities_summary,
    observations_by_student: selectedEntry.value.observations_by_student || '',
    status: selectedEntry.value.status === 'submitted' ? 'submitted' : 'draft'
  } satisfies Partial<DailyLogEntryFormState>
})

function truncateSummary(value?: string) {
  if (!value) return '—'
  return value.length > 90 ? `${value.slice(0, 87)}...` : value
}

function exceptionReasonDisplayLabel(reasonCode?: string | null, exceptionType?: ExceptionType | string | null) {
  const normalizedReason = String(reasonCode || '').trim().toLowerCase()
  const normalizedType = String(exceptionType || '').trim().toLowerCase()

  if (normalizedType === 'non_required') {
    if (normalizedReason === 'school') return 'Feriado'
    if (normalizedReason === 'company') return 'Pausa ou encerramento'
    if (normalizedReason === 'other') return 'Outro motivo'
  }

  return studentExpectedDayExceptionReasonLabel(reasonCode)
}

function reminderLabel(value?: string | null) {
  if (!value) return 'Sem lembretes registados.'
  return `Último lembrete enviado em ${formatStudentDateTime(value)}`
}

function studentChecklistStatusLabel(item: StudentAssignmentCompletionChecklistItem) {
  if (item.blocking) return 'Em falta'
  if (String(item.status || '').toLowerCase() === 'ok') return 'Completo'
  return 'Atenção'
}

function studentChecklistStatusColor(item: StudentAssignmentCompletionChecklistItem) {
  if (item.blocking) return 'error'
  if (String(item.status || '').toLowerCase() === 'ok') return 'success'
  return 'warning'
}

const expectedDaysRows = computed(() => {
  const rows = dailyLog.value?.expected_days || []
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return rows
    .filter((item) => {
      const date = new Date(item.expected_date)
      date.setHours(0, 0, 0, 0)
      return date.getTime() <= today.getTime()
    })
})

function isCompletedExpectedDay(day: StudentExpectedLogDay) {
  const state = String(day.entry_status || day.status || '').toLowerCase()
  return ['approved', 'submitted'].includes(state)
}

const overdueExpectedDays = computed(() => {
  return expectedDaysRows.value.filter(day => !day.is_today && !isCompletedExpectedDay(day))
})

const todayExpectedDays = computed(() => {
  return expectedDaysRows.value.filter(day => day.is_today)
})

const todayPrimaryDay = computed(() => todayExpectedDays.value[0] || null)

const completedExpectedDays = computed(() => {
  return expectedDaysRows.value.filter(day => !day.is_today && isCompletedExpectedDay(day))
})

const manualEntries = computed(() => {
  const entries = dailyLog.value?.entries || []
  const expectedEntryIds = new Set(
    (dailyLog.value?.expected_days || [])
      .map(item => item.entry_id)
      .filter((value): value is number | string => value !== null && value !== undefined)
      .map(value => String(value))
  )
  return entries.filter(entry => !expectedEntryIds.has(String(entry.id)))
})

const tabItems = computed(() => [
  {
    label: todayExpectedDays.value.length > 0 ? `Hoje (${todayExpectedDays.value.length})` : 'Hoje',
    value: 'today',
    icon: 'i-lucide-calendar-days'
  },
  {
    label: overdueExpectedDays.value.length > 0 ? `Pendentes (${overdueExpectedDays.value.length})` : 'Pendentes',
    value: 'pending',
    icon: 'i-lucide-triangle-alert'
  },
  {
    label: 'Histórico',
    value: 'history',
    icon: 'i-lucide-history'
  },
  {
    label: 'Extras',
    value: 'manual',
    icon: 'i-lucide-square-pen'
  }
])

function resolvePreferredTab() {
  if (todayExpectedDays.value.length > 0) return 'today'
  if (overdueExpectedDays.value.length > 0) return 'pending'
  if (manualEntries.value.length > 0) return 'manual'
  return 'history'
}

const actionSummaryCards = computed(() => [
  {
    label: 'Hoje',
    value: String(todayExpectedDays.value.length),
    description: todayExpectedDays.value.length > 0 ? 'registo esperado' : 'sem registo esperado',
    icon: 'i-lucide-calendar-days',
    color: todayExpectedDays.value.length > 0 ? 'primary' : 'neutral'
  },
  {
    label: 'Ações pendentes',
    value: String(overdueExpectedDays.value.length),
    description: overdueExpectedDays.value.length > 0 ? 'dias por regularizar' : 'nada em atraso',
    icon: 'i-lucide-triangle-alert',
    color: overdueExpectedDays.value.length > 0 ? 'error' : 'success'
  },
  {
    label: 'Estado',
    value: studentAssignmentStatusLabel(dailyLog.value?.assignment?.status),
    description: dailyLog.value?.assignment?.company_name || 'Estágio',
    icon: 'i-lucide-briefcase-business',
    color: isReadOnlyAssignment.value ? 'neutral' : 'primary'
  }
])

function resolveEntryForExpectedDay(day: StudentExpectedLogDay) {
  if (!day.entry_id) return null
  return (dailyLog.value?.entries || []).find(entry => String(entry.id) === String(day.entry_id)) || null
}

function resolveExpectedDayById(dayId?: number | string | null) {
  if (!dayId) return null
  return (dailyLog.value?.expected_days || []).find(day => String(day.id) === String(dayId)) || null
}

function expectedDayAllowsDailyLog(day: StudentExpectedLogDay) {
  if (isReadOnlyAssignment.value) {
    return Boolean(resolveEntryForExpectedDay(day))
  }
  return !studentExpectedDayHasBlockingException(day)
}

function expectedDayShowsExceptionActions(day: StudentExpectedLogDay) {
  if (isReadOnlyAssignment.value) return false
  return canSubmitStudentExpectedDayException(day)
}

function exceptionSummaryTone(day: StudentExpectedLogDay) {
  const status = String(day.exception?.status || '').trim().toLowerCase()
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'error'
  if (status === 'pending') return 'warning'
  return 'neutral'
}

function expectedDayDailyLogActionLabel(day: StudentExpectedLogDay) {
  if (isReadOnlyAssignment.value) {
    return resolveEntryForExpectedDay(day) ? 'Ver registo' : 'Fechado'
  }
  if (!expectedDayAllowsDailyLog(day)) return 'Registo indisponível'
  return studentExpectedDayActionLabel({
    status: day.status,
    entryStatus: day.entry_status,
    hasEntry: day.has_entry
  })
}

function openManualEntryModal() {
  if (isReadOnlyAssignment.value) return
  selectedEntry.value = null
  guidedExpectedDay.value = null
  modalMode.value = 'new'
  modalError.value = ''
  modalFieldErrors.value = {}
  evidenceError.value = ''
  evidences.value = []
  entryModalOpen.value = true
}

function openExceptionModal(day: StudentExpectedLogDay, exceptionType?: ExceptionType) {
  if (isReadOnlyAssignment.value) return
  selectedExceptionDay.value = day
  selectedExceptionFile.value = null
  exceptionModalError.value = ''
  exceptionFieldErrors.value = {}

  const currentException = day.exception
  exceptionForm.value = {
    exception_type: (exceptionType || currentException?.exception_type || 'absence') as ExceptionType,
    reason_code: (currentException?.reason_code || 'medical') as ExceptionReason,
    student_note: currentException?.student_note || '',
    requires_compensation: Boolean(currentException?.requires_compensation),
    compensation_date: currentException?.compensation_date || ''
  }

  exceptionModalOpen.value = true
}

function normalizeExceptionReasonForType() {
  const allowed = new Set(filteredExceptionReasonOptions.value.map(option => option.value))
  if (!allowed.has(exceptionForm.value.reason_code)) {
    exceptionForm.value.reason_code = filteredExceptionReasonOptions.value[0]?.value as ExceptionReason
  }
}

async function openViewEntryModal(entry: StudentDailyLogEntry) {
  selectedEntry.value = entry
  guidedExpectedDay.value = null
  modalMode.value = 'view'
  modalError.value = ''
  modalFieldErrors.value = {}
  evidenceError.value = ''
  entryModalOpen.value = true
  await loadEntryEvidences(entry.id)
}

async function openEditEntryModal(entry: StudentDailyLogEntry) {
  if (isReadOnlyAssignment.value) {
    await openViewEntryModal(entry)
    return
  }
  selectedEntry.value = entry
  guidedExpectedDay.value = null
  modalMode.value = 'edit'
  modalError.value = ''
  modalFieldErrors.value = {}
  evidenceError.value = ''
  entryModalOpen.value = true
  await loadEntryEvidences(entry.id)
}

async function openExpectedDayFlow(day: StudentExpectedLogDay) {
  if (isReadOnlyAssignment.value) {
    const linkedEntry = resolveEntryForExpectedDay(day)
    if (linkedEntry) {
      await openViewEntryModal(linkedEntry)
      guidedExpectedDay.value = day
    }
    return
  }

  if (!expectedDayAllowsDailyLog(day)) {
    return
  }

  const linkedEntry = resolveEntryForExpectedDay(day)
  guidedExpectedDay.value = day

  if (!linkedEntry) {
    selectedEntry.value = null
    modalMode.value = 'new'
    modalError.value = ''
    modalFieldErrors.value = {}
    evidenceError.value = ''
    evidences.value = []
    entryModalOpen.value = true
    return
  }

  if (canEditStudentDailyLogEntry(linkedEntry.status)) {
    await openEditEntryModal(linkedEntry)
    guidedExpectedDay.value = day
    return
  }

  await openViewEntryModal(linkedEntry)
  guidedExpectedDay.value = day
}

function expectedDayRowTone(day: StudentExpectedLogDay) {
  const state = String(day.entry_status || day.status || '').toLowerCase()
  if (state === 'missing' || state === 'needs_changes') return 'bg-error/5'
  if (state === 'pending') return day.is_today ? 'bg-warning/5' : 'bg-warning/3'
  if (state === 'approved') return 'bg-success/5'
  return ''
}

async function loadEntryEvidences(entryId?: number | string | null) {
  if (!auth.state.accessToken || !entryId) {
    evidences.value = []
    return
  }

  evidenceLoading.value = true
  evidenceError.value = ''

  try {
    evidences.value = await fetchStudentDailyLogEvidences(auth.state.accessToken, entryId)
  } catch (caught) {
    evidences.value = []
    evidenceError.value = summarizeStudentDailyLogError(caught, 'Não foi possível carregar as evidências.')
  } finally {
    evidenceLoading.value = false
  }
}

async function loadDailyLog() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    dailyLog.value = await fetchStudentDailyLog(auth.state.accessToken)
    if (selectedExceptionDay.value?.id) {
      selectedExceptionDay.value = resolveExpectedDayById(selectedExceptionDay.value.id)
    }
    if (guidedExpectedDay.value?.id) {
      guidedExpectedDay.value = resolveExpectedDayById(guidedExpectedDay.value.id)
    }
    selectedTab.value = resolvePreferredTab()
    await loadCompletionChecklist()
  } catch (caught) {
    dailyLog.value = null
    completionChecklist.value = null
    error.value = summarizeStudentDailyLogError(caught, 'Não foi possível carregar o diário de estágio.')
  } finally {
    loading.value = false
  }
}

async function loadCompletionChecklist() {
  const assignmentId = dailyLog.value?.assignment?.id
  if (!auth.state.accessToken || !assignmentId) {
    completionChecklist.value = null
    return
  }

  checklistLoading.value = true
  checklistError.value = ''

  try {
    completionChecklist.value = await fetchStudentAssignmentCompletionChecklist(auth.state.accessToken, assignmentId)
  } catch (caught) {
    completionChecklist.value = null
    checklistError.value = summarizeStudentDailyLogError(caught, 'Não foi possível carregar o estado do estágio.')
  } finally {
    checklistLoading.value = false
  }
}

async function persistEntry(payload: DailyLogEntryFormState, status: 'draft' | 'submitted') {
  if (!auth.state.accessToken) return
  if (isReadOnlyAssignment.value) {
    modalError.value = isArchivedAssignment.value
      ? 'O diário está em modo de consulta porque o estágio foi arquivado.'
      : 'O diário está em modo de consulta porque o estágio foi concluído.'
    return
  }

  saving.value = true
  modalError.value = ''
  modalFieldErrors.value = {}
  success.value = ''

  try {
    let persistedEntry: StudentDailyLogEntry
    if (modalMode.value === 'edit' && selectedEntry.value?.id) {
      persistedEntry = await updateStudentDailyLogEntry(auth.state.accessToken, selectedEntry.value.id, {
        ...payload,
        status
      })
    } else {
      persistedEntry = await createStudentDailyLogEntry(auth.state.accessToken, {
        ...payload,
        status
      })
    }

    selectedEntry.value = persistedEntry
    modalMode.value = status === 'submitted' ? 'view' : 'edit'

    await loadDailyLog()
    await loadEntryEvidences(persistedEntry.id)

    success.value = status === 'submitted'
      ? 'Registo submetido com sucesso.'
      : 'Rascunho guardado com sucesso. Pode continuar a editar e anexar ficheiros.'

    if (status === 'submitted') {
      entryModalOpen.value = false
      guidedExpectedDay.value = null
    }
  } catch (caught) {
    modalFieldErrors.value = {}
    if (typeof caught === 'object' && caught && 'data' in caught) {
      modalFieldErrors.value = normalizeStudentDailyLogFieldErrors((caught as { data?: unknown }).data)
    }
    modalError.value = summarizeStudentDailyLogError(caught, 'Não foi possível guardar o registo.')
  } finally {
    saving.value = false
  }
}

async function uploadEvidence(payload: { file: File, caption?: string, draftState?: DailyLogEntryFormState }) {
  if (!auth.state.accessToken) return
  if (isReadOnlyAssignment.value) {
    evidenceError.value = isArchivedAssignment.value
      ? 'As evidências estão em modo de consulta porque o estágio foi arquivado.'
      : 'As evidências estão em modo de consulta porque o estágio foi concluído.'
    return
  }

  evidenceUploading.value = true
  evidenceError.value = ''

  try {
    let entryId = selectedEntry.value?.id || null

    if (!entryId && payload.draftState) {
      const createdEntry = await createStudentDailyLogEntry(auth.state.accessToken, payload.draftState)
      selectedEntry.value = createdEntry
      modalMode.value = 'edit'
      await loadDailyLog()
      entryId = createdEntry.id
      success.value = 'Rascunho guardado automaticamente para anexar ficheiros.'
    }

    if (!entryId) {
      evidenceError.value = 'Não foi possível determinar o registo para anexar o ficheiro.'
      return
    }

    await uploadStudentDailyLogEvidence(auth.state.accessToken, entryId, payload)
    await loadEntryEvidences(entryId)
    await loadDailyLog()
    success.value = 'Ficheiro anexado com sucesso.'
  } catch (caught) {
    evidenceError.value = summarizeStudentDailyLogError(caught, 'Não foi possível anexar o ficheiro.')
  } finally {
    evidenceUploading.value = false
  }
}

async function removeEvidence(evidenceId: number | string) {
  if (!auth.state.accessToken || !selectedEntry.value?.id) return
  if (isReadOnlyAssignment.value) {
    evidenceError.value = isArchivedAssignment.value
      ? 'As evidências estão em modo de consulta porque o estágio foi arquivado.'
      : 'As evidências estão em modo de consulta porque o estágio foi concluído.'
    return
  }
  const confirmed = await confirmAction({
    title: 'Remover este ficheiro?',
    description: 'Esta ação é irreversível. O ficheiro deixará de estar associado ao registo.',
    confirmLabel: 'Remover ficheiro',
    color: 'error',
    icon: 'i-lucide-trash'
  })
  if (!confirmed) return

  evidenceUploading.value = true
  evidenceError.value = ''

  try {
    await deleteStudentDailyLogEvidence(auth.state.accessToken, evidenceId)
    await loadEntryEvidences(selectedEntry.value.id)
    success.value = 'Ficheiro removido com sucesso.'
  } catch (caught) {
    evidenceError.value = summarizeStudentDailyLogError(caught, 'Não foi possível remover o ficheiro.')
  } finally {
    evidenceUploading.value = false
  }
}

async function submitExpectedDayException() {
  if (!auth.state.accessToken || !selectedExceptionDay.value) return
  if (isReadOnlyAssignment.value) {
    exceptionModalError.value = isArchivedAssignment.value
      ? 'As justificações estão em modo de consulta porque o estágio foi arquivado.'
      : 'As justificações estão em modo de consulta porque o estágio foi concluído.'
    return
  }

  exceptionSaving.value = true
  exceptionModalError.value = ''
  exceptionFieldErrors.value = {}
  success.value = ''

  try {
    await upsertStudentExpectedDayException(auth.state.accessToken, selectedExceptionDay.value.id, {
      exception_type: exceptionForm.value.exception_type,
      reason_code: exceptionForm.value.reason_code,
      student_note: exceptionForm.value.student_note.trim(),
      requires_compensation: exceptionForm.value.requires_compensation,
      compensation_date: exceptionForm.value.requires_compensation ? exceptionForm.value.compensation_date || null : null
    })

    if (exceptionAllowsAttachment.value && selectedExceptionFile.value) {
      exceptionUploading.value = true
      await uploadStudentExpectedDayExceptionAttachment(auth.state.accessToken, selectedExceptionDay.value.id, {
        file: selectedExceptionFile.value
      })
    }

    await loadDailyLog()
    success.value = selectedExceptionFile.value
      ? 'Justificação guardada e ficheiro anexado com sucesso.'
      : 'Justificação guardada com sucesso.'
    selectedExceptionFile.value = null
    exceptionModalOpen.value = false
  } catch (caught) {
    exceptionFieldErrors.value = {}
    if (typeof caught === 'object' && caught && 'data' in caught) {
      exceptionFieldErrors.value = normalizeStudentExpectedDayExceptionFieldErrors((caught as { data?: unknown }).data)
    }
    exceptionModalError.value = summarizeStudentExpectedDayExceptionError(caught, 'Não foi possível guardar a justificação.')
  } finally {
    exceptionSaving.value = false
    exceptionUploading.value = false
  }
}

function onExceptionFileSelected(event: Event) {
  const input = event.target as HTMLInputElement | null
  selectedExceptionFile.value = input?.files?.[0] || null
}

watch(() => exceptionForm.value.exception_type, () => {
  normalizeExceptionReasonForType()
  if (!exceptionAllowsAttachment.value) {
    selectedExceptionFile.value = null
  }
  if (exceptionForm.value.exception_type !== 'non_required') {
    exceptionForm.value.requires_compensation = false
    exceptionForm.value.compensation_date = ''
  }
})

onMounted(async () => {
  await loadDailyLog()
})
</script>

<template>
  <UDashboardPanel id="student-daily-log">
    <template #header>
      <UDashboardNavbar title="Área do aluno">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Diário de Estágio"
          description="Registe o trabalho diário realizado no estágio e acompanhe o progresso das horas submetidas e aprovadas."
          icon="i-lucide-file-text"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="!isReadOnlyAssignment"
                color="info"
                variant="soft"
                icon="i-lucide-info"
                title="Este diário acompanha a proposta aceite enviada pelo diretor."
                description="Pode guardar registos em rascunho ou submetê-los para revisão."
              />

              <UAlert
                v-if="isArchivedAssignment"
                color="neutral"
                variant="soft"
                icon="i-lucide-archive"
                title="Este estágio encontra-se arquivado."
                description="O diário permanece disponível apenas para consulta."
              />

              <UAlert
                v-else-if="isCompletedAssignment"
                color="success"
                variant="soft"
                icon="i-lucide-lock"
                title="Diário em modo de consulta"
                description="O estágio está concluído. Os registos, justificações e evidências ficam disponíveis apenas para consulta."
              />

              <UAlert
                v-if="missingAlert"
                :color="missingAlert.color"
                variant="soft"
                :icon="missingAlert.icon"
                :title="missingAlert.title"
                :description="missingAlert.description"
              />

              <UAlert
                v-if="planningAlert"
                color="warning"
                variant="soft"
                icon="i-lucide-calendar-range"
                :title="planningAlert.title"
                :description="planningAlert.description"
              />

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
                A carregar diário de estágio...
              </div>

              <template v-else-if="dailyLog">
                <section class="rounded-xl border border-primary/20 bg-primary/5 px-4 py-4">
                  <div class="space-y-4">
                    <div class="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                      <div class="min-w-0">
                        <p class="text-sm font-medium text-primary">Hoje</p>
                        <h2 class="mt-1 text-xl font-semibold text-highlighted">
                          {{ todayPrimaryDay ? 'Registo diário esperado' : 'Sem registo esperado para hoje' }}
                        </h2>
                        <p class="mt-1 text-sm text-toned">
                          {{ todayPrimaryDay ? `${formatStudentDate(todayPrimaryDay.expected_date)} · ${todayPrimaryDay.expected_hours} h previstas` : 'Se trabalhou fora do planeamento, use um registo extraordinário.' }}
                        </p>
                      </div>

                      <div class="flex flex-wrap gap-2">
                        <UButton
                          v-if="todayPrimaryDay"
                          :label="expectedDayDailyLogActionLabel(todayPrimaryDay)"
                          icon="i-lucide-square-pen"
                          :disabled="!expectedDayAllowsDailyLog(todayPrimaryDay)"
                          @click="openExpectedDayFlow(todayPrimaryDay)"
                        />
                        <UButton
                          v-else
                          label="Registo extraordinário"
                          icon="i-lucide-square-pen"
                          color="neutral"
                          variant="outline"
                          :disabled="isReadOnlyAssignment"
                          @click="openManualEntryModal"
                        />
                        <UButton
                          to="/student/daily-summary-report"
                          label="Mapa final"
                          icon="i-lucide-file-text"
                          color="neutral"
                          variant="outline"
                        />
                      </div>
                    </div>

                    <div class="grid gap-3 md:grid-cols-3">
                      <div
                        v-for="card in actionSummaryCards"
                        :key="card.label"
                        class="rounded-lg border border-default bg-default/60 px-3 py-3"
                      >
                        <div class="flex items-start justify-between gap-3">
                          <div class="min-w-0">
                            <p class="text-xs font-medium uppercase text-toned">{{ card.label }}</p>
                            <p class="mt-1 text-lg font-semibold text-highlighted">{{ card.value }}</p>
                            <p class="text-xs text-toned">{{ card.description }}</p>
                          </div>
                          <UIcon :name="card.icon" class="mt-0.5 size-5 shrink-0 text-primary" />
                        </div>
                      </div>
                    </div>
                  </div>
                </section>

                <UAlert
                  color="info"
                  variant="soft"
                  icon="i-lucide-list-todo"
                  title="O que precisa de fazer agora"
                  :description="todayExpectedDays.length > 0 ? 'Comece pelo registo de hoje. Os dias em atraso e o histórico ficam abaixo.' : 'Não há registo esperado hoje. Consulte pendências ou crie um registo extraordinário se necessário.'"
                />

                <details class="rounded-xl border border-default px-4 py-3">
                  <summary class="cursor-pointer text-sm font-medium text-highlighted">
                    Estado avançado do estágio
                  </summary>
                  <div class="mt-4 space-y-4">
                    <UAlert
                      v-if="checklistError"
                      color="warning"
                      variant="soft"
                      icon="i-lucide-triangle-alert"
                      :title="checklistError"
                    />

                    <div v-if="checklistLoading" class="rounded-lg border border-default px-3 py-4 text-sm text-toned">
                      A carregar estado do estágio...
                    </div>

                    <div v-else-if="studentChecklistItems.length === 0" class="rounded-lg border border-dashed border-default px-3 py-4 text-sm text-toned">
                      Ainda não foi possível apresentar o estado do estágio.
                    </div>

                    <div v-else class="grid gap-3 md:grid-cols-2">
                      <div
                        v-for="item in studentChecklistItems"
                        :key="item.key"
                        class="flex items-center justify-between gap-3 rounded-lg border border-default px-3 py-3"
                      >
                        <span class="text-sm font-medium text-highlighted">{{ item.label }}</span>
                        <UBadge :color="studentChecklistStatusColor(item)" variant="subtle">
                          {{ studentChecklistStatusLabel(item) }}
                        </UBadge>
                      </div>
                    </div>
                  </div>
                </details>

                <div class="overflow-x-auto">
                  <UTabs
                    v-model="selectedTab"
                    :items="tabItems"
                    :content="false"
                    class="min-w-max"
                  />
                </div>

                <UPageCard
                  v-if="selectedTab === 'pending'"
                  title="Pendentes"
                  description="Dias vencidos que ainda precisam de registo ou correção."
                  icon="i-lucide-triangle-alert"
                  :variant="overdueExpectedDays.length > 0 ? 'soft' : 'outline'"
                >
                  <template #body>
                    <div v-if="overdueExpectedDays.length > 0" class="w-full overflow-x-auto rounded-xl border border-default">
                      <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
                        <thead class="bg-elevated/50">
                          <tr>
                            <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Horas</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Registo</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Justificação</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Ação</th>
                          </tr>
                        </thead>
                        <tbody class="divide-y divide-default">
                          <tr
                            v-for="day in overdueExpectedDays"
                            :key="day.id"
                            :class="expectedDayRowTone(day)"
                          >
                            <td class="px-4 py-3 text-toned">{{ formatStudentDate(day.expected_date) }}</td>
                            <td class="px-4 py-3 text-toned">{{ day.expected_hours }} h</td>
                            <td class="px-4 py-3">
                              <UBadge :color="studentExpectedDayStatusColor(day.status, day.entry_status)" variant="subtle">
                                {{ studentExpectedDayStatusLabel(day.status, day.entry_status) }}
                              </UBadge>
                            </td>
                            <td class="px-4 py-3 text-toned">{{ day.has_entry ? studentDailyLogStatusLabel(day.entry_status) : 'Sem registo' }}</td>
                            <td class="px-4 py-3">
                              <div v-if="day.exception" class="space-y-2">
                                <UBadge :color="exceptionSummaryTone(day)" variant="soft">
                                  {{ studentExpectedDayExceptionStatusLabel(day.exception.status, day.exception.exception_type) }}
                                </UBadge>
                                <div class="text-xs text-toned">
                                  <p>{{ studentExpectedDayExceptionTypeLabel(day.exception.exception_type) }}</p>
                                  <p>{{ exceptionReasonDisplayLabel(day.exception.reason_code, day.exception.exception_type) }}</p>
                                  <p>{{ day.exception.has_attachments ? 'Com anexo' : 'Sem anexos' }}</p>
                                </div>
                              </div>
                              <span v-else class="text-toned">Sem justificação</span>
                            </td>
                            <td class="px-4 py-3">
                              <div class="flex flex-wrap items-center gap-2">
                                <TableActionButton
                                  :label="expectedDayDailyLogActionLabel(day)"
                                  icon="i-lucide-file-pen-line"
                                  :disabled="!expectedDayAllowsDailyLog(day)"
                                  @click="openExpectedDayFlow(day)"
                                />
                                <TableActionButton
                                  v-if="!day.exception && expectedDayShowsExceptionActions(day)"
                                  label="Comunicar ausência"
                                  icon="i-lucide-alert-triangle"
                                  color="neutral"
                                  variant="outline"
                                  @click="openExceptionModal(day, 'absence')"
                                />
                                <TableActionButton
                                  v-if="!day.exception && expectedDayShowsExceptionActions(day)"
                                  label="Comunicar folga/dispensa"
                                  icon="i-lucide-calendar-off"
                                  color="neutral"
                                  variant="outline"
                                  @click="openExceptionModal(day, 'non_required')"
                                />
                                  <TableActionButton
                                    v-if="day.exception && expectedDayShowsExceptionActions(day)"
                                  :label="String(day.exception.status || '').toLowerCase() === 'rejected' ? 'Reenviar justificação' : 'Editar justificação'"
                                  icon="i-lucide-file-pen-line"
                                  color="neutral"
                                  variant="outline"
                                  @click="openExceptionModal(day)"
                                />
                              </div>
                              <p
                                v-if="studentExpectedDayHasBlockingException(day)"
                                class="mt-2 text-xs text-toned"
                              >
                                O registo diário para este dia está bloqueado enquanto a justificação estiver pendente ou aprovada.
                              </p>
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                    <p v-else class="text-sm text-toned">Não existem dias por preencher neste momento.</p>
                  </template>
                </UPageCard>

                <UPageCard
                  v-else-if="selectedTab === 'today'"
                  title="Hoje"
                  description="Registo esperado para o dia atual."
                  icon="i-lucide-calendar-days"
                  variant="outline"
                >
                  <template #body>
                    <div v-if="todayExpectedDays.length > 0" class="w-full overflow-x-auto rounded-xl border border-default">
                      <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
                        <thead class="bg-elevated/50">
                          <tr>
                            <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Horas</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Registo</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Justificação</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Ação</th>
                          </tr>
                        </thead>
                        <tbody class="divide-y divide-default">
                          <tr
                            v-for="day in todayExpectedDays"
                            :key="day.id"
                            :class="[
                              expectedDayRowTone(day),
                              'ring-1 ring-inset ring-primary/10'
                            ]"
                          >
                            <td class="px-4 py-3 text-toned">
                              <div class="flex items-center gap-2">
                                <span>{{ formatStudentDate(day.expected_date) }}</span>
                                <UBadge color="primary" variant="soft">Hoje</UBadge>
                              </div>
                            </td>
                            <td class="px-4 py-3 text-toned">{{ day.expected_hours }} h</td>
                            <td class="px-4 py-3">
                              <UBadge :color="studentExpectedDayStatusColor(day.status, day.entry_status)" variant="subtle">
                                {{ studentExpectedDayStatusLabel(day.status, day.entry_status) }}
                              </UBadge>
                            </td>
                            <td class="px-4 py-3 text-toned">{{ day.has_entry ? studentDailyLogStatusLabel(day.entry_status) : 'Sem registo' }}</td>
                            <td class="px-4 py-3">
                              <div v-if="day.exception" class="space-y-2">
                                <UBadge :color="exceptionSummaryTone(day)" variant="soft">
                                  {{ studentExpectedDayExceptionStatusLabel(day.exception.status, day.exception.exception_type) }}
                                </UBadge>
                                <div class="text-xs text-toned">
                                  <p>{{ studentExpectedDayExceptionTypeLabel(day.exception.exception_type) }}</p>
                                  <p>{{ exceptionReasonDisplayLabel(day.exception.reason_code, day.exception.exception_type) }}</p>
                                  <p>{{ day.exception.has_attachments ? 'Com anexo' : 'Sem anexos' }}</p>
                                </div>
                              </div>
                              <span v-else class="text-toned">Sem justificação</span>
                            </td>
                            <td class="px-4 py-3">
                              <div class="flex flex-wrap items-center gap-2">
                                <TableActionButton
                                  :label="expectedDayDailyLogActionLabel(day)"
                                  icon="i-lucide-file-pen-line"
                                  :disabled="!expectedDayAllowsDailyLog(day)"
                                  @click="openExpectedDayFlow(day)"
                                />
                                <TableActionButton
                                  v-if="!day.exception && expectedDayShowsExceptionActions(day)"
                                  label="Comunicar ausência"
                                  icon="i-lucide-alert-triangle"
                                  color="neutral"
                                  variant="outline"
                                  @click="openExceptionModal(day, 'absence')"
                                />
                                <TableActionButton
                                  v-if="!day.exception && expectedDayShowsExceptionActions(day)"
                                  label="Comunicar folga/dispensa"
                                  icon="i-lucide-calendar-off"
                                  color="neutral"
                                  variant="outline"
                                  @click="openExceptionModal(day, 'non_required')"
                                />
                                <TableActionButton
                                  v-if="day.exception && expectedDayShowsExceptionActions(day)"
                                  :label="String(day.exception.status || '').toLowerCase() === 'rejected' ? 'Reenviar justificação' : 'Editar justificação'"
                                  icon="i-lucide-file-pen-line"
                                  color="neutral"
                                  variant="outline"
                                  @click="openExceptionModal(day)"
                                />
                              </div>
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>

                    <div v-else class="space-y-3 text-sm">
                      <p class="text-toned">
                        Não existe um dia esperado para hoje. Se trabalhou num dia extra, pode criar um registo extraordinário.
                      </p>
                    </div>

                    <div class="mt-4 rounded-lg border border-default bg-elevated/40 px-3 py-2 text-toned">
                      <p class="font-medium text-highlighted">Último lembrete</p>
                      <p>{{ reminderLabel(dailyLog.last_reminder_sent_at) }}</p>
                    </div>
                  </template>
                </UPageCard>

                <div v-else-if="selectedTab === 'manual'" class="space-y-4">
                  <div class="flex justify-end">
                    <UButton
                      label="Registo extraordinário"
                      icon="i-lucide-square-pen"
                      color="neutral"
                      variant="outline"
                      :disabled="isReadOnlyAssignment"
                      @click="openManualEntryModal"
                    />
                  </div>

                  <UPageCard
                    title="Registos extraordinários"
                    description="Registos extra fora do planeamento esperado."
                    icon="i-lucide-file-text"
                    variant="subtle"
                  >
                    <template #body>
                      <div class="w-full overflow-x-auto rounded-xl border border-default">
                        <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
                          <thead class="bg-elevated/50">
                            <tr>
                              <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Horas</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Evidências</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Resumo</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Ação</th>
                            </tr>
                          </thead>
                          <tbody class="divide-y divide-default">
                            <tr v-if="manualEntries.length === 0">
                              <td colspan="6" class="px-4 py-6 text-center text-toned">
                                Ainda não existem registos extraordinários.
                              </td>
                            </tr>
                            <tr
                              v-for="entry in manualEntries"
                              :key="entry.id"
                              :class="[
                                String(entry.status || '').toLowerCase() === 'needs_changes' ? 'bg-error/5' : '',
                                entry.has_director_feedback || entry.director_feedback ? 'ring-1 ring-inset ring-primary/10' : ''
                              ]"
                            >
                              <td class="px-4 py-3 text-toned">
                                <div class="flex items-center gap-2">
                                  <span>{{ formatStudentDate(entry.entry_date) }}</span>
                                  <UBadge color="neutral" variant="soft">{{ studentDailyLogSourceTypeLabel(entry.source_type) }}</UBadge>
                                </div>
                              </td>
                              <td class="px-4 py-3 text-toned">{{ entry.hours }} h</td>
                              <td class="px-4 py-3">
                                <div class="flex flex-wrap items-center gap-2">
                                  <UBadge :color="studentDailyLogStatusColor(entry.status)" variant="subtle">
                                    {{ studentDailyLogStatusLabel(entry.status) }}
                                  </UBadge>
                                  <UBadge
                                    v-if="entry.has_director_feedback || entry.director_feedback"
                                    color="primary"
                                    variant="soft"
                                  >
                                    Feedback
                                  </UBadge>
                                </div>
                              </td>
                              <td class="px-4 py-3 text-toned">
                                <UBadge :color="(entry.evidence_count ?? 0) > 0 ? 'primary' : 'neutral'" variant="subtle">
                                  {{ entry.evidence_count ?? 0 }}
                                </UBadge>
                              </td>
                              <td class="px-4 py-3 text-toned">
                                <TableText :value="truncateSummary(entry.activities_summary)" />
                              </td>
                              <td class="px-4 py-3">
                                <div class="flex flex-wrap items-center gap-2">
                                  <TableActionButton
                                    label="Ver registo"
                                    icon="i-lucide-eye"
                                    color="neutral"
                                    variant="outline"
                                    @click="openViewEntryModal(entry)"
                                  />
                                  <TableActionButton
                                    v-if="canEditStudentDailyLogEntry(entry.status) && !isReadOnlyAssignment"
                                    :label="String(entry.status || '').toLowerCase() === 'needs_changes' ? 'Corrigir registo' : 'Editar'"
                                    icon="i-lucide-pencil"
                                    @click="openEditEntryModal(entry)"
                                  />
                                </div>
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    </template>
                  </UPageCard>
                </div>

                <div v-else class="space-y-4">
                  <UPageCard
                    title="Já registados"
                    description="Dias já submetidos ou aprovados dentro do planeamento esperado."
                    icon="i-lucide-calendar-days"
                    variant="subtle"
                  >
                    <template #body>
                      <div class="w-full overflow-x-auto rounded-xl border border-default">
                        <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
                          <thead class="bg-elevated/50">
                            <tr>
                              <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Horas esperadas</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Estado esperado</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Registo</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Justificação</th>
                              <th class="px-4 py-3 text-left font-medium text-toned">Ação</th>
                            </tr>
                          </thead>
                          <tbody class="divide-y divide-default">
                            <tr v-if="completedExpectedDays.length === 0">
                              <td colspan="6" class="px-4 py-6 text-center text-toned">
                                Ainda não existem dias já registados neste momento.
                              </td>
                            </tr>
                            <tr
                              v-for="day in completedExpectedDays"
                              :key="day.id"
                              :class="[
                                expectedDayRowTone(day),
                                day.is_today ? 'ring-1 ring-inset ring-primary/10' : ''
                              ]"
                            >
                              <td class="px-4 py-3 text-toned">
                                <span>{{ formatStudentDate(day.expected_date) }}</span>
                              </td>
                              <td class="px-4 py-3 text-toned">{{ day.expected_hours }} h</td>
                              <td class="px-4 py-3">
                                <UBadge
                                  :color="studentExpectedDayStatusColor(day.status, day.entry_status)"
                                  variant="subtle"
                                >
                                  {{ studentExpectedDayStatusLabel(day.status, day.entry_status) }}
                                </UBadge>
                              </td>
                              <td class="px-4 py-3 text-toned">
                                <span v-if="day.has_entry">
                                  {{ studentDailyLogStatusLabel(day.entry_status) }}
                                </span>
                                <span v-else>Sem registo</span>
                              </td>
                              <td class="px-4 py-3">
                                <div v-if="day.exception" class="space-y-2">
                                  <UBadge
                                    :color="studentExpectedDayExceptionStatusColor(day.exception.status)"
                                    variant="soft"
                                  >
                                    {{ studentExpectedDayExceptionStatusLabel(day.exception.status, day.exception.exception_type) }}
                                  </UBadge>
                                  <div class="text-xs text-toned">
                                    <p>{{ studentExpectedDayExceptionTypeLabel(day.exception.exception_type) }}</p>
                                    <p>{{ exceptionReasonDisplayLabel(day.exception.reason_code, day.exception.exception_type) }}</p>
                                    <p>{{ day.exception.has_attachments ? 'Com anexo' : 'Sem anexos' }}</p>
                                  </div>
                                </div>
                                <span v-else class="text-toned">Sem justificação</span>
                              </td>
                              <td class="px-4 py-3">
                                <div class="flex flex-wrap items-center gap-2">
                                  <TableActionButton
                                    :label="expectedDayDailyLogActionLabel(day)"
                                    icon="i-lucide-file-pen-line"
                                    :disabled="!expectedDayAllowsDailyLog(day)"
                                    :color="String(day.entry_status || day.status).toLowerCase() === 'approved' ? 'neutral' : 'primary'"
                                    :variant="String(day.entry_status || day.status).toLowerCase() === 'approved' ? 'outline' : 'solid'"
                                    @click="openExpectedDayFlow(day)"
                                  />
                                <TableActionButton
                                  v-if="day.exception && expectedDayShowsExceptionActions(day)"
                                    :label="String(day.exception.status || '').toLowerCase() === 'rejected' ? 'Reenviar justificação' : 'Editar justificação'"
                                    icon="i-lucide-file-pen-line"
                                    color="neutral"
                                    variant="outline"
                                    @click="openExceptionModal(day)"
                                  />
                                </div>
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    </template>
                  </UPageCard>

                </div>
              </template>

              <div v-else class="rounded-xl border border-dashed border-default px-4 py-6 text-center text-toned">
                Sem dados disponíveis de momento.
              </div>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="entryModalOpen"
    :title="modalTitle"
    :description="guidedExpectedDay
      ? `Preencha o registo relativo a ${formatStudentDate(guidedExpectedDay.expected_date)}.`
      : 'Preencha os dados do registo diário do estágio.'"
  >
    <template #body>
      <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
        <UAlert
          v-if="selectedEntry && String(selectedEntry.status || '').toLowerCase() === 'needs_changes'"
          color="error"
          variant="soft"
          icon="i-lucide-triangle-alert"
          title="Necessita de alterações"
          description="O diretor devolveu este registo com pedido de correção."
        />

        <UPageCard
          v-if="selectedEntryFeedback"
          title="Feedback do diretor"
          :variant="selectedEntry && String(selectedEntry.status || '').toLowerCase() === 'needs_changes' ? 'soft' : 'outline'"
          icon="i-lucide-message-square-more"
        >
          <template #body>
            <div class="space-y-2 text-sm">
              <p class="whitespace-pre-wrap text-toned">{{ selectedEntryFeedback }}</p>
              <p v-if="selectedEntry?.reviewed_at" class="text-xs text-toned">
                Revisto em {{ formatStudentDateTime(selectedEntry.reviewed_at) }}
              </p>
            </div>
          </template>
        </UPageCard>

        <DailyLogForm
          :entry="selectedEntryForm"
          :entry-id="selectedEntry?.id || null"
          :lock-date="Boolean(guidedExpectedDay)"
          :evidences="evidences"
          :evidence-loading="evidenceLoading"
          :evidence-uploading="evidenceUploading"
          :evidence-error="evidenceError"
          :readonly="modalMode === 'view' || isReadOnlyAssignment"
          :saving="saving"
          :error="modalError"
          :field-errors="modalFieldErrors"
          @cancel="entryModalOpen = false"
          @save="persistEntry($event, 'draft')"
          @submit="persistEntry($event, 'submitted')"
          @upload-evidence="uploadEvidence"
          @remove-evidence="removeEvidence"
        />
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="exceptionModalOpen"
    :title="exceptionModalTitle"
    :description="exceptionModalDescription"
  >
    <template #body>
      <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
        <UAlert
          v-if="selectedException?.status"
          :color="studentExpectedDayExceptionStatusColor(selectedException.status)"
          variant="soft"
          icon="i-lucide-file-warning"
          :title="studentExpectedDayExceptionStatusLabel(selectedException.status, selectedException.exception_type)"
          :description="selectedException.director_decision_note || 'Pode atualizar esta justificação e reenviá-la se necessário.'"
        />

        <UAlert
          v-if="exceptionModalError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="exceptionModalError"
        />

        <div class="grid gap-4 md:grid-cols-2">
          <UFormField label="Tipo de justificação" :error="exceptionFieldErrors.exception_type">
            <USelect
              v-model="exceptionForm.exception_type"
              :items="exceptionTypeOptions"
              :disabled="exceptionSaving"
            />
          </UFormField>

          <UFormField label="Motivo" :error="exceptionFieldErrors.reason_code">
            <USelect
              v-model="exceptionForm.reason_code"
              :items="filteredExceptionReasonOptions"
              :disabled="exceptionSaving"
            />
          </UFormField>
        </div>

        <UFormField label="Justificação do aluno" :error="exceptionFieldErrors.student_note">
          <UTextarea
            v-model="exceptionForm.student_note"
            :rows="4"
            class="w-full"
            :disabled="exceptionSaving"
            placeholder="Opcional"
          />
        </UFormField>

        <div v-if="exceptionForm.exception_type === 'non_required'" class="grid gap-4 md:grid-cols-2">
          <UCheckbox
            v-model="exceptionForm.requires_compensation"
            label="Existe compensação"
            :disabled="exceptionSaving"
          />
          <UFormField
            v-if="exceptionForm.requires_compensation"
            label="Data de compensação"
            required
            :error="exceptionFieldErrors.compensation_date"
          >
            <UInput
              v-model="exceptionForm.compensation_date"
              type="date"
              class="w-full"
              :disabled="exceptionSaving"
            />
          </UFormField>
        </div>

        <UPageCard
          v-if="exceptionAllowsAttachment"
          title="Anexo opcional"
          icon="i-lucide-paperclip"
          variant="outline"
        >
          <template #body>
            <div class="space-y-3">
              <p class="text-sm text-toned">
                Pode anexar imagens ou documentos que suportem esta justificação.
              </p>

              <div
                class="rounded-2xl border-2 border-dashed border-default bg-elevated/20 p-6 text-center transition hover:border-primary/60 hover:bg-primary/5"
              >
                <p class="mb-2 text-sm font-medium text-highlighted">
                  Arraste uma imagem ou documento para aqui, ou escolha um ficheiro manualmente.
                </p>
                <p class="mb-4 text-sm text-toned">
                  Clique na área destacada ou use o botão abaixo para selecionar o ficheiro.
                </p>

                <div class="flex justify-center">
                  <label class="inline-flex">
                    <input
                      type="file"
                      accept=".jpg,.jpeg,.png,.webp,.pdf,.doc,.docx"
                      class="hidden"
                      :disabled="exceptionSaving || exceptionUploading"
                      @change="onExceptionFileSelected"
                    >
                    <UButton
                      as="span"
                      label="Escolher ficheiro"
                      icon="i-lucide-folder-open"
                      color="primary"
                      variant="solid"
                      :disabled="exceptionSaving || exceptionUploading"
                    />
                  </label>
                </div>

                <p class="mt-3 text-sm text-toned">
                  {{ selectedExceptionFile ? `Ficheiro selecionado: ${selectedExceptionFile.name}` : 'Nenhum ficheiro selecionado.' }}
                </p>
              </div>

              <div class="flex justify-between gap-3">
                <p class="text-xs text-toned">
                  {{ selectedException?.has_attachments ? 'Já existem anexos associados a esta justificação.' : 'Ainda não existem anexos associados.' }}
                </p>
                <UBadge
                  :color="selectedException?.has_attachments ? 'primary' : 'neutral'"
                  variant="subtle"
                >
                  {{ selectedException?.has_attachments ? 'Com anexos' : 'Sem anexos' }}
                </UBadge>
              </div>

              <p class="text-xs text-toned">
                O anexo é enviado automaticamente depois de guardar a justificação.
              </p>
            </div>
          </template>
        </UPageCard>

        <UAlert
          v-else
          color="info"
          variant="soft"
          icon="i-lucide-info"
          title="Dia não aplicável"
          description="Este tipo de justificação cobre situações como feriado, pausa ou encerramento. Não requer evidência nesta fase."
        />
      </div>
    </template>

    <template #footer>
      <div class="flex w-full justify-end gap-3">
        <UButton
          label="Cancelar"
          color="neutral"
          variant="outline"
          :disabled="exceptionSaving || exceptionUploading"
          @click="exceptionModalOpen = false"
        />
        <UButton
          :label="selectedException?.status === 'rejected' ? 'Reenviar justificação' : 'Guardar justificação'"
          :loading="exceptionSaving || exceptionUploading"
          @click="submitExpectedDayException"
        />
      </div>
    </template>
  </UModal>
</template>
