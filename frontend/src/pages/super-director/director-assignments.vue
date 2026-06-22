<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import SuperDirectorGovernanceNav from '../../components/super-director/SuperDirectorGovernanceNav.vue'
import { fetchPlatformContext, type SchoolYear } from '../../utils/platformAdmin'
import { useAuthStore } from '../../stores/auth'
import {
  deactivateSuperDirectorDirector,
  fetchAllSuperDirectorCourses,
  fetchAvailableSchoolYears,
  fetchSuperDirectorDirectors,
  reactivateSuperDirectorDirector,
  saveSuperDirectorDirectorCourses,
  summarizeSuperDirectorError,
  type SuperDirectorCourse,
  type SuperDirectorDirector
} from '../../utils/superDirector'
import { getInstitutionConfig } from '../../composables/useInstitutionConfig'
import { institutionEmailPlaceholder } from '../../utils/institutionEmail'

type DirectorAssignmentRow = {
  directorId: number
  email: string
  fullName: string
  courses: Array<{ id: number, name?: string, code?: string }>
  isActive: boolean
  deactivatedAt?: string | null
  deactivationReason?: string
  deactivationNote?: string
  onboardingInterestSubmitted?: boolean
  preferredCourse?: { id?: number, name?: string, code?: string } | null
  preferredAreaText?: string
  onboardingNote?: string
  onboardingSubmittedAt?: string | null
}

const auth = useAuthStore()
const institutionState = getInstitutionConfig()
const CONTEXT_YEAR = '__context_year__'

const loading = ref(false)
const saving = ref(false)
const copying = ref(false)
const assignOpen = ref(false)
const deactivateOpen = ref(false)
const copyConfirmOpen = ref(false)
const error = ref('')
const success = ref('')
const activeYearCode = ref('')
const schoolYears = ref<SchoolYear[]>([])
const assignments = ref<DirectorAssignmentRow[]>([])
const courseOptions = ref<SuperDirectorCourse[]>([])
const formError = ref('')
const copyPreview = ref<{
  sourceYearCode: string
  assignments: Array<{ directorId: number, courseIds: number[] }>
  directorsCount: number
  coursesCount: number
} | null>(null)

const filters = reactive({
  school_year: CONTEXT_YEAR,
  search: '',
  status: 'all',
  course_state: 'all'
})

const form = reactive({
  director_id: 0,
  course_ids: [] as number[],
  is_active: true
})

const deactivateForm = reactive({
  director_id: 0,
  confirmation_email: '',
  reason: '',
  note: ''
})

const yearOptions = computed(() => {
  const options = [{ label: 'Ano letivo em contexto', value: CONTEXT_YEAR }]
  schoolYears.value.forEach(item => {
    options.push({ label: item.code, value: item.code })
  })
  return options
})

const selectedYear = computed(() => (
  filters.school_year === CONTEXT_YEAR
    ? schoolYears.value.find(item => item.code === activeYearCode.value) || null
    : schoolYears.value.find(item => item.code === filters.school_year) || null
))

const selectedYearLabel = computed(() => selectedYear.value?.code || activeYearCode.value || 'Ano letivo em contexto')
const hasAssignments = computed(() => assignments.value.length > 0)
const previousSchoolYear = computed(() => previousYear())
const page = ref(1)
const pageSize = ref(10)
const pageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]
const statusFilterOptions = [
  { label: 'Todos os estados', value: 'all' },
  { label: 'Ativos', value: 'active' },
  { label: 'Inativos', value: 'inactive' }
]
const courseStateFilterOptions = [
  { label: 'Todos', value: 'all' },
  { label: 'Com cursos', value: 'with_courses' },
  { label: 'Sem cursos', value: 'without_courses' }
]

const courseSelectItems = computed(() =>
  courseOptions.value.map(course => ({
    id: course.id,
    label: course.name,
    code: course.code || '',
    search: course.code ? `${course.name} ${course.code}` : course.name
  }))
)

const canSave = computed(() => (
  Boolean(form.director_id)
  && Boolean(selectedYear.value?.id)
  && !saving.value
))

const copyButtonHelp = computed(() => {
  if (!selectedYear.value) return 'Selecione um ano letivo para continuar.'
  if (!previousSchoolYear.value) return 'Não existe um ano letivo anterior disponível para copiar.'
  if (hasAssignments.value) return 'Este ano letivo já tem estágios. A cópia fica bloqueada para evitar duplicações.'
  return `Copia a distribuição de diretores e cursos de ${previousSchoolYear.value.code}.`
})

const selectedCoursesSummary = computed(() => {
  if (!form.course_ids.length) return 'Selecionar um ou mais cursos'
  if (form.course_ids.length === 1) {
    const item = courseSelectItems.value.find(course => course.id === form.course_ids[0])
    if (!item) return '1 curso selecionado'
    return item.code ? `${item.label} (${item.code})` : item.label
  }
  return `${form.course_ids.length} cursos selecionados`
})

const selectedCourseBadges = computed(() =>
  form.course_ids
    .map(courseId => courseSelectItems.value.find(course => course.id === courseId))
    .filter((course): course is NonNullable<typeof course> => Boolean(course))
)

const selectedDirectorRow = computed(() =>
  assignments.value.find(item => item.directorId === form.director_id) || null
)

const selectedDirectorInterestLabel = computed(() => {
  const row = selectedDirectorRow.value
  if (!row?.onboardingInterestSubmitted) return ''
  const course = row.preferredCourse
  if (course?.name) {
    return course.code ? `${course.name} (${course.code})` : course.name
  }
  return row.preferredAreaText || ''
})

const deactivateDirectorRow = computed(() =>
  assignments.value.find(item => item.directorId === deactivateForm.director_id) || null
)

const filteredAssignments = computed(() => {
  const query = filters.search.trim().toLowerCase()
  return assignments.value.filter((item) => {
    if (filters.status === 'active' && !item.isActive) return false
    if (filters.status === 'inactive' && item.isActive) return false
    if (filters.course_state === 'with_courses' && !item.courses.length) return false
    if (filters.course_state === 'without_courses' && item.courses.length) return false
    if (!query) return true
    const haystack = [
      item.fullName,
      item.email,
      item.courses.map(courseLabel).join(' '),
      item.preferredAreaText,
      item.onboardingNote
    ].join(' ').toLowerCase()
    return haystack.includes(query)
  })
})
const totalPages = computed(() => Math.max(1, Math.ceil(filteredAssignments.value.length / pageSize.value)))
const paginatedAssignments = computed(() => {
  const safePage = Math.min(page.value, totalPages.value)
  const start = (safePage - 1) * pageSize.value
  return filteredAssignments.value.slice(start, start + pageSize.value)
})

const canConfirmDeactivate = computed(() =>
  Boolean(deactivateDirectorRow.value)
  && deactivateForm.confirmation_email.trim().toLowerCase() === (deactivateDirectorRow.value?.email || '').trim().toLowerCase()
  && !saving.value
)

function buildAssignments(directors: SuperDirectorDirector[]) {
  return directors.map(director => ({
    directorId: director.id,
    email: director.email || '',
    fullName: director.full_name || director.email || 'Diretor',
    courses: [...(director.courses || [])].sort((left, right) => String(left.name || '').localeCompare(String(right.name || ''))),
    isActive: director.is_active !== false && director.user_is_active !== false,
    deactivatedAt: director.deactivated_at || null,
    deactivationReason: director.deactivation_reason || '',
    deactivationNote: director.deactivation_note || '',
    onboardingInterestSubmitted: Boolean(director.onboarding_interest_submitted),
    preferredCourse: director.preferred_course || null,
    preferredAreaText: director.preferred_area_text || '',
    onboardingNote: director.onboarding_note || '',
    onboardingSubmittedAt: director.onboarding_submitted_at || null
  }))
    .map(item => ({
      ...item,
      courses: item.courses
    }))
    .sort((left, right) => left.fullName.localeCompare(right.fullName))
}

function courseLabel(course: { name?: string, code?: string }) {
  if (course.code) return `${course.name} (${course.code})`
  return course.name || 'Curso'
}

function courseCountLabel(courses: Array<{ id: number, name?: string, code?: string }>) {
  if (!courses.length) return 'Sem cursos atribuídos'
  if (courses.length === 1) return courseLabel(courses[0])
  return `${courses.length} cursos atribuídos`
}

function removeSelectedCourse(courseId: number) {
  form.course_ids = form.course_ids.filter(id => id !== courseId)
}

function resetForm() {
  form.director_id = 0
  form.course_ids = []
  form.is_active = true
  formError.value = ''
}

function resetDeactivateForm() {
  deactivateForm.director_id = 0
  deactivateForm.confirmation_email = ''
  deactivateForm.reason = ''
  deactivateForm.note = ''
  formError.value = ''
}

function openAssign(directorId?: number) {
  resetForm()
  if (!directorId) return
  const row = assignments.value.find(item => item.directorId === directorId)
  if (!row?.isActive) {
    formError.value = 'Reative o Diretor antes de alterar cursos.'
    return
  }
  form.director_id = directorId
  form.course_ids = row?.courses.map(course => course.id) || []
  assignOpen.value = true
}

function openDeactivate(item: DirectorAssignmentRow) {
  resetDeactivateForm()
  deactivateForm.director_id = item.directorId
  deactivateOpen.value = true
}

async function loadSupportData() {
  if (!auth.state.accessToken) return

  try {
    const [context, years, courses] = await Promise.all([
      fetchPlatformContext(auth.state.accessToken),
      fetchAvailableSchoolYears(auth.state.accessToken),
      fetchAllSuperDirectorCourses(auth.state.accessToken, { active: '1' })
    ])

    activeYearCode.value = context.active_school_year?.code || ''
    schoolYears.value = years
    courseOptions.value = courses
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os dados de apoio.')
  }
}

async function loadAssignments() {
  if (!auth.state.accessToken) return
  if (!selectedYear.value?.code) {
    assignments.value = []
    return
  }

  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorDirectors(auth.state.accessToken, {
      page_size: 500,
      school_year: selectedYear.value.code
    })
    assignments.value = buildAssignments(response.items)
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os estágios de diretores.')
  } finally {
    loading.value = false
  }
}

function previousYear() {
  if (!selectedYear.value) return null

  const selectedStartsOn = new Date(selectedYear.value.starts_on).getTime()
  return [...schoolYears.value]
    .filter(item => new Date(item.starts_on).getTime() < selectedStartsOn)
    .sort((left, right) => new Date(right.starts_on).getTime() - new Date(left.starts_on).getTime())[0] || null
}

async function saveAssignment() {
  if (!auth.state.accessToken || !selectedYear.value?.id) return
  formError.value = ''

  if (!form.director_id) {
    formError.value = 'Abra o estágio a partir da linha do Diretor.'
    return
  }

  saving.value = true
  error.value = ''
  success.value = ''

  const directorLabel = selectedDirectorRow.value?.fullName || selectedDirectorRow.value?.email || 'Diretor'

  try {
    await saveSuperDirectorDirectorCourses(auth.state.accessToken, form.director_id, {
      school_year: selectedYear.value.code,
      courses: form.course_ids.map(courseId => ({
        course_id: courseId,
        is_active: form.is_active
      }))
    })
    success.value = `Cursos de ${directorLabel} atualizados para ${selectedYearLabel.value}.`
    assignOpen.value = false
    resetForm()
    await loadAssignments()
  } catch (caught) {
    formError.value = summarizeSuperDirectorError(caught, 'Não foi possível guardar o estágio.')
  } finally {
    saving.value = false
  }
}

async function deactivateDirector() {
  if (!auth.state.accessToken || !deactivateForm.director_id) return
  formError.value = ''
  saving.value = true
  error.value = ''
  success.value = ''

  try {
    await deactivateSuperDirectorDirector(auth.state.accessToken, deactivateForm.director_id, {
      confirmation_email: deactivateForm.confirmation_email.trim(),
      reason: deactivateForm.reason.trim(),
      note: deactivateForm.note.trim()
    })
    const row = assignments.value.find(item => item.directorId === deactivateForm.director_id)
    success.value = `${row?.fullName || 'Diretor'} desativado.`
    deactivateOpen.value = false
    resetDeactivateForm()
    await loadAssignments()
  } catch (caught) {
    formError.value = summarizeSuperDirectorError(caught, 'Não foi possível desativar o Diretor.')
  } finally {
    saving.value = false
  }
}

async function reactivateDirector(item: DirectorAssignmentRow) {
  if (!auth.state.accessToken) return
  saving.value = true
  error.value = ''
  success.value = ''
  try {
    await reactivateSuperDirectorDirector(auth.state.accessToken, item.directorId)
    success.value = `${item.fullName} reativado. Volte a atribuir cursos e áreas de responsabilidade quando necessário.`
    await loadAssignments()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível reativar o Diretor.')
  } finally {
    saving.value = false
  }
}

async function prepareCopyPreviousYear() {
  if (!auth.state.accessToken || !selectedYear.value?.id) return

  const sourceYear = previousSchoolYear.value
  if (!sourceYear) {
    error.value = 'Não existe um ano letivo anterior para copiar.'
    return
  }

  error.value = ''
  success.value = ''

  try {
    const [targetDirectors, sourceDirectors] = await Promise.all([
      fetchSuperDirectorDirectors(auth.state.accessToken, { page_size: 500, school_year: selectedYear.value.code }),
      fetchSuperDirectorDirectors(auth.state.accessToken, { page_size: 500, school_year: sourceYear.code })
    ])

    if (targetDirectors.items.some(director => (director.courses || []).length > 0)) {
      error.value = 'Este ano letivo já tem diretores atribuídos. A cópia automática foi bloqueada para evitar duplicações.'
      return
    }

    if (!sourceDirectors.items.some(director => (director.courses || []).length > 0)) {
      error.value = `Não existe nenhuma distribuição em ${sourceYear.code} para copiar.`
      return
    }

    const directorIds = new Set<number>()
    const courseIds = new Set<number>()

    sourceDirectors.items.forEach(director => {
      if ((director.courses || []).length) directorIds.add(director.id)
      ;(director.courses || []).forEach(course => courseIds.add(course.id))
    })

    copyPreview.value = {
      sourceYearCode: sourceYear.code,
      assignments: sourceDirectors.items
        .filter(director => (director.courses || []).length > 0)
        .map(director => ({
          directorId: director.id,
          courseIds: (director.courses || []).map(course => course.id)
        })),
      directorsCount: directorIds.size,
      coursesCount: courseIds.size
    }
    copyConfirmOpen.value = true
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível preparar a cópia do ano anterior.')
  }
}

async function confirmCopyPreviousYear() {
  if (!auth.state.accessToken || !selectedYear.value?.id || !copyPreview.value) return

  copying.value = true
  error.value = ''
  success.value = ''

  try {
    for (const item of copyPreview.value.assignments) {
      await saveSuperDirectorDirectorCourses(auth.state.accessToken, item.directorId, {
        school_year: selectedYear.value.code,
        courses: item.courseIds.map(courseId => ({ course_id: courseId, is_active: true }))
      })
    }

    success.value = `Distribuição copiada de ${copyPreview.value.sourceYearCode} para ${selectedYearLabel.value}.`
    copyConfirmOpen.value = false
    copyPreview.value = null
    await loadAssignments()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível copiar a distribuição do ano anterior.')
  } finally {
    copying.value = false
  }
}

function formatDateTime(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('pt-PT', {
    dateStyle: 'short',
    timeStyle: 'short'
  }).format(date)
}

watch(
  () => filters.school_year,
  async () => {
    page.value = 1
    await loadAssignments()
  }
)

watch(
  () => [filters.search, filters.status, filters.course_state, pageSize.value],
  () => {
    page.value = 1
  }
)

watch(totalPages, (total) => {
  if (page.value > total) page.value = total
})

onMounted(async () => {
  await loadSupportData()
  await loadAssignments()
})
</script>

<template>
  <UDashboardPanel id="super-director-director-assignments">
    <template #header>
      <UDashboardNavbar title="Governação transversal">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="max-h-[80dvh] space-y-6 overflow-y-auto">
        <SuperDirectorGovernanceNav />

        <UPageCard
          title="Diretores de Curso"
          description="Gira Diretores permanentes, cursos/áreas associados e acesso definido depois por turma."
          icon="i-lucide-users"
          variant="subtle"
        >
          <template #body>
            <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
              <UAlert
                color="info"
                variant="soft"
                icon="i-lucide-calendar-range"
                :title="`Ano letivo em foco: ${selectedYearLabel}`"
              />
              <UAlert
                color="info"
                variant="soft"
                icon="i-lucide-info"
                title="O Diretor é uma identidade permanente. O ano letivo aplica-se apenas à associação de cursos e aos áreas de responsabilidade por turma."
              />
              <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
              <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

              <div class="flex flex-wrap items-end justify-between gap-3">
                <div class="w-full max-w-xs">
                  <UFormField label="Ano letivo">
                    <USelect v-model="filters.school_year" :items="yearOptions" />
                  </UFormField>
                </div>

                <div class="flex flex-wrap gap-2">
                  <UButton
                    label="Copiar distribuição do ano anterior"
                    icon="i-lucide-copy"
                    color="neutral"
                    variant="outline"
                    :loading="copying"
                    :disabled="!selectedYear || hasAssignments || !previousSchoolYear"
                    @click="prepareCopyPreviousYear"
                  />
                </div>
              </div>

              <p class="text-sm text-toned">{{ copyButtonHelp }}</p>

              <div class="grid gap-3 lg:grid-cols-[minmax(260px,1fr)_180px_200px_160px]">
                <UFormField label="Pesquisar">
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome, correio eletrónico ou curso" />
                </UFormField>
                <UFormField label="Estado">
                  <USelect v-model="filters.status" :items="statusFilterOptions" />
                </UFormField>
                <UFormField label="Cursos">
                  <USelect v-model="filters.course_state" :items="courseStateFilterOptions" />
                </UFormField>
                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[26%] px-4 py-3 text-left font-medium text-toned">Diretor</th>
                      <th class="w-[34%] px-4 py-3 text-left font-medium text-toned">Cursos</th>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[300px] px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="4" class="px-4 py-6 text-center text-toned">A carregar diretores...</td>
                    </tr>
                    <tr v-else-if="assignments.length === 0">
                      <td colspan="4" class="px-4 py-6 text-center text-toned">
                        <div class="mx-auto flex max-w-xl flex-col items-center gap-3 py-4 text-center">
                          <UIcon name="i-lucide-users" class="size-8 text-toned" />
                          <div class="space-y-1">
                            <p class="font-medium text-highlighted">Ainda não existem diretores atribuídos em {{ selectedYearLabel }}.</p>
                            <p>
                              Pode começar por atribuir um diretor a um ou mais cursos, ou copiar a distribuição do ano anterior.
                            </p>
                          </div>
                          <div class="flex flex-wrap justify-center gap-2">
                            <UButton
                              label="Copiar do ano anterior"
                              icon="i-lucide-copy"
                              color="neutral"
                              variant="outline"
                              :disabled="!selectedYear || hasAssignments || !previousSchoolYear"
                              @click="prepareCopyPreviousYear"
                            />
                          </div>
                        </div>
                      </td>
                    </tr>
                    <tr v-else-if="filteredAssignments.length === 0">
                      <td colspan="4" class="px-4 py-6 text-center text-toned">Não existem diretores para os filtros selecionados.</td>
                    </tr>
                    <tr v-for="item in paginatedAssignments" :key="item.directorId">
                      <td class="px-4 py-3">
                        <div class="space-y-1">
                          <p class="font-medium text-highlighted">
                            <TableText :value="item.fullName" />
                          </p>
                          <TableText :value="item.email" fallback="Sem email disponível" muted />
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="flex min-w-0 items-center gap-2">
                          <UBadge
                            :color="item.courses.length ? 'info' : 'warning'"
                            variant="soft"
                            :label="courseCountLabel(item.courses)"
                            class="max-w-full"
                          />
                          <span v-if="item.courses.length > 1" class="text-xs text-muted">
                            Abrir para consultar
                          </span>
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="space-y-1">
                          <UBadge
                            :color="item.isActive ? 'success' : 'neutral'"
                            variant="soft"
                            :label="item.isActive ? 'Ativo' : 'Inativo'"
                          />
                          <p v-if="item.deactivatedAt" class="text-xs text-muted">{{ formatDateTime(item.deactivatedAt) }}</p>
                        </div>
                      </td>
                      <td class="px-4 py-3">
                        <div class="flex flex-wrap gap-2">
                          <TableActionButton
                            :label="item.courses.length ? 'Gerir cursos' : 'Atribuir cursos'"
                            icon="i-lucide-book-open-check"
                            color="neutral"
                            variant="soft"
                            :disabled="!item.isActive"
                            @click="openAssign(item.directorId)"
                          />
                          <TableActionButton
                            v-if="item.isActive"
                            label="Desativar"
                            icon="i-lucide-user-x"
                            color="error"
                            variant="soft"
                            @click="openDeactivate(item)"
                          />
                          <TableActionButton
                            v-else
                            label="Reativar"
                            icon="i-lucide-user-check"
                            color="success"
                            variant="soft"
                            :loading="saving"
                            @click="reactivateDirector(item)"
                          />
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div v-if="!loading && assignments.length" class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">{{ filteredAssignments.length }} diretor(es) encontrado(s).</p>
                <UPagination
                  :page="page"
                  :items-per-page="pageSize"
                  :total="filteredAssignments.length"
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

  <UModal
    v-model:open="assignOpen"
    title="Atribuir cursos"
    :description="`Confirme os cursos associados ao Diretor em ${selectedYearLabel}.`"
  >
    <template #body>
      <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
        <UAlert
          v-if="formError"
          color="warning"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="formError"
        />

        <div class="rounded-lg border border-default p-4">
          <p class="text-xs font-medium uppercase tracking-wide text-toned">Diretor</p>
          <div class="mt-2 space-y-1">
            <p class="font-medium text-highlighted">{{ selectedDirectorRow?.fullName || 'Diretor' }}</p>
            <p class="text-sm text-toned">{{ selectedDirectorRow?.email || 'Sem email disponível' }}</p>
          </div>
        </div>

        <div class="rounded-lg border border-default p-4">
          <p class="text-xs font-medium uppercase tracking-wide text-toned">Interesse manifestado</p>
          <div v-if="selectedDirectorRow?.onboardingInterestSubmitted" class="mt-2 space-y-2 text-sm">
            <p v-if="selectedDirectorInterestLabel" class="text-toned">
              O Diretor manifestou interesse em <span class="font-medium text-highlighted">{{ selectedDirectorInterestLabel }}</span>.
            </p>
            <p v-if="selectedDirectorRow?.onboardingNote" class="text-toned">
              <span class="font-medium text-highlighted">Nota:</span> {{ selectedDirectorRow.onboardingNote }}
            </p>
            <p v-if="formatDateTime(selectedDirectorRow?.onboardingSubmittedAt)" class="text-xs text-muted">
              Submetido em {{ formatDateTime(selectedDirectorRow?.onboardingSubmittedAt) }}.
            </p>
          </div>
          <p v-else class="mt-2 text-sm text-toned">Este Diretor ainda não indicou uma área de interesse.</p>
        </div>

        <UAlert
          color="info"
          variant="soft"
          icon="i-lucide-info"
          title="A estágio de curso associa o Diretor à área. O acesso aos alunos é definido depois nos áreas de responsabilidade por turma."
        />

        <UFormField
          label="Cursos atribuídos"
          required
          :help="form.course_ids.length ? 'Pode selecionar mais do que um curso.' : 'Selecione um ou mais cursos.'"
        >
          <USelectMenu
            v-model="form.course_ids"
            :items="courseSelectItems"
            value-key="id"
            label-key="label"
            :filter-fields="['search', 'label', 'code']"
            :search-input="{ placeholder: 'Pesquisar curso ou sigla' }"
            multiple
            placeholder="Selecionar um ou mais cursos"
            :virtualize="{ estimateSize: 44 }"
            class="w-full"
          >
            <template #default>
              <span class="block truncate text-left">{{ selectedCoursesSummary }}</span>
            </template>

            <template #item-label="{ item }">
              <div class="flex min-w-0 items-center gap-2">
                <span class="truncate">{{ item.label }}</span>
                <span v-if="item.code" class="shrink-0 text-xs text-toned">({{ item.code }})</span>
              </div>
            </template>
          </USelectMenu>
        </UFormField>

        <div class="rounded-lg border border-default bg-default/40 p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-sm font-medium text-highlighted">Cursos selecionados</p>
            <UBadge color="neutral" variant="soft" :label="`${form.course_ids.length} selecionado${form.course_ids.length === 1 ? '' : 's'}`" />
          </div>

          <div v-if="selectedCourseBadges.length" class="mt-3 flex flex-wrap gap-2">
            <UBadge
              v-for="course in selectedCourseBadges"
              :key="course.id"
              color="info"
              variant="soft"
              class="gap-1"
            >
              <span>{{ course.code ? `${course.label} (${course.code})` : course.label }}</span>
              <UButton
                :aria-label="`Remover ${course.label}`"
                icon="i-lucide-x"
                size="xs"
                color="neutral"
                variant="ghost"
                class="-mr-1"
                @click="removeSelectedCourse(course.id)"
              />
            </UBadge>
          </div>
          <p v-else class="mt-3 text-sm text-toned">Ainda não foi selecionado nenhum curso.</p>
        </div>

        <div class="flex justify-end gap-2">
          <UButton label="Voltar" color="neutral" variant="subtle" @click="assignOpen = false" />
          <UButton label="Guardar cursos" :loading="saving" :disabled="!canSave" @click="saveAssignment" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="deactivateOpen"
    title="Desativar Diretor"
    description="A desativação preserva o histórico e bloqueia novo acesso."
  >
    <template #body>
      <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
        <UAlert
          v-if="formError"
          color="warning"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="formError"
        />

        <div class="rounded-lg border border-default p-4">
          <p class="text-xs font-medium uppercase tracking-wide text-toned">Diretor</p>
          <div class="mt-2 space-y-1">
            <p class="font-medium text-highlighted">{{ deactivateDirectorRow?.fullName || 'Diretor' }}</p>
            <p class="text-sm text-toned">{{ deactivateDirectorRow?.email || 'Sem email disponível' }}</p>
          </div>
        </div>

        <UAlert
          color="warning"
          variant="soft"
          icon="i-lucide-shield-alert"
          title="Se este Diretor tiver turmas ativas atribuídas, a desativação será bloqueada. Substitua ou termine primeiro o área de responsabilidade."
        />

        <UFormField label="Confirmação por correio eletrónico" required help="Escreva exatamente o correio eletrónico institucional do Diretor.">
          <UInput
            v-model="deactivateForm.confirmation_email"
            :placeholder="deactivateDirectorRow?.email || institutionEmailPlaceholder('email', institutionState.config.allowed_email_domains)"
            autocomplete="off"
          />
        </UFormField>

        <UFormField label="Motivo">
          <UInput v-model="deactivateForm.reason" placeholder="Ex.: saída da escola" />
        </UFormField>

        <UFormField label="Nota">
          <UTextarea v-model="deactivateForm.note" placeholder="Nota interna opcional" :rows="3" />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="deactivateOpen = false" />
          <UButton
            label="Desativar Diretor"
            color="error"
            :loading="saving"
            :disabled="!canConfirmDeactivate"
            @click="deactivateDirector"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="copyConfirmOpen"
    title="Copiar distribuição do ano anterior"
    :description="copyPreview ? `Vai copiar a distribuição de ${copyPreview.sourceYearCode} para ${selectedYearLabel}.` : ''"
  >
    <template #body>
      <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
        <UAlert
          color="info"
          variant="soft"
          icon="i-lucide-copy"
          :title="copyPreview ? `${copyPreview.directorsCount} diretores e ${copyPreview.coursesCount} cursos serão copiados.` : 'Sem dados para copiar.'"
        />
        <UAlert
          color="warning"
          variant="soft"
          icon="i-lucide-shield-alert"
          title="A cópia só avança quando o ano letivo ainda não tem estágios. Se já existirem dados, a operação é bloqueada para evitar duplicações."
        />

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="copyConfirmOpen = false" />
          <UButton label="Confirmar cópia" :loading="copying" :disabled="!copyPreview" @click="confirmCopyPreviousYear" />
        </div>
      </div>
    </template>
  </UModal>
</template>
