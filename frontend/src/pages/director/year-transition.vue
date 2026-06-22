<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useAuthStore } from '../../stores/auth'
import {
 confirmDirectorYearTransition,
 fetchAvailableSchoolYears,
 fetchDirectorCourses,
 previewDirectorYearTransition,
 summarizeSuperDirectorError,
 type DirectorCourse,
 type DirectorYearTransitionCandidate
} from '../../utils/director'
import { fetchSuperDirectorClassGroups, type SuperDirectorClassGroup } from '../../utils/superDirector'

const auth = useAuthStore()
const router = useRouter()
const { withLoading } = useLoading()

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const currentStep = ref(1)
const schoolYears = ref<Array<{ id: number, code: string }>>([])
const courses = ref<DirectorCourse[]>([])
const candidates = ref<DirectorYearTransitionCandidate[]>([])
const sourceClassGroups = ref<SuperDirectorClassGroup[]>([])
const targetClassGroups = ref<Array<{ id: number, code: string, label?: string, curricular_year: number }>>([])
const selectedIds = ref<number[]>([])
const selectedActions = ref<Record<number, 'progress' | 'retain' | 'change_class' | 'complete' | 'transfer_out' | 'do_not_enroll'>>({})
const selectedTargetClassGroups = ref<Record<number, number | undefined>>({})
const decisionNotes = ref<Record<number, string>>({})
const batchAction = ref<'progress' | 'retain' | 'change_class' | 'complete' | 'transfer_out' | 'do_not_enroll' | 'unchanged'>('unchanged')
const batchTargetClassGroupId = ref<number | undefined>(undefined)

const filters = reactive({
 source_school_year: '',
 target_school_year: '',
 course_id: 0,
 curricular_year: '2',
 source_class_group_id: undefined as number | undefined,
 decision_action: 'all',
 decision_search: ''
})

const schoolYearOptions = computed(() => schoolYears.value.map(item => ({ label: item.code, value: item.code })))
const courseOptions = computed(() =>
 courses.value.map(item => ({
 label: item.code ? `${item.name} (${item.code})` : item.name,
 value: Number(item.id)
 }))
)
const classGroupOptions = computed(() => [
...sourceClassGroups.value.map(item => ({ label: item.label ? `${item.label} (${item.code})` : item.code, value: item.id }))
])
const eligibleCandidates = computed(() => candidates.value.filter(item => item.eligible))
const selectedEligibleCount = computed(() => selectedIds.value.length)
const stepItems = computed(() => [
 { value: 1, label: 'Critérios' },
 { value: 2, label: 'Pré-visualização' },
 { value: 3, label: 'Decisões' },
 { value: 4, label: 'Resumo' }
])
const selectedTargetYears = computed(() => {
 const years = new Set<number>()
 selectedIds.value.forEach(id => {
 const candidate = candidates.value.find(item => item.previous_enrollment_id === id)
 if (!candidate) return
 const action = selectedActions.value[id] || candidate.suggested_action
 if (action === 'complete') return
 const year = action === 'retain'
 ? candidate.source_curricular_year
 : action === 'progress' && candidate.source_curricular_year
 ? Number(candidate.source_curricular_year) + 1
 : candidate.target_curricular_year
 if (year) years.add(Number(year))
 })
 return [...years]
})
const targetClassGroupOptions = computed(() => {
 const years = selectedTargetYears.value
 return targetClassGroups.value
.filter(item => !years.length || years.includes(Number(item.curricular_year)))
.map(item => ({
 label: item.label ? `${item.label} (${item.code})` : item.code,
 value: item.id
 }))
})
const sourceClassGroupLabel = computed(
 () => classGroupOptions.value.find(item => item.value === filters.source_class_group_id)?.label || ''
)
const canPreview = computed(() =>
 Boolean(filters.source_school_year && filters.target_school_year && filters.course_id && filters.curricular_year && filters.source_class_group_id)
)
const transitionNeedsTargetClassGroup = computed(() => selectedTargetYears.value.length > 0)
const targetActions = new Set(['progress', 'retain', 'change_class'])
const noEnrollmentActions = new Set(['complete', 'transfer_out', 'do_not_enroll'])
const actionFilterOptions = computed(() => [
 { label: 'Todas as decisões', value: 'all' },
...Array.from(new Set(candidates.value.flatMap(item => item.allowed_actions || []))).map(action => ({
 label: actionLabel(action),
 value: action
 }))
])
const decisionRows = computed(() => {
 const actionFilter = filters.decision_action
 const query = filters.decision_search.trim().toLowerCase()
 return candidates.value.filter((item) => {
 if (actionFilter !== 'all' && selectedActions.value[item.previous_enrollment_id] !== actionFilter) return false
 if (!query) return true
 return `${item.student_name || ''} ${item.student_email || ''} ${item.student_number || ''}`.toLowerCase().includes(query)
 })
})
const invalidDecisionIds = computed(() => {
 const invalid = new Set<number>()
 selectedIds.value.forEach((id) => {
 const action = selectedActions.value[id]
 if (targetActions.has(action) && !selectedTargetClassGroups.value[id]) {
 invalid.add(id)
 }
 })
 return invalid
})
const canConfirm = computed(() =>
 selectedEligibleCount.value > 0
 && !saving.value
 && invalidDecisionIds.value.size === 0
)
const selectedTransitions = computed(() =>
 selectedIds.value.map(id => {
 const candidate = candidates.value.find(item => item.previous_enrollment_id === id)
 const action = selectedActions.value[id] || candidate?.suggested_action || 'progress'
 return {
 enrollment_id: id,
 action,
 target_class_group_id: targetActions.has(action) ? selectedTargetClassGroups.value[id] : undefined,
 note: decisionNotes.value[id] || ''
 }
 })
)
const decisionSummary = computed(() => {
 const totals = {
 progress: 0,
 retain: 0,
 change_class: 0,
 complete: 0,
 transfer_out: 0,
 do_not_enroll: 0
 }
 selectedTransitions.value.forEach((item) => {
 if (item.action in totals) {
 totals[item.action as keyof typeof totals] += 1
 }
 })
 return totals
})
const hasPreview = computed(() => candidates.value.length > 0)

function setDefaultYears() {
 if (schoolYears.value.length < 2) return
 const sorted = [...schoolYears.value]
 const activeIndex = sorted.findIndex(item => item.code === filters.target_school_year)
 const target = sorted[activeIndex >= 0 ? activeIndex : 0]
 const source = sorted.find(item => item.code !== target?.code) || sorted[1]
 filters.target_school_year = target?.code || ''
 filters.source_school_year = source?.code || ''
}

async function loadCourses() {
 if (!auth.state.accessToken || !filters.target_school_year) return
 courses.value = await fetchDirectorCourses(auth.state.accessToken, filters.target_school_year)
 if (!courses.value.some(item => Number(item.id) === Number(filters.course_id))) {
 filters.course_id = Number(courses.value[0]?.id || 0)
 }
 await loadSourceClassGroups()
}

async function loadSourceClassGroups() {
 if (!auth.state.accessToken || !filters.source_school_year || !filters.course_id || !filters.curricular_year) {
 sourceClassGroups.value = []
 filters.source_class_group_id = undefined
 return
 }
 const response = await fetchSuperDirectorClassGroups(auth.state.accessToken, {
 active: '1',
 page_size: 1000,
 school_year: filters.source_school_year
 })
 sourceClassGroups.value = response.items.filter(item =>
 Number(item.course) === Number(filters.course_id)
 && Number(item.curricular_year) === Number(filters.curricular_year)
 && item.school_year_code === filters.source_school_year
 )
 if (!sourceClassGroups.value.some(item => Number(item.id) === Number(filters.source_class_group_id))) {
 filters.source_class_group_id = sourceClassGroups.value.length === 1 ? sourceClassGroups.value[0].id : undefined
 }
}

function syncSelection() {
 selectedIds.value = eligibleCandidates.value.map(item => item.previous_enrollment_id)
 selectedActions.value = Object.fromEntries(
 candidates.value.map(item => [
 item.previous_enrollment_id,
 (item.suggested_action || 'progress') as 'progress' | 'retain' | 'change_class' | 'complete' | 'transfer_out' | 'do_not_enroll'
 ])
 )
 selectedTargetClassGroups.value = Object.fromEntries(
 candidates.value.map((item) => {
 const action = (item.suggested_action || 'progress') as string
 const options = targetOptionsFor(item, action)
 // Prefer the backend-suggested placement (Turma continuity); otherwise fall back to single option.
 const suggested = item.suggested_target_class_group_id ?? null
 const validSuggestion = suggested && options.some(opt => opt.value === suggested) ? suggested : null
 const fallback = options.length === 1 ? options[0].value : undefined
 return [
 item.previous_enrollment_id,
 targetActions.has(action) ? (validSuggestion ?? fallback) : undefined
 ]
 })
 )
 decisionNotes.value = Object.fromEntries(candidates.value.map(item => [item.previous_enrollment_id, '']))
}

async function loadPreview() {
 if (!auth.state.accessToken || !canPreview.value) return
 loading.value = true
 error.value = ''
 success.value = ''

 try {
 const response = await previewDirectorYearTransition(auth.state.accessToken, {
 source_school_year: filters.source_school_year,
 target_school_year: filters.target_school_year,
 course_id: filters.course_id,
 curricular_year: filters.curricular_year,
 source_class_group_id: filters.source_class_group_id
 })
 candidates.value = response.results || []
 if (response.source_class_groups?.length) {
 sourceClassGroups.value = response.source_class_groups as SuperDirectorClassGroup[]
 }
 targetClassGroups.value = response.target_class_groups || []
 syncSelection()
 currentStep.value = 2
 } catch (caught) {
 candidates.value = []
 selectedIds.value = []
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível preparar a transição de ano.')
 } finally {
 loading.value = false
 }
}

async function confirmTransition() {
 if (!auth.state.accessToken || !canConfirm.value) return
 saving.value = true
 error.value = ''
 success.value = ''

 try {
 await withLoading('A aplicar transição de ano...', async () => {
 const response = await confirmDirectorYearTransition(auth.state.accessToken as string, {
 source_school_year: filters.source_school_year,
 target_school_year: filters.target_school_year,
 course_id: filters.course_id,
 curricular_year: filters.curricular_year,
 source_class_group_id: filters.source_class_group_id,
 decisions: selectedTransitions.value
 })
 success.value = `${response.created_count} matrícula(s) criada(s), ${response.completed_count || 0} percurso(s) concluído(s).`
 await loadPreview()
 })
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível ativar os alunos selecionados.')
 } finally {
 saving.value = false
 }
}

function toggleSelection(id: number, checked: boolean) {
 if (checked && !selectedIds.value.includes(id)) {
 selectedIds.value = [...selectedIds.value, id]
 return
 }
 if (!checked) {
 selectedIds.value = selectedIds.value.filter(item => item !== id)
 }
}

function selectAllEligible() {
 syncSelection()
}

function clearSelection() {
 selectedIds.value = []
}

function goToStep(step: number) {
 if (step === 2 && !hasPreview.value) return
 if (step === 3 && !hasPreview.value) return
 if (step === 4 && !selectedEligibleCount.value) return
 currentStep.value = step
}

function actionLabel(value?: string | null) {
 if (value === 'progress') return 'Transitar'
 if (value === 'retain') return 'Manter no mesmo ano'
 if (value === 'change_class') return 'Mudar de turma'
 if (value === 'complete') return 'Concluir percurso'
 if (value === 'transfer_out') return 'Transferido'
 if (value === 'do_not_enroll') return 'Não matricular'
 return value || '—'
}

function actionOptions(item: DirectorYearTransitionCandidate) {
 return (item.allowed_actions || []).map(action => ({ label: actionLabel(action), value: action }))
}

function rowTargetYear(item: DirectorYearTransitionCandidate) {
 const action = selectedActions.value[item.previous_enrollment_id] || item.suggested_action
 if (action === 'complete') return null
 if (action === 'transfer_out' || action === 'do_not_enroll') return null
 if (action === 'retain') return item.source_curricular_year || null
 if (action === 'progress' || action === 'change_class') return item.source_curricular_year ? Number(item.source_curricular_year) + 1 : null
 return item.target_curricular_year || null
}

function targetOptionsFor(item: DirectorYearTransitionCandidate, action?: string | null) {
 const selectedAction = action || selectedActions.value[item.previous_enrollment_id] || item.suggested_action
 if (!targetActions.has(String(selectedAction))) return []
 const targetYear = rowTargetYear({...item, suggested_action: selectedAction || item.suggested_action })
 return targetClassGroups.value
.filter(group => Number(group.curricular_year) === Number(targetYear))
.map(group => ({
 label: group.label ? `${group.label} (${group.code})` : group.code,
 value: group.id
 }))
}

function onActionChange(item: DirectorYearTransitionCandidate) {
 const action = selectedActions.value[item.previous_enrollment_id]
 const options = targetOptionsFor(item, action)
 selectedTargetClassGroups.value[item.previous_enrollment_id] = targetActions.has(action) && options.length === 1 ? options[0].value : undefined
}

function selectedActionRequiresTarget(item: DirectorYearTransitionCandidate) {
 return targetActions.has(selectedActions.value[item.previous_enrollment_id])
}

function isSelected(item: DirectorYearTransitionCandidate) {
 return selectedIds.value.includes(item.previous_enrollment_id)
}

function rowIsInvalid(item: DirectorYearTransitionCandidate) {
 return invalidDecisionIds.value.has(item.previous_enrollment_id)
}

function applyBatchAction() {
 const action = batchAction.value
 if (action === 'unchanged') return
 selectedIds.value.forEach((id) => {
 const candidate = candidates.value.find(item => item.previous_enrollment_id === id)
 if (!candidate?.allowed_actions?.includes(action)) return
 selectedActions.value[id] = action
 onActionChange(candidate)
 })
}

function applyBatchTargetClassGroup() {
 if (!batchTargetClassGroupId.value) return
 selectedIds.value.forEach((id) => {
 const candidate = candidates.value.find(item => item.previous_enrollment_id === id)
 if (!candidate || !targetActions.has(selectedActions.value[id])) return
 if (!targetOptionsFor(candidate).some(option => option.value === batchTargetClassGroupId.value)) return
 selectedTargetClassGroups.value[id] = batchTargetClassGroupId.value
 })
}

watch(
 () => filters.target_school_year,
 async () => {
 await loadCourses()
 }
)

watch(
 () => [filters.source_school_year, filters.course_id, filters.curricular_year],
 async () => {
 candidates.value = []
 selectedIds.value = []
 currentStep.value = 1
 await loadSourceClassGroups()
 }
)

onMounted(async () => {
 if (!auth.state.accessToken) return
 schoolYears.value = await fetchAvailableSchoolYears(auth.state.accessToken)
 setDefaultYears()
 await loadCourses()
})
</script>

<template>
 <UDashboardPanel id="director-year-transition">
 <template #header>
 <UDashboardNavbar title="Direção de curso">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">Transição de ano</h1>
<p class="text-sm text-toned">Ative uma turma inteira no ano letivo seguinte dentro da sua área atribuída.</p>
 </div>

 <UButton
 label="Voltar aos estudantes"
 color="neutral"
 variant="outline"
 icon="i-lucide-arrow-left"
 @click="router.push('/director/students')"
 />
 </div>

 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <div class="grid gap-2 md:grid-cols-4">
 <button
 v-for="step in stepItems"
 :key="step.value"
 type="button"
 class="rounded-lg border px-4 py-3 text-left text-sm transition"
 :class="currentStep === step.value ? 'border-primary bg-primary/5 text-primary' : 'border-default bg-default text-toned hover:bg-elevated/60'"
 @click="goToStep(step.value)"
 >
 <span class="text-xs font-medium uppercase tracking-wide">Passo {{ step.value }}</span>
 <span class="mt-1 block font-medium">{{ step.label }}</span>
 </button>
 </div>

 <UPageCard v-if="currentStep === 1" title="Critérios da transição" icon="i-lucide-calendar-sync" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
 <UFormField label="Ano letivo origem">
 <USelect v-model="filters.source_school_year" :items="schoolYearOptions" />
 </UFormField>

 <UFormField label="Ano letivo destino">
 <USelect v-model="filters.target_school_year" :items="schoolYearOptions" />
 </UFormField>

 <UFormField label="Curso">
 <USelect v-model="filters.course_id" :items="courseOptions" />
 </UFormField>

 <UFormField label="Ano de escolaridade origem">
 <UInput v-model="filters.curricular_year" type="number" min="1" />
 </UFormField>

 <UFormField label="Turma origem">
 <USelect
 v-model="filters.source_class_group_id"
 :items="classGroupOptions"
 placeholder="Selecionar turma origem"
 />
 </UFormField>

 <div class="rounded-lg border border-default px-3 py-2 text-sm">
 <p class="text-xs uppercase tracking-wide text-toned">Turma origem selecionada</p>
 <p class="mt-1 font-medium text-highlighted">{{ sourceClassGroupLabel || '—' }}</p>
 </div>
 </div>

 <UAlert
 v-if="transitionNeedsTargetClassGroup && !targetClassGroupOptions.length"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 title="Crie primeiro as turmas do ano letivo destino."
 />

 <UAlert
 color="info"
 variant="soft"
 icon="i-lucide-arrow-up"
 title="A pré-visualização não cria matrículas. Só prepara a lista para validação aluno a aluno."
 />

 <div class="flex flex-wrap justify-end gap-2">
 <UButton
 label="Pré-visualizar turma"
 icon="i-lucide-search"
 :disabled="!canPreview"
 :loading="loading"
 @click="loadPreview"
 />
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="currentStep === 2" title="Pré-visualização da turma" icon="i-lucide-users" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <p class="text-sm font-medium text-highlighted">{{ sourceClassGroupLabel || 'Turma origem' }}</p>
 <p class="text-sm text-toned">{{ eligibleCandidates.length }} elegível(eis) em {{ candidates.length }} aluno(s) encontrado(s).</p>
 </div>

 <div class="flex flex-wrap gap-2">
 <UButton label="Selecionar elegíveis" color="neutral" variant="outline" size="sm" @click="selectAllEligible" />
 <UButton label="Limpar seleção" color="neutral" variant="outline" size="sm" @click="clearSelection" />
 </div>
 </div>

 <div v-if="loading" class="rounded-lg border border-default px-4 py-8 text-center text-sm text-toned">
 A preparar lista...
 </div>

 <div v-else-if="!candidates.length" class="rounded-lg border border-default px-4 py-8 text-center text-sm text-toned">
 Pré-visualize uma turma para ver os alunos elegíveis.
 </div>

 <div v-else class="grid gap-3 md:grid-cols-3">
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs uppercase tracking-wide text-toned">Transitar</p>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ candidates.filter(item => selectedActions[item.previous_enrollment_id] === 'progress').length }}</p>
 </div>
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs uppercase tracking-wide text-toned">Manter ano</p>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ candidates.filter(item => selectedActions[item.previous_enrollment_id] === 'retain').length }}</p>
 </div>
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs uppercase tracking-wide text-toned">Sem nova matrícula</p>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ candidates.filter(item => noEnrollmentActions.has(selectedActions[item.previous_enrollment_id])).length }}</p>
 </div>
 </div>

 <div class="flex justify-end gap-2">
 <UButton label="Voltar aos critérios" color="neutral" variant="subtle" @click="currentStep = 1" />
 <UButton label="Validar decisões" icon="i-lucide-arrow-right" :disabled="!candidates.length" @click="currentStep = 3" />
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="currentStep === 3" title="Decisões por aluno" icon="i-lucide-list-checks" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="grid gap-3 lg:grid-cols-[1fr_220px_220px_auto_auto]">
 <UInput v-model="filters.decision_search" icon="i-lucide-search" placeholder="Pesquisar aluno ou processo" />
 <USelect v-model="filters.decision_action" :items="actionFilterOptions" />
 <USelect v-model="batchAction" :items="[{ label: 'Manter decisões', value: 'unchanged' },...actionFilterOptions.filter(item => item.value !== 'all')]" />
 <UButton label="Aplicar ação" color="neutral" variant="outline" @click="applyBatchAction" />
 <UButton label="Selecionar todos" color="neutral" variant="outline" @click="selectAllEligible" />
 </div>

 <div class="grid gap-3 md:grid-cols-[minmax(220px,1fr)_auto]">
 <USelect
 v-model="batchTargetClassGroupId"
 :items="targetClassGroupOptions"
 placeholder="Turma destino para aplicar em lote"
 :disabled="!targetClassGroupOptions.length"
 />
 <UButton label="Aplicar turma destino" color="neutral" variant="outline" :disabled="!batchTargetClassGroupId" @click="applyBatchTargetClassGroup" />
 </div>

 <UAlert
 v-if="invalidDecisionIds.size"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="`${invalidDecisionIds.size} aluno(s) precisam de turma destino antes de confirmar.`"
 />

 <div v-if="!decisionRows.length" class="rounded-lg border border-default px-4 py-8 text-center text-sm text-toned">
 Não existem alunos para o filtro selecionado.
 </div>

 <div v-else class="space-y-3">
 <div
 v-for="item in decisionRows"
 :key="item.previous_enrollment_id"
 class="rounded-lg border px-4 py-4"
 :class="rowIsInvalid(item) ? 'border-warning bg-warning/5' : 'border-default bg-default'"
 >
 <div class="grid gap-4 xl:grid-cols-[32px_minmax(220px,1.2fr)_170px_150px_minmax(220px,1fr)_minmax(220px,1fr)] xl:items-start">
 <UCheckbox
 :model-value="isSelected(item)"
 :disabled="!item.eligible"
 @update:model-value="toggleSelection(item.previous_enrollment_id, Boolean($event))"
 />

 <div class="min-w-0">
 <p class="font-medium text-highlighted">{{ item.student_name || item.student_email || 'Estudante' }}</p>
 <p class="text-sm text-toned">Processo {{ item.student_number || '—' }}</p>
 <p class="mt-1 text-xs text-toned">{{ item.source_curricular_year }}.º ano · {{ item.source_class_group_label || item.source_class_group || 'Turma origem' }}</p>
 </div>

 <UFormField label="Ação">
 <USelect
 v-model="selectedActions[item.previous_enrollment_id]"
 :items="actionOptions(item)"
 :disabled="!item.eligible"
 size="sm"
 @update:model-value="onActionChange(item)"
 />
 </UFormField>

 <div>
 <p class="text-xs font-medium text-toned">Ano destino</p>
 <p class="mt-2 text-sm text-highlighted">
 <span v-if="rowTargetYear(item)">{{ rowTargetYear(item) }}.º ano</span>
 <span v-else>Sem nova matrícula</span>
 </p>
 </div>

 <UFormField v-if="selectedActionRequiresTarget(item)" label="Turma destino" :error="rowIsInvalid(item) ? 'Selecione a turma destino.' : undefined">
 <div class="space-y-1">
 <USelect
 v-model="selectedTargetClassGroups[item.previous_enrollment_id]"
 :items="targetOptionsFor(item)"
 :disabled="!item.eligible || !targetOptionsFor(item).length"
 size="sm"
 placeholder="Selecionar turma"
 />
 <UBadge
 v-if="item.suggested_target_class_group_id && selectedTargetClassGroups[item.previous_enrollment_id] === item.suggested_target_class_group_id"
 color="info"
 variant="soft"
 size="xs"
 icon="i-lucide-link-2"
 :label="`Mesma Turma · ${item.suggested_target_class_group_label || ''}`"
 />
 </div>
 </UFormField>
 <div v-else>
 <p class="text-xs font-medium text-toned">Turma destino</p>
 <p class="mt-2 text-sm text-toned">Não aplicável</p>
 </div>

 <UFormField label="Nota">
 <UInput
 v-model="decisionNotes[item.previous_enrollment_id]"
 :disabled="!item.eligible"
 size="sm"
 placeholder="Nota opcional"
 />
 </UFormField>
 </div>
 </div>
 </div>

 <div class="flex flex-wrap justify-between gap-2">
 <UButton label="Voltar" color="neutral" variant="subtle" @click="currentStep = 2" />
 <UButton label="Ver resumo" icon="i-lucide-arrow-right" :disabled="!selectedEligibleCount" @click="currentStep = 4" />
 </div>
 </div>
 </template>
 </UPageCard>

 <UPageCard v-if="currentStep === 4" title="Resumo e confirmação" icon="i-lucide-clipboard-check" variant="subtle">
 <template #body>
 <div class="space-y-4">
 <div class="grid gap-3 md:grid-cols-3">
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs uppercase tracking-wide text-toned">Selecionados</p>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ selectedEligibleCount }}</p>
 </div>
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs uppercase tracking-wide text-toned">Com nova matrícula</p>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ decisionSummary.progress + decisionSummary.retain + decisionSummary.change_class }}</p>
 </div>
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-xs uppercase tracking-wide text-toned">Sem nova matrícula</p>
 <p class="mt-1 text-2xl font-semibold text-highlighted">{{ decisionSummary.complete + decisionSummary.transfer_out + decisionSummary.do_not_enroll }}</p>
 </div>
 </div>

 <div class="rounded-lg border border-default px-4 py-3 text-sm">
 <div class="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
 <p>Transitar: <span class="font-medium text-highlighted">{{ decisionSummary.progress }}</span></p>
 <p>Mudar de turma: <span class="font-medium text-highlighted">{{ decisionSummary.change_class }}</span></p>
 <p>Manter no mesmo ano: <span class="font-medium text-highlighted">{{ decisionSummary.retain }}</span></p>
 <p>Concluir percurso: <span class="font-medium text-highlighted">{{ decisionSummary.complete }}</span></p>
 <p>Transferido: <span class="font-medium text-highlighted">{{ decisionSummary.transfer_out }}</span></p>
 <p>Não matricular: <span class="font-medium text-highlighted">{{ decisionSummary.do_not_enroll }}</span></p>
 </div>
 </div>

 <UAlert
 v-if="invalidDecisionIds.size"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="`${invalidDecisionIds.size} decisão(ões) incompleta(s). Volte às decisões e selecione as turmas destino em falta.`"
 />

 <UAlert
 v-else
 color="info"
 variant="soft"
 icon="i-lucide-info"
 title="A confirmação cria apenas novas matrículas necessárias e preserva todo o histórico anterior."
 />

 <div class="flex flex-wrap justify-between gap-2">
 <UButton label="Voltar às decisões" color="neutral" variant="subtle" @click="currentStep = 3" />
 <UButton
 label="Confirmar transição"
 icon="i-lucide-check"
 :disabled="!canConfirm"
 :loading="saving"
 @click="confirmTransition"
 />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
 </template>
 </UDashboardPanel>
</template>
