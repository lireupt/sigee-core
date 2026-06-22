<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import SuperDirectorGovernanceNav from '../../components/super-director/SuperDirectorGovernanceNav.vue'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import { useAuthStore } from '../../stores/auth'
import {
 changeSuperDirectorGroupClassDirector,
 createSuperDirectorGroup,
 deactivateSuperDirectorFinalEvaluationPolicy,
 fetchCurricularYears,
 fetchSuperDirectorCourses,
 fetchSuperDirectorClassGroups,
 fetchSuperDirectorFinalEvaluationPolicy,
 fetchSuperDirectorGroupDirectorOptions,
 fetchSuperDirectorGroups,
 saveSuperDirectorFinalEvaluationPolicy,
 summarizeSuperDirectorError,
 updateSuperDirectorGroup,
 type CurricularYearOption,
 type SuperDirectorCourse,
 type SuperDirectorClassGroup,
 type SuperDirectorFinalEvaluationPolicy,
 type SuperDirectorOperationalGroup
} from '../../utils/superDirector'

const auth = useAuthStore()
const router = useRouter()
const { confirmAction } = useSystemDialog()
const ALL_STATES = '__all_states__'

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const formError = ref('')
const items = ref<SuperDirectorOperationalGroup[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const activeSchoolYearCode = ref<string>('')
const directors = ref<Array<{
 id: number
 email?: string
 full_name?: string
 onboarding_interest_submitted?: boolean
 preferred_course?: { id?: number, name?: string, code?: string } | null
 preferred_area_text?: string
 onboarding_note?: string
}>>([])
const scopeDirectors = ref<typeof directors.value>([])
const courses = ref<SuperDirectorCourse[]>([])
const curricularYears = ref<CurricularYearOption[]>([])
const classGroups = ref<SuperDirectorClassGroup[]>([])

const formOpen = ref(false)
const formMode = ref<'create' | 'edit'>('create')
const editingTarget = ref<SuperDirectorOperationalGroup | null>(null)
const scopeOpen = ref(false)
const scopeTarget = ref<SuperDirectorOperationalGroup | null>(null)
const scopeActionOpen = ref(false)
const scopeActionSaving = ref(false)
const scopeActionError = ref('')
const scopeActionRow = ref<{
 id: string
 curricular_year: number
 class_group_id?: number | null
 class_group_code: string
 state?: 'never_assigned' | 'active' | 'unassigned_standby'
 active_since?: string | null
 has_history?: boolean
 requires_director_replacement?: boolean
 director_ids: number[]
} | null>(null)
const scopeActionType = ref<'assign' | 'replace' | 'clear' | 'reactivate'>('replace')
const policyOpen = ref(false)
const policyTarget = ref<SuperDirectorOperationalGroup | null>(null)
const policyCourse = ref<{ id: number, name?: string, code?: string } | null>(null)
const currentPolicy = ref<SuperDirectorFinalEvaluationPolicy | null>(null)
const policyLoading = ref(false)
const policySaving = ref(false)
const policyError = ref('')
const policySuccess = ref('')

const selectedCourseIds = ref<number[]>([])
const selectedCourseClassRows = ref<Record<number, Array<{
 id: string
 curricular_year: number
 class_group_id?: number | null
 class_group_code: string
 state?: 'never_assigned' | 'active' | 'unassigned_standby'
 active_since?: string | null
 has_history?: boolean
 requires_director_replacement?: boolean
 director_ids: number[]
}>>>({})

const filters = reactive({
 search: '',
 active: ALL_STATES
})

const form = reactive({
 name: '',
 course_id: undefined as number | undefined,
 course_ids: [] as number[],
 description: '',
 is_active: true
})

const policyForm = reactive({
 attitudesWeight: '40',
 knowledgeWeight: '60'
})
const scopeActionForm = reactive({
 newDirectorId: undefined as number | undefined,
 reason: '',
 note: '',
 effectiveFrom: new Date().toISOString().slice(0, 10)
})

const operationalReasonOptions = [
 { label: 'Baixa médica', value: 'sick_leave' },
 { label: 'Licença', value: 'leave' },
 { label: 'Ausência prolongada', value: 'extended_absence' },
 { label: 'Saída da escola', value: 'left_school' },
 { label: 'Mudança interna', value: 'internal_change' },
 { label: 'Redistribuição de serviço', value: 'service_redistribution' },
 { label: 'Outro', value: 'other' }
]

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]

const activeOptions = [
 { label: 'Todos', value: ALL_STATES },
 { label: 'Ativo', value: '1' },
 { label: 'Inativo', value: '0' }
]

const formCourseOptions = computed(() => {
 const usedCourseIds = new Set<number>()
 for (const item of items.value) {
 if (item.is_active === false) continue
 for (const course of item.courses || []) usedCourseIds.add(course.id)
 }
 return courseChoices.value
.filter(course => !usedCourseIds.has(course.id))
.map(course => ({ label: course.label, value: course.id }))
})
const editCourseOptions = computed(() => {
 const ownCourseIds = new Set((editingTarget.value?.courses || []).map(course => course.id))
 const usedCourseIds = new Set<number>()
 for (const item of items.value) {
 if (item.id === editingTarget.value?.id || item.is_active === false) continue
 for (const course of item.courses || []) usedCourseIds.add(course.id)
 }
 return courseChoices.value
.filter(course => ownCourseIds.has(course.id) || !usedCourseIds.has(course.id))
.map(course => ({...course, disabled: false }))
})
const selectedEditCoursesSummary = computed(() => {
 if (!form.course_ids.length) return 'Selecionar cursos associados'
 const selected = courseChoices.value.filter(course => form.course_ids.includes(course.id))
 if (selected.length <= 2) return selected.map(course => course.label).join(', ')
 return `${selected[0]?.label}, ${selected[1]?.label} +${selected.length - 2}`
})

const curricularYearOptions = computed(() =>
 curricularYears.value.map(year => ({
 label: year.label || `${year.value}.º ano`,
 value: year.value
 }))
)
const directorChoices = computed(() =>
 (scopeOpen.value ? scopeDirectors.value : directors.value).map((director) => {
 const preferredCourse = director.preferred_course
 ? (director.preferred_course.code ? `${director.preferred_course.name} (${director.preferred_course.code})` : director.preferred_course.name)
 : ''
 const preferredInterest = preferredCourse || director.preferred_area_text || ''
 return {
 id: director.id,
 label: director.full_name || director.email || `Diretor #${director.id}`,
 email: director.email || '',
 preferredInterest,
 search: `${director.full_name || ''} ${director.email || ''} ${preferredInterest}`.trim()
 }
 })
)
const scopeActionDirectorOptions = computed(() => {
 const currentId = currentScopeActionDirectorId.value
 return directorChoices.value.filter(item => item.id !== currentId)
})
const currentScopeActionDirectorId = computed(() => Number(scopeActionRow.value?.director_ids?.[0] || 0) || null)
const courseChoices = computed(() =>
 courses.value.map(course => ({
 id: course.id,
 label: course.code ? `${course.name} (${course.code})` : course.name,
 code: course.code || '',
 search: `${course.name || ''} ${course.code || ''}`.trim()
 }))
)
const selectedCourses = computed(() =>
 courses.value.filter(course => selectedCourseIds.value.includes(course.id))
)
const scopeCourseLabel = computed(() => courseListLabel(scopeTarget.value))
const policyCourseLabel = computed(() => {
 const course = policyCourse.value
 if (!course) return '—'
 return course.code ? `${course.name} (${course.code})` : course.name || 'Curso'
})
const policySchoolYearLabel = computed(() => activeSchoolYearCode.value || '—')
const policyHasActiveConfig = computed(() => Boolean(currentPolicy.value?.id && currentPolicy.value?.is_active !== false))
const policyTotalLabel = computed(() => {
 const total = normalizePercent(policyForm.attitudesWeight) + normalizePercent(policyForm.knowledgeWeight)
 if (!Number.isFinite(total)) return '—'
 return `${total.toFixed(2).replace(/\.00$/, '')}%`
})

function clampPercent(value: number) {
 if (!Number.isFinite(value)) return 0
 return Math.min(100, Math.max(0, value))
}

function formatPercent(value: number) {
 return clampPercent(value).toFixed(2).replace(/\.00$/, '')
}

function courseListLabel(item?: SuperDirectorOperationalGroup | null) {
 const scopedCourses = item?.courses || []
 if (!scopedCourses.length) return 'Curso por definir'
 const first = scopedCourses[0]
 const label = first.code ? `${first.name} (${first.code})` : first.name || 'Curso'
 if (scopedCourses.length === 1) return label
 return `${label} +${scopedCourses.length - 1}`
}

async function loadSupportData() {
 if (!auth.state.accessToken) return

 const [context, directorOptions, coursesResponse, curricularYearItems, classGroupResponse] = await Promise.all([
 fetchPlatformContext(auth.state.accessToken),
 fetchSuperDirectorGroupDirectorOptions(auth.state.accessToken),
 fetchSuperDirectorCourses(auth.state.accessToken, { page_size: 200 }),
 fetchCurricularYears(auth.state.accessToken),
 fetchSuperDirectorClassGroups(auth.state.accessToken, { active: '1', page_size: 1000 })
 ])

 activeSchoolYearCode.value = context.active_school_year?.code || ''
 directors.value = directorOptions
 courses.value = coursesResponse.items
 curricularYears.value = curricularYearItems
 classGroups.value = classGroupResponse.items
}

async function loadGroups() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchSuperDirectorGroups(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search || undefined,
 active: filters.active !== ALL_STATES ? filters.active : undefined
 })
 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os áreas de responsabilidade.')
 } finally {
 loading.value = false
 }
}

function resetForm() {
 form.name = ''
 form.course_id = undefined
 form.course_ids = []
 form.description = ''
 form.is_active = true
 formError.value = ''
 editingTarget.value = null
}

function openCreate() {
 resetForm()
 error.value = ''
 formMode.value = 'create'
 formOpen.value = true
}

function openEdit(item: SuperDirectorOperationalGroup) {
 error.value = ''
 formError.value = ''
 formMode.value = 'edit'
 editingTarget.value = item
 form.name = item.name || ''
 form.description = item.description || ''
 form.is_active = item.is_active !== false
 form.course_ids = (item.courses || []).map(course => course.id)
 formOpen.value = true
}

async function saveForm() {
 if (!auth.state.accessToken) return
 formError.value = ''

 if (!form.name.trim()) {
 formError.value = 'O nome da área é obrigatório.'
 return
 }
 if (formMode.value === 'create' && !form.course_id) {
 formError.value = 'O curso é obrigatório.'
 return
 }
 if (formMode.value === 'edit' && form.course_ids.length === 0) {
 formError.value = 'Selecione pelo menos um curso associado.'
 return
 }

 saving.value = true
 success.value = ''

 try {
 if (formMode.value === 'create') {
 await createSuperDirectorGroup(auth.state.accessToken, {
 name: form.name.trim(),
 course_ids: [Number(form.course_id)],
 description: form.description.trim(),
 is_active: form.is_active
 })
 success.value = 'Área criada com sucesso.'
 } else if (editingTarget.value) {
 await updateSuperDirectorGroup(auth.state.accessToken, editingTarget.value.id, {
 name: form.name.trim(),
 description: form.description.trim(),
 is_active: form.is_active,
 course_ids: form.course_ids
 })
 success.value = 'Área atualizada com sucesso.'
 }

 formOpen.value = false
 resetForm()
 await loadGroups()
 } catch (caught) {
 formError.value = summarizeSuperDirectorError(caught, 'Não foi possível guardar a área.')
 } finally {
 saving.value = false
 }
}

function normalizePercent(value: string) {
 const normalized = String(value || '').trim().replace(',', '.')
 const numeric = Number(normalized)
 return Number.isFinite(numeric) ? numeric : Number.NaN
}

function fillPolicyForm(policy: SuperDirectorFinalEvaluationPolicy | null) {
 if (!policy) {
 policyForm.attitudesWeight = '40'
 policyForm.knowledgeWeight = '60'
 return
 }

 policyForm.attitudesWeight = formatPercent(Number(policy.attitudes_weight || 0) * 100)
 policyForm.knowledgeWeight = formatPercent(Number(policy.knowledge_capabilities_weight || 0) * 100)
}

function syncPolicyWeights(changedField: 'attitudes' | 'knowledge', rawValue: string | number) {
 const numericValue = clampPercent(normalizePercent(String(rawValue ?? '')))
 const complement = clampPercent(100 - numericValue)

 if (changedField === 'attitudes') {
 policyForm.attitudesWeight = formatPercent(numericValue)
 policyForm.knowledgeWeight = formatPercent(complement)
 return
 }

 policyForm.knowledgeWeight = formatPercent(numericValue)
 policyForm.attitudesWeight = formatPercent(complement)
}

async function loadFinalEvaluationPolicy() {
 if (!auth.state.accessToken || !activeSchoolYearCode.value || !policyCourse.value?.id) return

 policyLoading.value = true
 policyError.value = ''
 policySuccess.value = ''

 try {
 const policy = await fetchSuperDirectorFinalEvaluationPolicy(
 auth.state.accessToken,
 policyCourse.value.id,
 activeSchoolYearCode.value
 )
 currentPolicy.value = policy
 fillPolicyForm(policy)
 } catch (caught) {
 currentPolicy.value = null
 fillPolicyForm(null)
 policyError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a política de avaliação final.')
 } finally {
 policyLoading.value = false
 }
}

function openPolicy(item: SuperDirectorOperationalGroup) {
 const scopedCourses = item.courses || []
 if (scopedCourses.length !== 1) {
 error.value = scopedCourses.length === 0
 ? 'Esta área de responsabilidade ainda não tem um curso associado para configurar a avaliação final.'
 : 'A configuração da avaliação final está disponível apenas para áreas de responsabilidade com um único curso.'
 success.value = ''
 return
 }

 policyTarget.value = item
 policyCourse.value = scopedCourses[0]
 policyOpen.value = true
 void loadFinalEvaluationPolicy()
}

function validatePolicyForm() {
 const attitudes = normalizePercent(policyForm.attitudesWeight)
 const knowledge = normalizePercent(policyForm.knowledgeWeight)

 if (!Number.isFinite(attitudes) || attitudes <= 0) {
 policyError.value = 'Indique um valor válido para o Peso Atitudes.'
 return null
 }
 if (!Number.isFinite(knowledge) || knowledge <= 0) {
 policyError.value = 'Indique um valor válido para o Peso Conhecimentos e Capacidades.'
 return null
 }

 const total = attitudes + knowledge
 if (Math.abs(total - 100) > 0.001) {
 policyError.value = 'A soma dos pesos tem de ser exatamente 100%.'
 return null
 }

 return {
 attitudes_weight: (attitudes / 100).toFixed(4),
 knowledge_capabilities_weight: (knowledge / 100).toFixed(4)
 }
}

async function savePolicy() {
 if (!auth.state.accessToken || !activeSchoolYearCode.value || !policyCourse.value?.id || policySaving.value) return

 policyError.value = ''
 policySuccess.value = ''
 const payload = validatePolicyForm()
 if (!payload) return

 policySaving.value = true

 try {
 currentPolicy.value = await saveSuperDirectorFinalEvaluationPolicy(
 auth.state.accessToken,
 policyCourse.value.id,
 activeSchoolYearCode.value,
 payload
 )
 fillPolicyForm(currentPolicy.value)
 policySuccess.value = 'Pesos da avaliação final guardados com sucesso.'
 } catch (caught) {
 policyError.value = summarizeSuperDirectorError(caught, 'Não foi possível guardar a política de avaliação final.')
 } finally {
 policySaving.value = false
 }
}

async function deactivatePolicy() {
 if (!auth.state.accessToken || !activeSchoolYearCode.value || !policyCourse.value?.id || !policyHasActiveConfig.value || policySaving.value) return
 const confirmed = await confirmAction({
 title: 'Desativar política ativa?',
 description: 'As novas avaliações voltarão ao fallback compatível 40% / 60% até existir nova política.',
 confirmLabel: 'Desativar política',
 color: 'warning'
 })
 if (!confirmed) {
 return
 }

 policySaving.value = true
 policyError.value = ''
 policySuccess.value = ''

 try {
 await deactivateSuperDirectorFinalEvaluationPolicy(
 auth.state.accessToken,
 policyCourse.value.id,
 activeSchoolYearCode.value
 )
 currentPolicy.value = null
 fillPolicyForm(null)
 policySuccess.value = 'Política de avaliação final desativada com sucesso.'
 } catch (caught) {
 policyError.value = summarizeSuperDirectorError(caught, 'Não foi possível desativar a política de avaliação final.')
 } finally {
 policySaving.value = false
 }
}

async function toggleActive(item: SuperDirectorOperationalGroup) {
 if (!auth.state.accessToken) return

 saving.value = true
 error.value = ''
 success.value = ''

 try {
 await updateSuperDirectorGroup(auth.state.accessToken, item.id, { is_active: !item.is_active })
 success.value = !item.is_active ? 'Área de responsabilidade ativada.' : 'Área de responsabilidade desativada.'
 await loadGroups()
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar o estado da área de responsabilidade.')
 } finally {
 saving.value = false
 }
}

function classGroupsForCourseYear(courseId: number, curricularYear: number) {
 const targetSchoolYear = activeSchoolYearCode.value
 return classGroups.value
.filter(item =>
 item.is_active !== false
 && Number(item.course) === Number(courseId)
 && Number(item.curricular_year) === Number(curricularYear)
 && (!targetSchoolYear || item.school_year_code === targetSchoolYear)
 )
.sort((first, second) => String(first.code || '').localeCompare(String(second.code || ''), 'pt'))
}

function mergeCanonicalClassGroupRows(courseIds: number[], existingRows: typeof selectedCourseClassRows.value) {
 const next: typeof selectedCourseClassRows.value = {}
 for (const courseId of courseIds) {
 const rowsByClassGroup = new Map<number, typeof selectedCourseClassRows.value[number][number]>()
 for (const row of existingRows[courseId] || []) {
 if (row.class_group_id) rowsByClassGroup.set(Number(row.class_group_id), row)
 }
 next[courseId] = []
 for (const year of curricularYearOptions.value) {
 for (const classGroup of classGroupsForCourseYear(courseId, year.value)) {
 const existing = rowsByClassGroup.get(Number(classGroup.id))
 next[courseId].push({
 id: `${courseId}-${year.value}-${classGroup.id}`,
 curricular_year: year.value,
 class_group_id: classGroup.id,
 class_group_code: classGroup.code || '',
 state: existing?.state || 'never_assigned',
 active_since: existing?.active_since || null,
 has_history: Boolean(existing?.has_history),
 requires_director_replacement: Boolean(existing?.requires_director_replacement),
 director_ids: existing?.director_ids || []
 })
 }
 }
 }
 return next
}

function classRowsForCourse(courseId: number) {
 return [...(selectedCourseClassRows.value[courseId] || [])].sort((first, second) => {
 if (first.curricular_year !== second.curricular_year) return first.curricular_year - second.curricular_year
 return String(first.class_group_code || '').localeCompare(String(second.class_group_code || ''), 'pt')
 })
}

function directorLabel(directorId?: number | null) {
 if (!directorId) return 'Sem Diretor de Curso ativo'
 const director = directorChoices.value.find(item => item.id === directorId)
 return director?.label || `Diretor #${directorId}`
}

function formatDate(value?: string | null) {
 if (!value) return ''
 return new Intl.DateTimeFormat('pt-PT').format(new Date(value))
}

function openScopeAction(
 type: 'assign' | 'replace' | 'clear' | 'reactivate',
 row: {
 id: string
 curricular_year: number
 class_group_id?: number | null
 class_group_code: string
 director_ids: number[]
 }
) {
 scopeActionType.value = type
 scopeActionRow.value = row
 scopeActionError.value = ''
 scopeActionForm.newDirectorId = undefined
 scopeActionForm.reason = ''
 scopeActionForm.note = ''
 scopeActionForm.effectiveFrom = new Date().toISOString().slice(0, 10)
 scopeActionOpen.value = true
}

const scopeActionTitle = computed(() => {
 if (scopeActionType.value === 'assign') return 'Atribuir Diretor'
 if (scopeActionType.value === 'replace') return 'Substituir Diretor'
 if (scopeActionType.value === 'clear') return 'Colocar turma sem Diretor'
 return 'Reativar Diretor da Turma'
})

async function submitScopeAction() {
 if (!auth.state.accessToken || !scopeTarget.value || !scopeActionRow.value?.class_group_id) return

 scopeActionSaving.value = true
 scopeActionError.value = ''
 success.value = ''
 error.value = ''
 try {
 const currentDirectorId = currentScopeActionDirectorId.value
 const action = scopeActionType.value
 const updated = await changeSuperDirectorGroupClassDirector(auth.state.accessToken, scopeTarget.value.id, {
 action,
 class_group_id: scopeActionRow.value.class_group_id,
 current_director_id: action === 'replace' || action === 'clear' ? currentDirectorId : null,
 new_director_id: action === 'assign' || action === 'replace' || action === 'reactivate' ? scopeActionForm.newDirectorId || null : null,
 reason: scopeActionForm.reason,
 note: scopeActionForm.note,
 effective_from: scopeActionForm.effectiveFrom,
 temporary_supervision: action === 'clear'
 })
 scopeTarget.value = updated
 selectedCourseIds.value = (updated.courses || []).map(course => course.id)
 const classRows: typeof selectedCourseClassRows.value = {}
 for (const course of updated.courses || []) {
 classRows[course.id] = []
 for (const assignment of course.year_director_assignments || []) {
 const yearValue = Number(assignment.curricular_year)
 if (!Number.isFinite(yearValue)) continue
 classRows[course.id].push({
 id: `${course.id}-${yearValue}-${assignment.class_group_id || assignment.class_group_code || classRows[course.id].length}`,
 curricular_year: yearValue,
 class_group_id: assignment.class_group_id || null,
 class_group_code: assignment.class_group_code || '',
 state: assignment.state || ((assignment.director_ids || []).length ? 'active' : 'never_assigned'),
 active_since: assignment.active_since || null,
 has_history: Boolean(assignment.has_history),
 requires_director_replacement: Boolean(assignment.requires_director_replacement),
 director_ids: [...(assignment.director_ids || [])].map(Number).filter(Number.isFinite)
 })
 }
 }
 selectedCourseClassRows.value = mergeCanonicalClassGroupRows(selectedCourseIds.value, classRows)
 success.value = 'Área de responsabilidade atualizado.'
 scopeActionOpen.value = false
 await loadGroups()
 } catch (caught) {
 scopeActionError.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar o Diretor da turma.')
 } finally {
 scopeActionSaving.value = false
 }
}

watch(
 () => [page.value, pageSize.value, filters.search, filters.active],
 async () => {
 await loadGroups()
 }
)

watch(
 () => [filters.search, filters.active],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 await loadSupportData()
 await loadGroups()
})
</script>

<template>
 <UDashboardPanel id="super-director-groups">
 <template #header>
 <UDashboardNavbar title="Governação transversal">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <SuperDirectorGovernanceNav />

 <UPageCard
 title="Coordenação de Curso"
 description="Gira áreas de coordenação por curso. As turmas e diretores responsáveis são geridos por ano letivo dentro de cada área."
 icon="i-lucide-sitemap"
 variant="subtle"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert color="info" variant="soft" icon="i-lucide-info" title="A área de coordenação é permanente e pertence a um curso. O ano letivo aplica-se às turmas e ao área de responsabilidade dos diretores." />
 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <div class="flex justify-end">
 <UButton label="Nova área de coordenação" icon="i-lucide-plus" @click="openCreate" />
 </div>

 <div class="grid gap-3 md:grid-cols-3">
 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome" />
 </UFormField>
 <UFormField label="Estado">
 <USelect v-model="filters.active" :items="activeOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="pageSize" :items="pageSizeOptions" />
 </UFormField>
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[520px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[34%] px-4 py-3 text-left font-medium text-toned">Coordenação</th>
 <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="4" class="px-4 py-6 text-center text-toned">A carregar áreas de coordenação...</td>
 </tr>
 <tr v-else-if="items.length === 0">
 <td colspan="4" class="px-4 py-6 text-center text-toned">Não existem áreas de coordenação para apresentar.</td>
 </tr>
 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3 font-medium text-highlighted">
 <TableText :value="item.name" />
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="courseListLabel(item)" />
 </td>
 <td class="px-4 py-3 text-toned">{{ item.is_active ? 'Ativa' : 'Inativa' }}</td>
 <td class="px-4 py-3">
 <div class="flex flex-nowrap items-center gap-1.5">
 <TableActionButton label="Editar coordenação" icon="i-lucide-pencil" @click="openEdit(item)" />
 <TableActionButton label="Configurar diretores por turma" icon="i-lucide-users" @click="router.push(`/super-director/groups/${item.id}/class-directors`)" />
 <TableActionButton label="Pesos da avaliação" icon="i-lucide-sliders-horizontal" @click="openPolicy(item)" />
 <TableActionButton
 :label="item.is_active ? 'Desativar área' : 'Ativar área'"
 :icon="item.is_active ? 'i-lucide-circle-pause' : 'i-lucide-circle-play'"
 :color="item.is_active ? 'warning' : 'success'"
 @click="toggleActive(item)"
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} área(s) de coordenação encontrada(s).
 </p>

 <UPagination
 :page="page"
 :items-per-page="pageSize"
 :total="total"
 :sibling-count="1"
 show-edges
 @update:page="page = $event"
 />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-model:open="formOpen"
 :title="formMode === 'create' ? 'Nova área de coordenação' : 'Editar área de coordenação'"
 :description="formMode === 'create'
 ? 'Crie uma área de coordenação permanente para um curso. As turmas e diretores responsáveis são geridos por ano letivo no detalhe da área.'
 : 'Atualize o nome, a descrição, o estado e os cursos associados desta área.'"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="formError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="formError"
 />
 <UFormField
 label="Nome da área"
 help="Escolha um nome simples que ajude a identificar esta área."
 >
 <UInput v-model="form.name" placeholder="Ex.: Coordenação de Informática" />
 </UFormField>
 <UFormField
 v-if="formMode === 'create'"
 label="Curso"
 help="Cada área de coordenação pertence a um único curso de forma permanente."
 >
 <USelect
 v-model="form.course_id"
 :items="formCourseOptions"
 placeholder="Selecionar curso"
 />
 </UFormField>
 <UFormField
 v-else
 label="Cursos associados"
 help="Remover cursos com responsabilidades ou histórico ativo será bloqueado."
 >
 <USelectMenu
 v-model="form.course_ids"
 :items="editCourseOptions"
 value-key="id"
 label-key="label"
 :filter-fields="['search', 'label', 'code']"
 :search-input="{ placeholder: 'Pesquisar curso ou sigla' }"
 multiple
 placeholder="Selecionar cursos associados"
 class="w-full"
 >
 <template #default>
 <span class="block truncate text-left">{{ selectedEditCoursesSummary }}</span>
 </template>
 <template #item-label="{ item }">
 <div class="flex min-w-0 items-center gap-2">
 <span class="truncate">{{ item.label }}</span>
 <span v-if="item.code" class="shrink-0 text-xs text-toned">({{ item.code }})</span>
 </div>
 </template>
 </USelectMenu>
 </UFormField>
 <UFormField
 label="Descrição"
 help="Opcional. Pode usar este campo para indicar o objetivo desta área."
 >
 <UTextarea v-model="form.description" :rows="4" placeholder="Ex.: Área usada para acompanhar cursos com coordenação comum." />
 </UFormField>
 <label class="flex items-center gap-3 rounded-lg border border-default px-3 py-2 text-sm">
 <input v-model="form.is_active" type="checkbox" class="size-4">
 <span>Área ativa</span>
 </label>
 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="formOpen = false" />
 <UButton :label="formMode === 'create' ? 'Criar área' : 'Guardar alterações'" :loading="saving" @click="saveForm" />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="scopeOpen"
 title="Diretores por turma"
 description="Defina o diretor responsável por turma dentro do ano letivo selecionado."
 :ui="{ content: 'sm:max-w-4xl' }"
 >
 <template #body>
 <div class="space-y-5">
 <div class="rounded-lg border border-default px-4 py-3">
 <p class="text-sm font-medium text-highlighted">
 {{ scopeCourseLabel }}
 </p>
 <p class="mt-1 text-sm text-toned">
 As turmas são criadas previamente na página Turmas. Esta área só gere o área de responsabilidade dessas turmas.
 </p>
 </div>

 <div class="flex flex-wrap items-center gap-2 text-sm">
 <span class="font-medium text-highlighted">Ano letivo em gestão:</span>
 <UBadge color="primary" variant="soft" :label="activeSchoolYearCode || '—'" />
 </div>

 <div v-if="selectedCourses.length === 0" class="rounded-lg border border-dashed border-default px-4 py-8 text-center text-sm text-toned">
 Esta área ainda não tem curso associado.
 </div>

 <div v-else class="space-y-3">
 <UAlert
 v-if="directorChoices.length === 0"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 title="Não existem Diretores disponíveis para este curso."
 description="Associe primeiro o Diretor ao curso em Diretores de Curso. Depois volte aqui para atribuir a turma."
 />

 <div
 v-for="course in selectedCourses"
 :key="`years-${course.id}`"
 class="rounded-lg border border-default px-3 py-3"
 >
 <div class="flex flex-wrap items-center justify-between gap-2">
 <p class="text-sm font-medium text-highlighted">
 {{ course.code ? `${course.name} (${course.code})` : course.name }}
 </p>
 <UBadge color="neutral" variant="soft" label="Responsabilidade por turma" />
 </div>
 <div class="mt-3 rounded-md border border-default">
 <div v-if="classRowsForCourse(course.id).length === 0" class="px-4 py-8 text-center text-sm text-toned">
 Não existem turmas criadas para este curso e ano letivo. Crie primeiro as turmas.
 </div>
 <div
 v-for="row in classRowsForCourse(course.id)"
 :key="row.id"
 class="border-b border-default px-4 py-4 last:border-b-0"
 >
 <div class="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
 <div class="grid gap-3 sm:grid-cols-[110px_110px_minmax(0,1fr)] lg:min-w-[430px]">
 <div>
 <p class="text-xs font-medium uppercase tracking-wide text-toned">Ano</p>
 <p class="text-sm text-highlighted">
 {{ curricularYearOptions.find(year => year.value === row.curricular_year)?.label || `${row.curricular_year}.º ano` }}
 </p>
 </div>
 <div>
 <p class="text-xs font-medium uppercase tracking-wide text-toned">Turma</p>
 <p class="text-sm font-medium text-highlighted">{{ row.class_group_code }}</p>
 </div>
 <div class="min-w-0">
 <p class="text-xs font-medium uppercase tracking-wide text-toned">Diretor responsável</p>
 <div class="mt-1 flex max-w-full flex-wrap items-center gap-2">
 <UBadge
 v-if="row.director_ids.length"
 color="success"
 variant="soft"
 :label="directorLabel(row.director_ids[0])"
 />
 <UBadge
 v-else-if="row.state === 'unassigned_standby'"
 color="warning"
 variant="soft"
 label="Sem Diretor ativo"
 />
 <UBadge
 v-else
 color="neutral"
 variant="soft"
 label="Sem Diretor atribuído"
 />
 </div>
 <p v-if="row.director_ids.length && row.active_since" class="mt-1 text-xs text-toned">
 Ativo desde {{ formatDate(row.active_since) }}
 </p>
 <p v-if="!row.director_ids.length" class="mt-1 text-xs text-toned">
 {{ row.state === 'unassigned_standby' ? 'Supervisão temporária pelo Super Diretor.' : 'Aguardando estágio inicial.' }}
 </p>
 </div>
 </div>
 <div class="flex flex-wrap items-center gap-2 lg:justify-end">
 <UButton
 v-if="row.director_ids.length"
 size="xs"
 color="neutral"
 variant="subtle"
 label="Substituir"
 @click="openScopeAction('replace', row)"
 />
 <UButton
 v-if="row.director_ids.length"
 size="xs"
 color="warning"
 variant="soft"
 label="Colocar sem DC"
 @click="openScopeAction('clear', row)"
 />
 <UButton
 v-if="!row.director_ids.length && row.state === 'never_assigned'"
 size="xs"
 color="primary"
 variant="soft"
 label="Atribuir Diretor"
 @click="openScopeAction('assign', row)"
 />
 <UButton
 v-if="!row.director_ids.length && row.state === 'unassigned_standby'"
 size="xs"
 color="primary"
 variant="soft"
 label="Reativar/Atribuir"
 @click="openScopeAction('reactivate', row)"
 />
 <UButton
 v-if="row.has_history"
 size="xs"
 color="neutral"
 variant="ghost"
 label="Histórico"
 disabled
 />
 </div>
 </div>
 </div>
 </div>
 </div>
 </div>

 <div class="flex justify-end gap-2">
 <UButton label="Fechar" color="neutral" variant="subtle" @click="scopeOpen = false" />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="scopeActionOpen"
 :title="scopeActionTitle"
 description="Registe a alteração da responsabilidade por turma."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="scopeActionError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="scopeActionError"
 />

 <div class="rounded-lg border border-default px-4 py-3 text-sm">
 <div class="grid gap-2 sm:grid-cols-2">
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Turma</p>
 <p class="font-medium text-highlighted">{{ scopeActionRow?.class_group_code || '—' }}</p>
 </div>
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">{{ currentScopeActionDirectorId ? 'Diretor atual' : 'Estado atual' }}</p>
 <p class="font-medium text-highlighted">
 {{ currentScopeActionDirectorId ? directorLabel(currentScopeActionDirectorId) : scopeActionRow?.state === 'never_assigned' ? 'Sem Diretor atribuído' : 'Sem Diretor ativo' }}
 </p>
 </div>
 </div>
 </div>

 <UAlert
 v-if="scopeActionType === 'clear'"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 title="A supervisão ficará temporariamente pelo Super Diretor."
 description="Use esta opção quando não existe substituto imediato. A turma fica sinalizada como sem Diretor de Curso ativo."
 />

 <UFormField
 v-if="scopeActionType === 'assign'"
 label="Diretor a atribuir"
 required
 >
 <USelectMenu
 v-model="scopeActionForm.newDirectorId"
 :items="directorChoices"
 value-key="id"
 label-key="label"
 :filter-fields="['search', 'label', 'email']"
 :search-input="{ placeholder: 'Pesquisar diretor' }"
 placeholder="Selecionar Diretor"
 />
 </UFormField>

 <UFormField
 v-if="scopeActionType === 'replace'"
 label="Novo Diretor"
 required
 >
 <USelectMenu
 v-model="scopeActionForm.newDirectorId"
 :items="scopeActionDirectorOptions"
 value-key="id"
 label-key="label"
 :filter-fields="['search', 'label', 'email']"
 :search-input="{ placeholder: 'Pesquisar diretor' }"
 placeholder="Selecionar Diretor"
 />
 </UFormField>

 <UFormField
 v-if="scopeActionType === 'reactivate'"
 label="Diretor a atribuir"
 required
 >
 <USelectMenu
 v-model="scopeActionForm.newDirectorId"
 :items="directorChoices"
 value-key="id"
 label-key="label"
 :filter-fields="['search', 'label', 'email']"
 :search-input="{ placeholder: 'Pesquisar diretor' }"
 placeholder="Selecionar Diretor"
 />
 </UFormField>

 <div class="grid gap-4 sm:grid-cols-2">
 <UFormField v-if="scopeActionType === 'replace' || scopeActionType === 'clear'" label="Motivo" required>
 <USelect
 v-model="scopeActionForm.reason"
 :items="operationalReasonOptions"
 placeholder="Selecionar motivo"
 />
 </UFormField>
 <UFormField label="Data efetiva" required>
 <UInput v-model="scopeActionForm.effectiveFrom" type="date" />
 </UFormField>
 </div>

 <UFormField v-if="scopeActionType === 'replace' || scopeActionType === 'clear'" label="Nota">
 <UTextarea
 v-model="scopeActionForm.note"
 :rows="4"
 placeholder="Nota opcional sobre esta alteração."
 />
 </UFormField>

 <UFormField v-else label="Nota">
 <UTextarea
 v-model="scopeActionForm.note"
 :rows="3"
 placeholder="Nota opcional."
 />
 </UFormField>

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="scopeActionOpen = false" />
 <UButton
 :label="scopeActionType === 'assign' ? 'Atribuir Diretor' : scopeActionType === 'clear' ? 'Colocar sem DC' : scopeActionType === 'replace' ? 'Substituir Diretor' : 'Reativar Diretor'"
 :loading="scopeActionSaving"
 @click="submitScopeAction"
 />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="policyOpen"
 title="Pesos da avaliação"
 description="Configure os parâmetros da avaliação final para este curso, no ano letivo ativo."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="policyError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="policyError"
 />
 <UAlert
 v-if="policySuccess"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="policySuccess"
 />

 <div v-if="policyLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
 A carregar política de avaliação final...
 </div>

 <template v-else>
 <div class="grid gap-4 md:grid-cols-2">
 <UFormField label="Curso">
 <UInput :model-value="policyCourseLabel" disabled />
 </UFormField>
 <UFormField label="Ano letivo">
 <UInput :model-value="policySchoolYearLabel" disabled />
 </UFormField>
 </div>

 <div class="grid gap-4 md:grid-cols-2">
 <UFormField label="Peso Atitudes">
 <UInput
 :model-value="policyForm.attitudesWeight"
 type="number"
 min="0"
 max="100"
 step="0.01"
 placeholder="40"
 @update:model-value="syncPolicyWeights('attitudes', $event)"
 />
 </UFormField>
 <UFormField label="Peso Conhecimentos e Capacidades">
 <UInput
 :model-value="policyForm.knowledgeWeight"
 type="number"
 min="0"
 max="100"
 step="0.01"
 placeholder="60"
 @update:model-value="syncPolicyWeights('knowledge', $event)"
 />
 </UFormField>
 </div>

 <div class="grid gap-3 text-sm md:grid-cols-3">
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3">
 <p class="font-medium text-highlighted">Total configurado</p>
 <p class="mt-2 text-toned">{{ policyTotalLabel }}</p>
 </div>
 <div class="rounded-lg border border-default bg-default/40 px-4 py-3 md:col-span-2">
 <p class="font-medium text-highlighted">Estado atual</p>
 <p class="mt-2 text-toned">
 {{ policyHasActiveConfig ? 'Política ativa para este curso e ano letivo.' : 'Sem política ativa. O fallback atual é 40% / 60%, mas pode criar uma política agora.' }}
 </p>
 </div>
 </div>

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="policyOpen = false" />
 <UButton
 label="Desativar"
 color="neutral"
 variant="outline"
 :disabled="!policyHasActiveConfig || policySaving"
 @click="deactivatePolicy"
 />
 <UButton label="Guardar" :loading="policySaving" @click="savePolicy" />
 </div>
 </template>
 </div>
 </template>
 </UModal>
</template>
