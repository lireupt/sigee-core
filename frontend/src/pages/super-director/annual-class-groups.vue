<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import SuperDirectorGovernanceNav from '../../components/super-director/SuperDirectorGovernanceNav.vue'
import { useAuthStore } from '../../stores/auth'
import {
  confirmSuperDirectorAnnualClassGroupPreparation,
  createSuperDirectorClassGroup,
  createSuperDirectorTurma,
  fetchAvailableSchoolYears,
  fetchCurricularYears,
  fetchSuperDirectorAnnualClassGroupSchoolYear,
  fetchSuperDirectorAnnualClassGroupSchoolYears,
  fetchSuperDirectorCourses,
  fetchSuperDirectorTurmaHistory,
  fetchSuperDirectorTurmas,
  previewSuperDirectorAnnualClassGroupPreparation,
  summarizeSuperDirectorError,
  updateSuperDirectorClassGroup,
  type CurricularYearOption,
  type SuperDirectorAnnualClassGroupSchoolYear,
  type SuperDirectorClassGroup,
  type SuperDirectorCourse,
  type SuperDirectorPlacementPreparationPreview,
  type SuperDirectorPlacementSuggestion,
  type SuperDirectorTurma,
  type SuperDirectorTurmaOccurrence
} from '../../utils/superDirector'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { withLoading } = useLoading()

const schoolYearId = computed(() => String(route.params.schoolYearId || ''))
const isDetail = computed(() => Boolean(schoolYearId.value))

const years = ref<SuperDirectorAnnualClassGroupSchoolYear[]>([])
const selectedYear = ref<SuperDirectorAnnualClassGroupSchoolYear | null>(null)
const schoolYears = ref<Array<{ id?: number, code?: string }>>([])
const courses = ref<SuperDirectorCourse[]>([])
const curricularYears = ref<CurricularYearOption[]>([])
const placements = ref<SuperDirectorClassGroup[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')

const filters = reactive({ search: '', course_id: 0, curricular_year: 0, active: '1' })
const overviewFilters = reactive({ search: '', status: 'all', director_state: 'all' })
const overviewPage = ref(1)
const overviewPageSize = ref(10)
const placementPage = ref(1)
const placementPageSize = ref(10)
const placementModalOpen = ref(false)
const placementModalMode = ref<'create' | 'edit'>('create')
const placementModalError = ref('')
const placementTarget = ref<SuperDirectorClassGroup | null>(null)
const placementForm = reactive({
  school_year: undefined as number | undefined,
  course: undefined as number | undefined,
  turma: undefined as number | undefined,
  curricular_year: undefined as number | undefined,
  is_active: true
})
const placementFormTurmas = ref<SuperDirectorTurma[]>([])
const turmaHistoryOpen = ref(false)
const turmaHistoryTitle = ref('')
const turmaHistoryLoading = ref(false)
const turmaHistoryItems = ref<SuperDirectorTurmaOccurrence[]>([])

const wizardOpen = ref(false)
const wizardStep = ref<1 | 2 | 3>(1)
const wizardLoading = ref(false)
const wizardSaving = ref(false)
const wizardError = ref('')
const wizardTargetId = ref<number | undefined>(undefined)
const wizardPreview = ref<SuperDirectorPlacementPreparationPreview | null>(null)
type WizardRow = SuperDirectorPlacementSuggestion & {
  selected: boolean
  edit_curricular_year: number | undefined
  edit_turma_id: number
}
const wizardRows = ref<WizardRow[]>([])
const wizardExtraCourseId = ref<number | undefined>(undefined)
const wizardExtraTurmaCode = ref('')
const wizardExtraCurricularYear = ref<number | undefined>(undefined)
const wizardExtras = ref<Array<{ course_id: number, course_name?: string, turma_code: string, curricular_year: number }>>([])
const wizardSummary = ref<null | { created: number, skipped: number, errors: number }>(null)

const courseOptions = computed(() => courses.value.map(item => ({ label: item.code ? `${item.name} (${item.code})` : item.name, value: item.id })))
const curricularYearOptions = computed(() => curricularYears.value.map(item => ({ label: item.label || `${item.value}.º ano`, value: item.value })))
const schoolYearOptions = computed(() => schoolYears.value.map(item => ({ label: item.code || 'Ano letivo', value: Number(item.id || 0) })).filter(item => item.value > 0))
const targetSchoolYearOptions = computed(() => schoolYearOptions.value.filter(item => item.value !== Number(schoolYearId.value)))
const placementFormTurmaOptions = computed(() => placementFormTurmas.value.filter(t => t.is_active !== false).map(t => ({ label: t.label ? `${t.label} (${t.code})` : t.code, value: t.id })))
const wizardPlacementCount = computed(() => wizardRows.value.filter(r => r.selected && !r.terminal && !r.existing_target_placement_id).length + wizardExtras.value.length)
const pageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]
const overviewStatusOptions = [
  { label: 'Todos os estados', value: 'all' },
  { label: 'Planeado', value: 'planned' },
  { label: 'Ativo', value: 'active' },
  { label: 'Fechado', value: 'closed' }
]
const overviewDirectorStateOptions = [
  { label: 'Todos', value: 'all' },
  { label: 'Com diretores atribuídos', value: 'with_directors' },
  { label: 'Com turmas sem diretor', value: 'missing_directors' }
]
const filteredYears = computed(() => {
  const query = overviewFilters.search.trim().toLowerCase()
  return years.value.filter((item) => {
    if (overviewFilters.status !== 'all' && String(item.status || '').toLowerCase() !== overviewFilters.status) return false
    if (overviewFilters.director_state === 'with_directors' && !Number(item.assigned_director_count || 0)) return false
    if (overviewFilters.director_state === 'missing_directors' && !Number(item.missing_director_count || 0)) return false
    if (!query) return true
    return [item.code, yearStatusLabel(item.status)].join(' ').toLowerCase().includes(query)
  })
})
const overviewTotalPages = computed(() => Math.max(1, Math.ceil(filteredYears.value.length / overviewPageSize.value)))
const paginatedYears = computed(() => {
  const safePage = Math.min(overviewPage.value, overviewTotalPages.value)
  const start = (safePage - 1) * overviewPageSize.value
  return filteredYears.value.slice(start, start + overviewPageSize.value)
})
const placementTotalPages = computed(() => Math.max(1, Math.ceil(placements.value.length / placementPageSize.value)))
const paginatedPlacements = computed(() => {
  const safePage = Math.min(placementPage.value, placementTotalPages.value)
  const start = (safePage - 1) * placementPageSize.value
  return placements.value.slice(start, start + placementPageSize.value)
})

function yearStatusLabel(value?: string) {
  const labels: Record<string, string> = { planned: 'Planeado', active: 'Ativo', closed: 'Fechado' }
  return labels[String(value || '').toLowerCase()] || value || '—'
}

async function loadSupportData() {
  if (!auth.state.accessToken) return
  const [yearItems, courseResponse, curricularItems] = await Promise.all([
    fetchAvailableSchoolYears(auth.state.accessToken),
    fetchSuperDirectorCourses(auth.state.accessToken, { active: '1', page_size: 500 }),
    fetchCurricularYears(auth.state.accessToken)
  ])
  schoolYears.value = yearItems
  courses.value = courseResponse.items
  curricularYears.value = curricularItems
}

async function loadOverview() {
  if (!auth.state.accessToken) return
  loading.value = true
  error.value = ''
  try {
    const response = await fetchSuperDirectorAnnualClassGroupSchoolYears(auth.state.accessToken)
    years.value = response.items
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as turmas dos anos letivos.')
  } finally {
    loading.value = false
  }
}

async function loadDetail() {
  if (!auth.state.accessToken || !schoolYearId.value) return
  loading.value = true
  error.value = ''
  try {
    const response = await fetchSuperDirectorAnnualClassGroupSchoolYear(auth.state.accessToken, schoolYearId.value, {
      search: filters.search || undefined,
      course_id: filters.course_id || undefined,
      curricular_year: filters.curricular_year || undefined,
      active: filters.active !== 'all' ? filters.active : undefined
    })
    selectedYear.value = response.school_year
    placements.value = response.class_groups
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as turmas deste ano letivo.')
  } finally {
    loading.value = false
  }
}

async function refreshPlacementFormTurmas(courseId?: number) {
  if (!auth.state.accessToken || !courseId) {
    placementFormTurmas.value = []
    return
  }
  const response = await fetchSuperDirectorTurmas(auth.state.accessToken, { course_id: courseId, active: '1', page_size: 500 })
  placementFormTurmas.value = response.items
}

function resetPlacementForm() {
  placementForm.school_year = Number(schoolYearId.value)
  placementForm.course = courseOptions.value[0]?.value
  placementForm.turma = undefined
  placementForm.curricular_year = curricularYearOptions.value[0]?.value
  placementForm.is_active = true
  void refreshPlacementFormTurmas(placementForm.course)
}

function openPlacementCreate() {
  placementModalMode.value = 'create'
  placementTarget.value = null
  placementModalError.value = ''
  resetPlacementForm()
  placementModalOpen.value = true
}

function openPlacementEdit(item: SuperDirectorClassGroup) {
  placementModalMode.value = 'edit'
  placementTarget.value = item
  placementModalError.value = ''
  placementForm.school_year = Number(item.school_year || schoolYearId.value)
  placementForm.course = Number(item.course || 0) || undefined
  placementForm.turma = item.turma ? Number(item.turma) : undefined
  placementForm.curricular_year = Number(item.curricular_year)
  placementForm.is_active = item.is_active !== false
  void refreshPlacementFormTurmas(placementForm.course)
  placementModalOpen.value = true
}

async function savePlacement() {
  if (!auth.state.accessToken) return
  placementModalError.value = ''
  if (!placementForm.school_year || !placementForm.course || !placementForm.curricular_year || !placementForm.turma) {
    placementModalError.value = 'Selecione o curso, ano de escolaridade e turma base.'
    return
  }
  saving.value = true
  success.value = ''
  const payload: Record<string, unknown> = {
    school_year: placementForm.school_year,
    course: placementForm.course,
    curricular_year: placementForm.curricular_year,
    turma: placementForm.turma,
    is_active: placementForm.is_active
  }
  try {
    await withLoading('A guardar turma do ano letivo...', async () => {
      if (placementModalMode.value === 'create') {
        await createSuperDirectorClassGroup(auth.state.accessToken as string, payload)
        success.value = 'Turma criada para este ano letivo.'
      } else if (placementTarget.value) {
        await updateSuperDirectorClassGroup(auth.state.accessToken as string, placementTarget.value.id, payload)
        success.value = 'Turma atualizada.'
      }
      placementModalOpen.value = false
      await loadDetail()
    })
  } catch (caught) {
    placementModalError.value = summarizeSuperDirectorError(caught, 'Não foi possível guardar a turma.')
  } finally {
    saving.value = false
  }
}

async function togglePlacementActive(item: SuperDirectorClassGroup) {
  if (!auth.state.accessToken) return
  try {
    await updateSuperDirectorClassGroup(auth.state.accessToken, item.id, { is_active: item.is_active === false })
    success.value = item.is_active === false ? 'Turma reativada.' : 'Turma desativada.'
    await loadDetail()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar a turma.')
  }
}

async function openPlacementHistory(item: SuperDirectorClassGroup) {
  if (!auth.state.accessToken || !item.turma) return
  turmaHistoryTitle.value = placementTurmaLabel(item)
  turmaHistoryLoading.value = true
  turmaHistoryItems.value = []
  turmaHistoryOpen.value = true
  try {
    const response = await fetchSuperDirectorTurmaHistory(auth.state.accessToken, item.turma)
    turmaHistoryItems.value = response.occurrences
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o histórico da turma.')
    turmaHistoryOpen.value = false
  } finally {
    turmaHistoryLoading.value = false
  }
}

function openWizard() {
  wizardOpen.value = true
  wizardStep.value = 1
  wizardError.value = ''
  wizardPreview.value = null
  wizardRows.value = []
  wizardExtras.value = []
  wizardSummary.value = null
  wizardTargetId.value = targetSchoolYearOptions.value[0]?.value
}

async function loadWizardPreview() {
  if (!auth.state.accessToken || !wizardTargetId.value) {
    wizardError.value = 'Selecione o ano letivo de destino.'
    return
  }
  wizardLoading.value = true
  wizardError.value = ''
  try {
    const response = await previewSuperDirectorAnnualClassGroupPreparation(auth.state.accessToken, {
      source_school_year_id: Number(schoolYearId.value),
      target_school_year_id: wizardTargetId.value
    })
    wizardPreview.value = response
    wizardRows.value = response.suggestions.map(item => ({
      ...item,
      selected: !item.terminal && !item.existing_target_placement_id,
      edit_curricular_year: item.suggested_curricular_year ?? undefined,
      edit_turma_id: item.turma_id
    }))
    wizardStep.value = 2
  } catch (caught) {
    wizardError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as sugestões.')
  } finally {
    wizardLoading.value = false
  }
}

function addWizardExtra() {
  if (!wizardExtraCourseId.value || !wizardExtraTurmaCode.value.trim() || !wizardExtraCurricularYear.value) {
    wizardError.value = 'Indique curso, código e ano de escolaridade para a turma adicional.'
    return
  }
  wizardExtras.value.push({
    course_id: wizardExtraCourseId.value,
    course_name: courseOptions.value.find(c => c.value === wizardExtraCourseId.value)?.label,
    turma_code: wizardExtraTurmaCode.value.trim().toUpperCase(),
    curricular_year: wizardExtraCurricularYear.value
  })
  wizardExtraTurmaCode.value = ''
  wizardError.value = ''
}

async function confirmWizard() {
  if (!auth.state.accessToken || !wizardTargetId.value) return
  wizardSaving.value = true
  wizardError.value = ''
  const placements: Array<{ turma_id: number, course_id?: number, curricular_year: number }> = []
  for (const row of wizardRows.value) {
    if (!row.selected || row.terminal || row.existing_target_placement_id || !row.edit_curricular_year) continue
    placements.push({ turma_id: row.edit_turma_id, course_id: row.course_id, curricular_year: row.edit_curricular_year })
  }
  for (const extra of wizardExtras.value) {
    try {
      const turma = await createSuperDirectorTurma(auth.state.accessToken, { course: extra.course_id, code: extra.turma_code, label: extra.turma_code, is_active: true })
      placements.push({ turma_id: turma.id, course_id: extra.course_id, curricular_year: extra.curricular_year })
    } catch (caught) {
      wizardError.value = summarizeSuperDirectorError(caught, `Não foi possível criar a turma ${extra.turma_code}.`)
    }
  }
  if (!placements.length) {
    wizardSaving.value = false
    if (!wizardError.value) wizardError.value = 'Selecione pelo menos uma turma para criar.'
    return
  }
  try {
    const response = await confirmSuperDirectorAnnualClassGroupPreparation(auth.state.accessToken, {
      source_school_year_id: Number(schoolYearId.value),
      target_school_year_id: wizardTargetId.value,
      placements
    })
    wizardSummary.value = { created: response.created_count, skipped: response.skipped_count, errors: response.error_count }
    wizardStep.value = 3
    await loadOverview()
  } catch (caught) {
    wizardError.value = summarizeSuperDirectorError(caught, 'Não foi possível criar as turmas para o novo ano letivo.')
  } finally {
    wizardSaving.value = false
  }
}

function placementCourseLabel(item: SuperDirectorClassGroup) {
  return item.course_code ? `${item.course_name} (${item.course_code})` : item.course_name || '—'
}
function compactCourseLabel(item: SuperDirectorClassGroup) {
  return item.course_code || item.course_name || '—'
}
function placementTurmaLabel(item: SuperDirectorClassGroup) {
  if (item.turma_label && item.turma_label !== item.turma_code) return `${item.turma_label} · ${item.turma_code}`
  return item.turma_code || '—'
}
function placementStatusLabel(item: SuperDirectorClassGroup) {
  return item.is_active === false ? 'Inativa' : 'Ativa'
}
function placementDirectorLabel(item: SuperDirectorClassGroup) {
  return item.current_director?.full_name || item.current_director?.email || '—'
}

watch(() => schoolYearId.value, async () => {
  if (isDetail.value) await loadDetail()
  else await loadOverview()
})
watch(() => [filters.search, filters.course_id, filters.curricular_year, filters.active], () => {
  placementPage.value = 1
  if (isDetail.value) void loadDetail()
})
watch(() => [overviewFilters.search, overviewFilters.status, overviewFilters.director_state, overviewPageSize.value], () => {
  overviewPage.value = 1
})
watch(overviewTotalPages, total => {
  if (overviewPage.value > total) overviewPage.value = total
})
watch(() => placementPageSize.value, () => {
  placementPage.value = 1
})
watch(placementTotalPages, total => {
  if (placementPage.value > total) placementPage.value = total
})
watch(() => placementForm.course, course => { void refreshPlacementFormTurmas(course) })

onMounted(async () => {
  await loadSupportData()
  if (isDetail.value) await loadDetail()
  else await loadOverview()
})
</script>

<template>
  <UDashboardPanel id="super-director-annual-class-groups">
    <template #header>
      <UDashboardNavbar :title="isDetail ? `Turmas de ${selectedYear?.code || ''}` : 'Turmas do ano letivo'">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-4">
        <SuperDirectorGovernanceNav />

        <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
        <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

        <div v-if="!isDetail" class="space-y-4">
          <div class="grid gap-3 lg:grid-cols-[minmax(260px,1fr)_180px_230px_160px]">
            <UFormField label="Pesquisar">
              <UInput v-model="overviewFilters.search" icon="i-lucide-search" placeholder="Ano letivo" />
            </UFormField>
            <UFormField label="Estado">
              <USelect v-model="overviewFilters.status" :items="overviewStatusOptions" />
            </UFormField>
            <UFormField label="Diretores">
              <USelect v-model="overviewFilters.director_state" :items="overviewDirectorStateOptions" />
            </UFormField>
            <UFormField label="Linhas por página">
              <USelect v-model="overviewPageSize" :items="pageSizeOptions" />
            </UFormField>
          </div>
          <div class="rounded-lg border border-default">
            <table class="w-full table-fixed divide-y divide-default text-sm">
              <colgroup>
                <col class="w-[16%]">
                <col class="w-[13%]">
                <col class="w-[11%]">
                <col class="w-[11%]">
                <col class="w-[11%]">
                <col class="w-[13%]">
                <col class="w-[13%]">
                <col class="w-[12%]">
              </colgroup>
              <thead class="bg-elevated/50">
                <tr>
                  <th class="px-3 py-3 text-left font-medium text-toned">Ano letivo</th>
                  <th class="px-3 py-3 text-left font-medium text-toned">Estado</th>
                  <th class="px-3 py-3 text-left font-medium text-toned">Turmas</th>
                  <th class="px-3 py-3 text-left font-medium text-toned">Cursos</th>
                  <th class="px-3 py-3 text-left font-medium text-toned">Estudantes</th>
                  <th class="px-3 py-3 text-left font-medium text-toned">Diretores atribuídos</th>
                  <th class="px-3 py-3 text-left font-medium text-toned">Turmas sem diretor</th>
                  <th class="px-3 py-3 text-left font-medium text-toned">Ações</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-default">
                <tr v-if="loading">
                  <td colspan="8" class="px-3 py-6 text-center text-toned">A carregar anos letivos...</td>
                </tr>
                <tr v-else-if="years.length === 0">
                  <td colspan="8" class="px-3 py-6 text-center text-toned">Não existem anos letivos para apresentar.</td>
                </tr>
                <tr v-else-if="filteredYears.length === 0">
                  <td colspan="8" class="px-3 py-6 text-center text-toned">Não existem anos letivos para os filtros selecionados.</td>
                </tr>
                <tr v-for="item in paginatedYears" v-else :key="item.id">
                  <td class="px-3 py-3 font-medium">{{ item.code }}</td>
                  <td class="px-3 py-3"><UBadge color="neutral" variant="soft" :label="yearStatusLabel(item.status)" /></td>
                  <td class="px-3 py-3">{{ item.active_class_group_count ?? 0 }}</td>
                  <td class="px-3 py-3">{{ item.covered_course_count ?? 0 }}</td>
                  <td class="px-3 py-3">{{ item.student_count ?? 0 }}</td>
                  <td class="px-3 py-3">{{ item.assigned_director_count ?? 0 }}</td>
                  <td class="px-3 py-3">{{ item.missing_director_count ?? 0 }}</td>
                  <td class="px-3 py-3">
                    <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="router.push(`/super-director/annual-class-groups/${item.id}`)" />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="!loading && years.length" class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
            <p class="text-sm text-toned">{{ filteredYears.length }} ano(s) letivo(s) encontrado(s).</p>
            <UPagination
              :page="overviewPage"
              :items-per-page="overviewPageSize"
              :total="filteredYears.length"
              :sibling-count="1"
              show-edges
              @update:page="overviewPage = Math.min($event, overviewTotalPages)"
            />
          </div>
        </div>

        <div v-else class="space-y-4">
          <div class="flex flex-wrap items-end justify-between gap-3">
            <div class="grid flex-1 gap-3 md:grid-cols-[minmax(0,1fr)_220px_160px_140px_160px]">
              <UFormField label="Pesquisar">
                <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Curso, turma ou código" />
              </UFormField>
              <UFormField label="Curso">
                <USelect v-model="filters.course_id" class="w-full min-w-0" :items="[{ label: 'Todos', value: 0 }, ...courseOptions]" />
              </UFormField>
              <UFormField label="Ano de escolaridade">
                <USelect v-model="filters.curricular_year" class="w-full min-w-0" :items="[{ label: 'Todos', value: 0 }, ...curricularYearOptions]" />
              </UFormField>
              <UFormField label="Estado">
                <USelect v-model="filters.active" class="w-full min-w-0" :items="[{ label: 'Ativas', value: '1' }, { label: 'Inativas', value: '0' }, { label: 'Todas', value: 'all' }]" />
              </UFormField>
              <UFormField label="Linhas por página">
                <USelect v-model="placementPageSize" class="w-full min-w-0" :items="pageSizeOptions" />
              </UFormField>
            </div>
            <div class="flex flex-wrap gap-2">
              <UButton label="Voltar" icon="i-lucide-arrow-left" color="neutral" variant="subtle" @click="router.push('/super-director/annual-class-groups')" />
              <UButton label="Nova turma" icon="i-lucide-plus" @click="openPlacementCreate" />
              <UButton label="Preparar próximo ano letivo" icon="i-lucide-calendar-plus" color="primary" variant="soft" @click="openWizard" />
            </div>
          </div>

          <div class="divide-y divide-default rounded-lg border border-default text-sm">
            <div class="hidden grid-cols-[minmax(110px,1fr)_64px_minmax(110px,1fr)_80px_minmax(130px,1.1fr)_80px_minmax(220px,auto)] gap-3 bg-elevated/50 px-3 py-3 font-medium text-toned lg:grid">
              <span>Curso</span>
              <span>Ano</span>
              <span>Turma</span>
              <span>Estudantes</span>
              <span>Diretor de curso</span>
              <span>Estado</span>
              <span>Ações</span>
            </div>
            <div v-if="loading" class="px-3 py-6 text-center text-toned">A carregar turmas...</div>
            <div v-else-if="placements.length === 0" class="px-3 py-6 text-center text-toned">Ainda não existem turmas para este ano letivo.</div>
            <div
              v-for="item in paginatedPlacements"
              v-else
              :key="item.id"
              class="grid gap-3 px-3 py-3 lg:grid-cols-[minmax(110px,1fr)_64px_minmax(110px,1fr)_80px_minmax(130px,1.1fr)_80px_minmax(220px,auto)] lg:items-center"
            >
              <div class="min-w-0">
                <p class="truncate font-medium" :title="placementCourseLabel(item)">{{ compactCourseLabel(item) }}</p>
                <p class="truncate text-xs text-toned" :title="placementCourseLabel(item)">{{ item.course_name }}</p>
              </div>
              <div class="whitespace-nowrap">
                <span class="text-xs font-medium text-toned lg:hidden">Ano: </span>{{ item.curricular_year }}.º
              </div>
              <div class="min-w-0 text-toned">
                <span class="text-xs font-medium text-toned lg:hidden">Turma: </span>
                <span class="truncate" :title="placementTurmaLabel(item)">{{ placementTurmaLabel(item) }}</span>
              </div>
              <div class="whitespace-nowrap">
                <span class="text-xs font-medium text-toned lg:hidden">Estudantes: </span>{{ item.student_count ?? 0 }}
              </div>
              <div class="min-w-0 text-toned">
                <span class="text-xs font-medium text-toned lg:hidden">Diretor: </span>
                <span class="truncate" :title="placementDirectorLabel(item)">{{ placementDirectorLabel(item) }}</span>
              </div>
              <div>
                <UBadge :color="item.is_active === false ? 'error' : 'success'" variant="soft" :label="placementStatusLabel(item)" />
              </div>
              <div class="flex flex-wrap gap-2">
                <TableActionButton label="Ver histórico" icon="i-lucide-history" :disabled="!item.turma" @click="openPlacementHistory(item)" />
                <TableActionButton label="Editar turma" icon="i-lucide-pencil" @click="openPlacementEdit(item)" />
                <UButton
                  :label="item.is_active === false ? 'Reativar' : 'Desativar'"
                  :color="item.is_active === false ? 'success' : 'warning'"
                  variant="ghost"
                  size="sm"
                  @click="togglePlacementActive(item)"
                />
              </div>
            </div>
          </div>
          <div v-if="!loading && placements.length" class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
            <p class="text-sm text-toned">{{ placements.length }} turma(s) encontrada(s).</p>
            <UPagination
              :page="placementPage"
              :items-per-page="placementPageSize"
              :total="placements.length"
              :sibling-count="1"
              show-edges
              @update:page="placementPage = Math.min($event, placementTotalPages)"
            />
          </div>
        </div>
      </div>
    </template>
  </UDashboardPanel>

  <UModal v-model:open="placementModalOpen" :title="placementModalMode === 'create' ? 'Nova turma do ano letivo' : 'Editar turma do ano letivo'" :ui="{ content: 'sm:max-w-xl' }">
    <template #body>
      <div class="space-y-5">
        <UAlert v-if="placementModalError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="placementModalError" />

        <UAlert
          color="info"
          variant="soft"
          icon="i-lucide-info"
          title="O nome e o código são automáticos"
          description="A turma é identificada pela turma base e pelo ano de escolaridade. O nome apresentado ao aluno (ex.: 12.º INF-A) é construído a partir destas duas escolhas."
        />

        <div class="grid gap-3 md:grid-cols-2">
          <UFormField label="Curso">
            <USelect v-model="placementForm.course" class="w-full min-w-0" :items="courseOptions" />
          </UFormField>
          <UFormField label="Ano de escolaridade">
            <USelect v-model="placementForm.curricular_year" class="w-full min-w-0" :items="curricularYearOptions" />
          </UFormField>
          <UFormField label="Turma base" help="O molde reutilizado todos os anos letivos." class="md:col-span-2">
            <USelect v-model="placementForm.turma" class="w-full min-w-0" :items="placementFormTurmaOptions" placeholder="Selecionar turma base" />
          </UFormField>
          <UFormField label="Estado" class="md:col-span-2">
            <USwitch v-model="placementForm.is_active" label="Ativa neste ano letivo" />
          </UFormField>
        </div>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="placementModalOpen = false" />
          <UButton label="Guardar turma" :loading="saving" @click="savePlacement" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal v-model:open="turmaHistoryOpen" :title="`Histórico da turma — ${turmaHistoryTitle}`">
    <template #body>
      <div class="space-y-3">
        <p v-if="turmaHistoryLoading" class="text-toned text-sm">A carregar histórico...</p>
        <p v-else-if="turmaHistoryItems.length === 0" class="text-toned text-sm">Esta turma ainda não foi usada em nenhum ano letivo.</p>
        <ul v-else class="divide-y divide-default rounded-lg border border-default">
          <li v-for="occ in turmaHistoryItems" :key="occ.id" class="flex items-center justify-between gap-3 px-4 py-3 text-sm">
            <div class="min-w-0">
              <p class="font-medium text-highlighted">{{ occ.school_year_code }} · {{ occ.curricular_year }}.º ano</p>
              <p class="truncate text-xs text-toned" :title="`${occ.code} ${occ.label || ''}`">{{ occ.code }} {{ occ.label ? `— ${occ.label}` : '' }}</p>
            </div>
            <UBadge :color="occ.is_active === false ? 'error' : 'success'" variant="soft" :label="occ.is_active === false ? 'Inativa' : 'Ativa'" />
          </li>
        </ul>
      </div>
    </template>
  </UModal>

  <UModal v-model:open="wizardOpen" title="Preparar próximo ano letivo" :ui="{ content: 'sm:max-w-5xl' }">
    <template #body>
      <div class="space-y-4">
        <UAlert v-if="wizardError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="wizardError" />
        <div v-if="wizardStep === 1" class="space-y-3">
          <UFormField label="Ano letivo de destino">
            <USelect v-model="wizardTargetId" class="w-full min-w-0" :items="targetSchoolYearOptions" />
          </UFormField>
          <div class="flex justify-end gap-2">
            <UButton label="Cancelar" color="neutral" variant="subtle" @click="wizardOpen = false" />
            <UButton label="Pré-visualizar sugestões" icon="i-lucide-arrow-right" :loading="wizardLoading" @click="loadWizardPreview" />
          </div>
        </div>

        <div v-else-if="wizardStep === 2" class="space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-2 text-sm text-toned">
            <span>{{ wizardPreview?.suggestion_count || 0 }} turmas no ano atual · {{ wizardPlacementCount }} a criar no novo ano</span>
            <span>{{ wizardPreview?.source_school_year.code }} → {{ wizardPreview?.target_school_year.code }}</span>
          </div>

          <div class="divide-y divide-default rounded-lg border border-default">
            <div class="hidden grid-cols-[40px_minmax(0,1.5fr)_140px_minmax(140px,1fr)_120px] gap-3 bg-elevated/50 px-3 py-2 text-xs font-medium text-toned md:grid">
              <span />
              <span>Turma atual</span>
              <span>Ano destino</span>
              <span>Nome no novo ano</span>
              <span>Estado</span>
            </div>
            <div
              v-for="row in wizardRows"
              :key="row.source_placement_id"
              class="grid gap-3 px-3 py-3 text-sm md:grid-cols-[40px_minmax(0,1.5fr)_140px_minmax(140px,1fr)_120px] md:items-center"
              :class="row.terminal || row.existing_target_placement_id ? 'opacity-70' : ''"
            >
              <div class="flex items-center">
                <UCheckbox v-model="row.selected" :disabled="row.terminal || !!row.existing_target_placement_id" />
              </div>
              <div class="min-w-0">
                <p class="truncate font-medium" :title="row.source_code">{{ row.source_code }}</p>
                <p class="truncate text-xs text-toned" :title="row.course_name">
                  {{ row.course_code || row.course_name }} · {{ row.source_curricular_year }}.º · {{ row.turma_label || row.turma_code }} · {{ row.source_student_count ?? 0 }} estudante(s)
                </p>
              </div>
              <div>
                <USelect
                  v-if="!row.terminal && !row.existing_target_placement_id"
                  v-model="row.edit_curricular_year"
                  class="w-full min-w-0"
                  :items="curricularYearOptions"
                />
                <span v-else class="text-xs text-toned">—</span>
              </div>
              <div class="text-toned">
                <span v-if="!row.terminal && !row.existing_target_placement_id" class="truncate" :title="row.suggested_label">
                  {{ row.suggested_label || row.suggested_code || '—' }}
                </span>
                <span v-else class="text-xs text-toned">—</span>
              </div>
              <div>
                <UBadge v-if="row.terminal" color="warning" variant="soft" label="Finalista" />
                <UBadge v-else-if="row.existing_target_placement_id" color="info" variant="soft" label="Já existe" />
                <UBadge v-else color="success" variant="soft" label="Criar" />
              </div>
            </div>
          </div>

          <UPageCard title="Turmas adicionais" description="Use para divisões, junções ou turmas novas que não vêm do ano anterior. O código da turma base define o nome reutilizável (sem prefixo de ano)." icon="i-lucide-split" variant="subtle">
            <template #body>
              <div class="space-y-3">
                <div class="grid gap-3 md:grid-cols-[minmax(220px,1fr)_170px_170px_auto] md:items-end">
                  <UFormField label="Curso"><USelect v-model="wizardExtraCourseId" class="w-full min-w-0" :items="courseOptions" /></UFormField>
                  <UFormField label="Código da turma base" help="Ex.: INF-A"><UInput v-model="wizardExtraTurmaCode" placeholder="INF-A" /></UFormField>
                  <UFormField label="Ano de escolaridade"><USelect v-model="wizardExtraCurricularYear" class="w-full min-w-0" :items="curricularYearOptions" /></UFormField>
                  <UButton label="Adicionar" icon="i-lucide-plus" color="neutral" variant="soft" @click="addWizardExtra" />
                </div>
                <ul v-if="wizardExtras.length" class="divide-y divide-default rounded-lg border border-default">
                  <li v-for="(extra, index) in wizardExtras" :key="`${extra.course_id}-${extra.turma_code}-${extra.curricular_year}`" class="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                    <span>{{ extra.course_name }} · {{ extra.curricular_year }}.º · {{ extra.turma_code }}</span>
                    <UButton label="Remover" color="neutral" variant="ghost" size="xs" @click="wizardExtras.splice(index, 1)" />
                  </li>
                </ul>
              </div>
            </template>
          </UPageCard>

          <div class="flex justify-end gap-2">
            <UButton label="Voltar" color="neutral" variant="subtle" icon="i-lucide-arrow-left" @click="wizardStep = 1" />
            <UButton label="Criar turmas" icon="i-lucide-check" :loading="wizardSaving" @click="confirmWizard" />
          </div>
        </div>

        <div v-else class="space-y-4">
          <UAlert
            v-if="wizardSummary"
            :color="wizardSummary.errors ? 'warning' : 'success'"
            variant="soft"
            :icon="wizardSummary.errors ? 'i-lucide-circle-alert' : 'i-lucide-circle-check'"
            :title="wizardSummary.errors ? 'Concluído com avisos' : 'Turmas criadas para o novo ano letivo'"
            :description="`Criadas ${wizardSummary.created} · ignoradas ${wizardSummary.skipped} · erros ${wizardSummary.errors}.`"
          />
          <div class="flex justify-end">
            <UButton label="Fechar" @click="wizardOpen = false" />
          </div>
        </div>
      </div>
    </template>
  </UModal>
</template>
