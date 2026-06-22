<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import SuperDirectorGovernanceNav from '../../components/super-director/SuperDirectorGovernanceNav.vue'
import { useAuthStore } from '../../stores/auth'
import {
  createSuperDirectorTurma,
  deleteSuperDirectorTurma,
  fetchSuperDirectorCourses,
  fetchSuperDirectorTurmaHistory,
  fetchSuperDirectorTurmas,
  summarizeSuperDirectorError,
  updateSuperDirectorTurma,
  type SuperDirectorCourse,
  type SuperDirectorTurma,
  type SuperDirectorTurmaOccurrence
} from '../../utils/superDirector'

const auth = useAuthStore()

const courses = ref<SuperDirectorCourse[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const turmas = ref<SuperDirectorTurma[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const modalOpen = ref(false)
const modalMode = ref<'create' | 'edit' | 'duplicate'>('create')
const modalError = ref('')
const target = ref<SuperDirectorTurma | null>(null)
const removeOpen = ref(false)
const removing = ref(false)
const removeTarget = ref<SuperDirectorTurma | null>(null)
const filters = reactive({ search: '', course_id: 0, active: '1' })
const form = reactive({
  course: undefined as number | undefined,
  code: '',
  label: '',
  is_active: true
})

const historyOpen = ref(false)
const historyTitle = ref('')
const historyLoading = ref(false)
const historyItems = ref<SuperDirectorTurmaOccurrence[]>([])

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]
const activeOptions = [
  { label: 'Ativas', value: '1' },
  { label: 'Inativas', value: '0' },
  { label: 'Todas', value: 'all' }
]
const courseOptions = computed(() =>
  courses.value.map(item => ({
    label: item.code ? `${item.name} (${item.code})` : item.name,
    value: item.id
  }))
)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const turmaFormTitle = computed(() => {
  if (modalMode.value === 'edit') return 'Editar turma base'
  if (modalMode.value === 'duplicate') return 'Duplicar turma base'
  return 'Nova turma base'
})
const duplicateUnchanged = computed(() => {
  if (modalMode.value !== 'duplicate' || !target.value) return false
  return Number(form.course) === Number(target.value.course)
    && form.code.trim().toUpperCase() === (target.value.code || '').trim().toUpperCase()
})
const formCanSave = computed(() =>
  Boolean(form.course && form.code.trim() && form.label.trim() && !duplicateUnchanged.value && !saving.value)
)

function turmaCourseLabel(item: SuperDirectorTurma) {
  return item.course_code ? `${item.course_name} (${item.course_code})` : item.course_name || '—'
}

function turmaLabel(item: SuperDirectorTurma) {
  return item.label ? `${item.label} (${item.code})` : item.code
}

function deletionBlockedTitle(item: SuperDirectorTurma) {
  if (item.can_delete !== false) return 'Eliminar turma base'
  return 'Esta turma já tem histórico ou alunos associados. Só pode ser eliminada uma turma sem qualquer uso.'
}

function successMessageForStateChange(wasActive: boolean) {
  if (wasActive && filters.active === '1') {
    return 'Turma desativada. Pode consultá-la no filtro Inativas ou Todas.'
  }
  if (wasActive) {
    return 'Turma desativada com sucesso.'
  }
  if (filters.active === '0') {
    return 'Turma ativada. Pode consultá-la no filtro Ativas ou Todas.'
  }
  return 'Turma ativada com sucesso.'
}

async function loadSupportData() {
  if (!auth.state.accessToken) return
  const response = await fetchSuperDirectorCourses(auth.state.accessToken, { active: '1', page_size: 500 })
  courses.value = response.items
}

async function loadTurmas() {
  if (!auth.state.accessToken) return
  loading.value = true
  error.value = ''
  try {
    const response = await fetchSuperDirectorTurmas(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      search: filters.search || undefined,
      course_id: filters.course_id || undefined,
      active: filters.active !== 'all' ? filters.active : undefined
    })
    turmas.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as turmas base.')
  } finally {
    loading.value = false
  }
}

function resetForm() {
  form.course = undefined
  form.code = ''
  form.label = ''
  form.is_active = true
}

function openCreate() {
  modalMode.value = 'create'
  target.value = null
  modalError.value = ''
  resetForm()
  modalOpen.value = true
}

function openEdit(item: SuperDirectorTurma) {
  modalMode.value = 'edit'
  target.value = item
  modalError.value = ''
  form.course = item.course
  form.code = item.code || ''
  form.label = item.label || ''
  form.is_active = item.is_active !== false
  modalOpen.value = true
}

function openDuplicate(item: SuperDirectorTurma) {
  modalMode.value = 'duplicate'
  target.value = item
  modalError.value = ''
  form.course = item.course
  form.code = item.code || ''
  form.label = item.label || ''
  form.is_active = true
  modalOpen.value = true
}

async function saveTurma() {
  if (!auth.state.accessToken) return
  modalError.value = ''
  if (!form.course || !form.code.trim() || !form.label.trim()) {
    modalError.value = 'Selecione o curso e preencha o código e o nome apresentado da turma.'
    return
  }
  if (duplicateUnchanged.value) {
    modalError.value = 'Altere o código antes de guardar a turma duplicada.'
    return
  }
  saving.value = true
  success.value = ''
  const payload = {
    course: form.course,
    code: form.code.trim().toUpperCase(),
    label: form.label.trim(),
    is_active: form.is_active
  }
  try {
    const wasActive = target.value?.is_active !== false
    if (modalMode.value === 'create' || modalMode.value === 'duplicate') {
      await createSuperDirectorTurma(auth.state.accessToken, payload)
      success.value = modalMode.value === 'duplicate' ? 'Turma duplicada com sucesso.' : 'Turma criada com sucesso.'
    } else if (target.value) {
      await updateSuperDirectorTurma(auth.state.accessToken, target.value.id, payload)
      success.value = wasActive !== payload.is_active
        ? successMessageForStateChange(wasActive)
        : 'Turma atualizada com sucesso.'
    }
    modalOpen.value = false
    await loadTurmas()
  } catch (caught) {
    modalError.value = summarizeSuperDirectorError(caught, 'Não foi possível guardar a turma.')
  } finally {
    saving.value = false
  }
}

function openRemove(item: SuperDirectorTurma) {
  if (item.can_delete === false) {
    error.value = deletionBlockedTitle(item)
    success.value = ''
    return
  }
  removeTarget.value = item
  modalError.value = ''
  removeOpen.value = true
}

async function confirmRemove() {
  if (!auth.state.accessToken || !removeTarget.value) return
  removing.value = true
  error.value = ''
  success.value = ''
  try {
    await deleteSuperDirectorTurma(auth.state.accessToken, removeTarget.value.id)
    success.value = 'Turma eliminada com sucesso.'
    removeOpen.value = false
    removeTarget.value = null
    await loadTurmas()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível eliminar a turma.')
    removeOpen.value = false
  } finally {
    removing.value = false
  }
}

async function openHistory(item: SuperDirectorTurma) {
  if (!auth.state.accessToken) return
  historyTitle.value = item.label ? `${item.label} (${item.code})` : item.code
  historyLoading.value = true
  historyItems.value = []
  historyOpen.value = true
  try {
    const response = await fetchSuperDirectorTurmaHistory(auth.state.accessToken, item.id)
    historyItems.value = response.occurrences
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o histórico da turma.')
    historyOpen.value = false
  } finally {
    historyLoading.value = false
  }
}

watch(() => [page.value, pageSize.value, filters.search, filters.course_id, filters.active], loadTurmas)
watch(() => [filters.search, filters.course_id, filters.active], () => { page.value = 1 })

onMounted(async () => {
  await loadSupportData()
  await loadTurmas()
})
</script>

<template>
  <UDashboardPanel id="super-director-class-groups">
    <template #header>
      <UDashboardNavbar title="Turmas base">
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

        <section class="w-full max-w-none space-y-4">
              <UAlert
                color="info"
                variant="soft"
                icon="i-lucide-info"
                title="Turmas base"
                description="As turmas base são os moldes que se reutilizam todos os anos. A criação por ano letivo (código, nome e ano de escolaridade) é feita em 'Turmas do ano letivo'."
              />

              <div class="grid gap-3 md:grid-cols-[minmax(0,1fr)_220px_140px_120px_auto] md:items-end">
                <UFormField label="Pesquisar">
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Curso ou nome da turma" />
                </UFormField>
                <UFormField label="Curso">
                  <USelect v-model="filters.course_id" class="w-full min-w-0" :items="[{ label: 'Todos', value: 0 }, ...courseOptions]" />
                </UFormField>
                <UFormField label="Estado">
                  <USelect v-model="filters.active" class="w-full min-w-0" :items="activeOptions" />
                </UFormField>
                <UFormField label="Linhas">
                  <USelect v-model="pageSize" class="w-full min-w-0" :items="pageSizeOptions" />
                </UFormField>
                <UButton label="Nova turma base" icon="i-lucide-plus" @click="openCreate" />
              </div>

              <div class="divide-y divide-default rounded-lg border border-default text-sm">
                <div class="hidden grid-cols-[minmax(140px,1.4fr)_minmax(110px,1fr)_minmax(130px,1fr)_80px_minmax(220px,auto)] gap-3 bg-elevated/50 px-3 py-3 font-medium text-toned lg:grid">
                  <span>Curso</span>
                  <span>Nome apresentado</span>
                  <span>Utilização</span>
                  <span>Estado</span>
                  <span>Ações</span>
                </div>
                <div v-if="loading" class="px-3 py-6 text-center text-toned">A carregar turmas base...</div>
                <div v-else-if="turmas.length === 0" class="px-3 py-6 text-center text-toned">Ainda não existem turmas base.</div>
                <div
                  v-for="item in turmas"
                  v-else
                  :key="item.id"
                  class="grid gap-3 px-3 py-3 lg:grid-cols-[minmax(140px,1.4fr)_minmax(110px,1fr)_minmax(130px,1fr)_80px_minmax(220px,auto)] lg:items-center"
                >
                  <div class="min-w-0">
                    <p class="truncate font-medium" :title="turmaCourseLabel(item)">{{ item.course_code || item.course_name }}</p>
                    <p class="truncate text-xs text-toned" :title="turmaCourseLabel(item)">{{ item.course_name }}</p>
                  </div>
                  <div class="min-w-0 text-toned">
                    <span class="text-xs font-medium text-toned lg:hidden">Nome: </span>
                    <span class="truncate" :title="item.label || ''">{{ item.label || '—' }}</span>
                  </div>
                  <div class="min-w-0">
                    <p>{{ item.occurrence_count ?? 0 }} ano(s) letivo(s)</p>
                    <p class="text-xs text-toned">{{ item.last_school_year_code ? `Último: ${item.last_school_year_code}` : 'Ainda não utilizada' }}</p>
                  </div>
                  <div>
                    <UBadge :color="item.is_active === false ? 'error' : 'success'" variant="soft" :label="item.is_active === false ? 'Inativa' : 'Ativa'" />
                  </div>
                  <div class="flex flex-wrap gap-2">
                    <TableActionButton label="Ver histórico" icon="i-lucide-history" @click="openHistory(item)" />
                    <TableActionButton label="Editar turma" icon="i-lucide-pencil" @click="openEdit(item)" />
                    <TableActionButton label="Duplicar turma" icon="i-lucide-copy" @click="openDuplicate(item)" />
                    <TableActionButton
                      :label="item.can_delete === false ? deletionBlockedTitle(item) : 'Eliminar turma'"
                      icon="i-lucide-trash"
                      color="error"
                      :disabled="item.can_delete === false"
                      @click="openRemove(item)"
                    />
                  </div>
                </div>
              </div>

              <div class="flex items-center justify-between gap-4">
                <p class="text-sm text-toned">{{ total }} turma(s) base.</p>
                <UPagination
                  :page="page"
                  :items-per-page="pageSize"
                  :total="total"
                  :sibling-count="1"
                  show-edges
                  @update:page="page = Math.min($event, totalPages)"
                />
              </div>
        </section>
      </div>
    </template>
  </UDashboardPanel>

  <UModal v-model:open="modalOpen" :title="turmaFormTitle">
    <template #body>
      <div class="space-y-4">
        <UAlert v-if="modalError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="modalError" />
        <UAlert
          v-if="duplicateUnchanged"
          color="warning"
          variant="soft"
          title="Altere o código antes de guardar a turma duplicada."
        />
        <div class="grid gap-3 md:grid-cols-2">
          <UFormField label="Curso">
            <USelect v-model="form.course" class="w-full min-w-0" :items="courseOptions" placeholder="Selecionar curso" />
          </UFormField>
          <UFormField label="Código" help="Identificador curto (ex.: INF-A)">
            <UInput v-model="form.code" placeholder="INF-A" />
          </UFormField>
          <UFormField label="Nome apresentado" help="Como a turma aparece nos ecrãs (ex.: Turma A)" class="md:col-span-2">
            <UInput v-model="form.label" placeholder="Turma A" />
          </UFormField>
          <UFormField label="Estado">
            <USwitch v-model="form.is_active" label="Ativa" />
          </UFormField>
        </div>
        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="modalOpen = false" />
          <UButton label="Guardar turma base" :loading="saving" :disabled="!formCanSave" @click="saveTurma" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal v-model:open="removeOpen" title="Eliminar turma base">
    <template #body>
      <div class="space-y-4">
        <p class="text-sm text-toned">
          Se esta turma base nunca foi usada, será eliminada definitivamente. Se já tiver histórico em anos letivos ou alunos associados, o sistema não apaga os dados — em alternativa, desative a turma.
        </p>
        <p class="text-sm font-medium text-highlighted">
          {{ removeTarget ? turmaLabel(removeTarget) : '' }}
        </p>
        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="removeOpen = false" />
          <UButton label="Eliminar" color="error" :loading="removing" @click="confirmRemove" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal v-model:open="historyOpen" :title="`Histórico — ${historyTitle}`">
    <template #body>
      <div class="space-y-3">
        <p v-if="historyLoading" class="text-toned text-sm">A carregar histórico...</p>
        <p v-else-if="historyItems.length === 0" class="text-toned text-sm">Esta turma ainda não foi usada em nenhum ano letivo.</p>
        <ul v-else class="divide-y divide-default rounded-lg border border-default">
          <li v-for="occ in historyItems" :key="occ.id" class="flex items-center justify-between gap-3 px-4 py-3 text-sm">
            <div>
              <p class="font-medium text-highlighted">{{ occ.school_year_code }} · {{ occ.curricular_year }}.º ano</p>
              <p class="text-xs text-toned">{{ occ.code }} {{ occ.label ? `— ${occ.label}` : '' }}</p>
            </div>
            <UBadge :color="occ.is_active === false ? 'error' : 'success'" variant="soft" :label="occ.is_active === false ? 'Inativa' : 'Ativa'" />
          </li>
        </ul>
      </div>
    </template>
  </UModal>
</template>
