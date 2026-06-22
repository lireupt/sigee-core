<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import SuperDirectorGovernanceNav from '../../components/super-director/SuperDirectorGovernanceNav.vue'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import {
 createSuperDirectorCourse,
 deleteSuperDirectorCourse,
 fetchSuperDirectorCourses,
 summarizeSuperDirectorError,
 updateSuperDirectorCourse,
 type SuperDirectorCourse
} from '../../utils/superDirector'

const auth = useAuthStore()
const { confirmAction } = useSystemDialog()

const loading = ref(false)
const creating = ref(false)
const editing = ref(false)
const error = ref('')
const success = ref('')
const items = ref<SuperDirectorCourse[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const createOpen = ref(false)
const editOpen = ref(false)
const editTarget = ref<SuperDirectorCourse | null>(null)
const createError = ref('')
const editError = ref('')

const filters = reactive({
 search: '',
 active: 'all'
})

const createForm = reactive({
 name: '',
 code: ''
})

const editForm = reactive({
 name: '',
 code: '',
 active: true
})

const pageSizeOptions = [
 { label: '10', value: 10 },
 { label: '20', value: 20 },
 { label: '50', value: 50 }
]
const statusFilterOptions = [
 { label: 'Todos os estados', value: 'all' },
 { label: 'Ativos', value: '1' },
 { label: 'Inativos', value: '0' }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

async function loadCourses() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchSuperDirectorCourses(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search.trim() || undefined,
 active: filters.active !== 'all' ? filters.active : undefined
 })
 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os cursos.')
 } finally {
 loading.value = false
 }
}

async function createCourse() {
 if (!auth.state.accessToken) return
 createError.value = ''

 if (!createForm.name.trim()) {
 createError.value = 'O nome do curso é obrigatório.'
 return
 }

 creating.value = true
 success.value = ''

 try {
 await createSuperDirectorCourse(auth.state.accessToken, {
 name: createForm.name.trim(),
 code: createForm.code.trim()
 })
 success.value = 'Curso criado com sucesso.'
 createForm.name = ''
 createForm.code = ''
 createOpen.value = false
 await loadCourses()
 } catch (caught) {
 createError.value = summarizeSuperDirectorError(caught, 'Não foi possível criar o curso.')
 } finally {
 creating.value = false
 }
}

function openEdit(item: SuperDirectorCourse) {
 editError.value = ''
 editTarget.value = item
 editForm.name = item.name || ''
 editForm.code = item.code || ''
 editForm.active = item.active !== false
 editOpen.value = true
}

async function saveEdit() {
 if (!auth.state.accessToken || !editTarget.value) return
 editError.value = ''

 editing.value = true
 success.value = ''

 try {
 await updateSuperDirectorCourse(auth.state.accessToken, editTarget.value.id, {
 name: editForm.name.trim(),
 code: editForm.code.trim(),
 active: editForm.active
 })
 success.value = 'Curso atualizado com sucesso.'
 editOpen.value = false
 await loadCourses()
 } catch (caught) {
 editError.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar o curso.')
 } finally {
 editing.value = false
 }
}

function openCreate() {
 createError.value = ''
 createForm.name = ''
 createForm.code = ''
 createOpen.value = true
}

async function removeCourse(item: SuperDirectorCourse) {
 if (!auth.state.accessToken) return
 const confirmed = await confirmAction({
 title: `Eliminar o curso ${item.name}?`,
 description: 'Esta ação é irreversível. Elimine apenas se tiver a certeza de que o curso não deve continuar no sistema.',
 confirmLabel: 'Eliminar curso',
 color: 'error',
 icon: 'i-lucide-trash'
 })
 if (!confirmed) return

 error.value = ''
 success.value = ''

 try {
 await deleteSuperDirectorCourse(auth.state.accessToken, item.id)
 success.value = 'Curso eliminado com sucesso.'
 await loadCourses()
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível eliminar o curso.')
 }
}

watch(
 () => [page.value, pageSize.value, filters.search, filters.active],
 async () => {
 await loadCourses()
 }
)

watch(
 () => [pageSize.value, filters.search, filters.active],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 await loadCourses()
})
</script>

<template>
 <UDashboardPanel id="super-director-courses">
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
 title="Cursos"
description="Gerir o catálogo transversal de cursos usado por convites, estágios e áreas de responsabilidade."
 icon="i-lucide-book-open-text"
 variant="subtle"
 >
 <template #body>
 <div class="space-y-4">
 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <div class="flex justify-end">
 <UButton label="Criar curso" icon="i-lucide-plus" @click="openCreate" />
 </div>

 <div class="grid gap-3 md:grid-cols-[minmax(260px,1fr)_220px_160px]">
 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome ou sigla do curso" />
 </UFormField>
 <UFormField label="Estado">
 <USelect v-model="filters.active" :items="statusFilterOptions" />
 </UFormField>
 <UFormField label="Linhas por página">
 <USelect v-model="pageSize" :items="pageSizeOptions" />
 </UFormField>
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[480px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Curso</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Sigla</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ativo</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="4" class="px-4 py-6 text-center text-toned">A carregar cursos...</td>
 </tr>
 <tr v-else-if="items.length === 0">
 <td colspan="4" class="px-4 py-6 text-center text-toned">Não existem cursos para os filtros selecionados.</td>
 </tr>
 <tr v-for="item in items" :key="item.id">
 <td class="px-4 py-3 font-medium text-highlighted">{{ item.name }}</td>
 <td class="px-4 py-3 text-toned">{{ item.code || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ item.active ? 'Ativo' : 'Inativo' }}</td>
 <td class="px-4 py-3">
 <div class="flex gap-2">
 <TableActionButton label="Editar curso" icon="i-lucide-pencil" @click="openEdit(item)" />
 <TableActionButton label="Eliminar curso" icon="i-lucide-trash" color="error" @click="removeCourse(item)" />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} curso(s) encontrado(s).
 </p>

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

 <UModal
 v-model:open="createOpen"
 title="Criar curso"
 description="Adicione um novo curso ao catálogo."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert v-if="createError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="createError" />
 <UFormField label="Nome">
 <UInput v-model="createForm.name" placeholder="Curso" />
 </UFormField>
 <UFormField label="Sigla">
 <UInput v-model="createForm.code" placeholder="Sigla" />
 </UFormField>
 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="createOpen = false" />
 <UButton label="Criar curso" :loading="creating" @click="createCourse" />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="editOpen"
 title="Editar curso"
 description="Atualize os dados do curso."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert v-if="editError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="editError" />
 <UFormField label="Nome">
 <UInput v-model="editForm.name" />
 </UFormField>
 <UFormField label="Sigla">
 <UInput v-model="editForm.code" />
 </UFormField>
 <label class="flex items-center gap-3 rounded-lg border border-default px-3 py-2 text-sm">
 <input v-model="editForm.active" type="checkbox" class="size-4">
 <span>Curso ativo</span>
 </label>
 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="editOpen = false" />
 <UButton label="Guardar" :loading="editing" @click="saveEdit" />
 </div>
 </div>
 </template>
 </UModal>
</template>
