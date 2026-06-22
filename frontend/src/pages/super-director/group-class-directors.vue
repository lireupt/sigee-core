<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
 changeSuperDirectorGroupClassDirector,
 fetchSuperDirectorClassGroupDirectorHistory,
 fetchSuperDirectorGroup,
 fetchSuperDirectorGroupDirectorOptions,
 summarizeSuperDirectorError,
 type SuperDirectorClassGroupDirectorHistoryItem,
 type SuperDirectorOperationalGroup
} from '../../utils/superDirector'

type ScopeRow = {
 id: string
 curricular_year: number
 class_group_id: number
 class_group_code: string
 state: 'never_assigned' | 'active' | 'unassigned_standby'
 active_since?: string | null
 has_history?: boolean
 requires_director_replacement?: boolean
 director_ids: number[]
}

type DirectorChoice = {
 id: number
 label: string
 email: string
 search: string
}

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const group = ref<SuperDirectorOperationalGroup | null>(null)
const directors = ref<DirectorChoice[]>([])
const actionOpen = ref(false)
const actionError = ref('')
const actionType = ref<'assign' | 'replace' | 'clear' | 'reactivate'>('assign')
const actionRow = ref<ScopeRow | null>(null)
const historyOpen = ref(false)
const historyLoading = ref(false)
const historyError = ref('')
const historyRow = ref<ScopeRow | null>(null)
const historyItems = ref<SuperDirectorClassGroupDirectorHistoryItem[]>([])
const activeHistoryItem = computed(() => historyItems.value.find(item => item.status === 'active') || null)
const previousHistoryItems = computed(() => historyItems.value.filter(item => item.status !== 'active'))

const filters = reactive({
 search: '',
 state: 'all',
 curricularYear: 'all'
})

const actionForm = reactive({
 newDirectorId: undefined as number | undefined,
 reason: '',
 note: '',
 effectiveFrom: new Date().toISOString().slice(0, 10)
})

const reasonOptions = [
 { label: 'Baixa médica', value: 'sick_leave' },
 { label: 'Licença', value: 'leave' },
 { label: 'Ausência prolongada', value: 'extended_absence' },
 { label: 'Saída da escola', value: 'left_school' },
 { label: 'Mudança interna', value: 'internal_change' },
 { label: 'Redistribuição de serviço', value: 'service_redistribution' },
 { label: 'Outro', value: 'other' }
]

const reasonLabels: Record<string, string> = {
 sick_leave: 'Baixa médica',
 leave: 'Licença',
 extended_absence: 'Ausência prolongada',
 left_school: 'Saída da escola',
 internal_change: 'Mudança interna',
 service_redistribution: 'Redistribuição de serviço',
 other: 'Outro'
}

const stateOptions = [
 { label: 'Todos os estados', value: 'all' },
 { label: 'Sem Diretor atribuído', value: 'never_assigned' },
 { label: 'Ativo', value: 'active' },
 { label: 'Sem Diretor ativo', value: 'unassigned_standby' }
]

const groupId = computed(() => String((route.params as Record<string, string | undefined>).groupId || ''))
const course = computed(() => group.value?.courses?.[0] || null)
const activeSchoolYearCode = ref<string>('')
const schoolYearCode = computed(() => activeSchoolYearCode.value || '')

const rows = computed<ScopeRow[]>(() => {
 const items: ScopeRow[] = []
 const selectedCourse = course.value
 if (!selectedCourse) return items
 for (const assignment of selectedCourse.year_director_assignments || []) {
 if (!assignment.class_group_id) continue
 items.push({
 id: `${selectedCourse.id}-${assignment.class_group_id}`,
 curricular_year: Number(assignment.curricular_year),
 class_group_id: Number(assignment.class_group_id),
 class_group_code: assignment.class_group_code || assignment.class_group_label || '',
 state: assignment.state || ((assignment.director_ids || []).length ? 'active' : 'never_assigned'),
 active_since: assignment.active_since || null,
 has_history: Boolean(assignment.has_history),
 requires_director_replacement: Boolean(assignment.requires_director_replacement),
 director_ids: [...(assignment.director_ids || [])].map(Number).filter(Number.isFinite)
 })
 }
 return items.sort((first, second) => {
 if (first.curricular_year !== second.curricular_year) return first.curricular_year - second.curricular_year
 return first.class_group_code.localeCompare(second.class_group_code, 'pt')
 })
})

const curricularYearOptions = computed(() => {
 const values = Array.from(new Set(rows.value.map(row => row.curricular_year))).sort((a, b) => a - b)
 return [
 { label: 'Todos os anos de escolaridade', value: 'all' },
...values.map(value => ({ label: `${value}.º ano`, value: String(value) }))
 ]
})

const filteredRows = computed(() => {
 const query = filters.search.trim().toLowerCase()
 return rows.value.filter((row) => {
 if (filters.state !== 'all' && row.state !== filters.state) return false
 if (filters.curricularYear !== 'all' && String(row.curricular_year) !== filters.curricularYear) return false
 if (!query) return true
 return `${row.class_group_code} ${directorLabel(row.director_ids[0])}`.toLowerCase().includes(query)
 })
})

const currentDirectorId = computed(() => Number(actionRow.value?.director_ids?.[0] || 0) || null)
const replacementDirectorOptions = computed(() => directors.value.filter(item => item.id !== currentDirectorId.value))
const actionTitle = computed(() => {
 if (actionType.value === 'assign') return 'Atribuir Diretor'
 if (actionType.value === 'replace') return 'Substituir Diretor'
 if (actionType.value === 'clear') return 'Colocar turma sem Diretor'
 return 'Reativar Diretor da Turma'
})

async function loadData() {
 if (!auth.state.accessToken || !groupId.value) return
 loading.value = true
 error.value = ''
 try {
 const [context, loaded] = await Promise.all([
 fetchPlatformContext(auth.state.accessToken),
 fetchSuperDirectorGroup(auth.state.accessToken, groupId.value)
 ])
 activeSchoolYearCode.value = context.active_school_year?.code || ''
 group.value = loaded
 const loadedCourse = loaded.courses?.[0]
 if (loadedCourse?.id && activeSchoolYearCode.value) {
 const options = await fetchSuperDirectorGroupDirectorOptions(auth.state.accessToken, {
 course_id: loadedCourse.id,
 school_year: activeSchoolYearCode.value
 })
 directors.value = options.map(item => ({
 id: item.id,
 label: item.full_name || item.email || `Diretor #${item.id}`,
 email: item.email || '',
 search: `${item.full_name || ''} ${item.email || ''}`.trim()
 }))
 } else {
 directors.value = []
 }
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os diretores por turma.')
 } finally {
 loading.value = false
 }
}

function directorLabel(directorId?: number | null) {
 if (!directorId) return ''
 const director = directors.value.find(item => item.id === directorId)
 return director?.label || `Diretor #${directorId}`
}

function formatDate(value?: string | null) {
 if (!value) return ''
 return new Intl.DateTimeFormat('pt-PT').format(new Date(value))
}

function statusLabel(status?: string) {
 if (status === 'active') return 'Ativo'
 if (status === 'replaced') return 'Substituído'
 if (status === 'ended') return 'Terminado'
 if (status === 'temporarily_suspended') return 'Suspenso'
 return status || 'Registo'
}

function statusColor(status?: string): 'success' | 'neutral' | 'warning' {
 if (status === 'active') return 'success'
 if (status === 'replaced') return 'neutral'
 if (status === 'ended') return 'warning'
 if (status === 'temporarily_suspended') return 'warning'
 return 'neutral'
}

function reasonLabel(value?: string | null) {
 if (!value) return ''
 return reasonLabels[value] || value
}

function historyDirectorLabel(item: SuperDirectorClassGroupDirectorHistoryItem) {
 return item.director?.full_name || item.director?.email || 'Diretor'
}

function historyChangedByLabel(item: SuperDirectorClassGroupDirectorHistoryItem) {
 return item.changed_by?.full_name || item.changed_by?.email || ''
}

function historyMainDate(item: SuperDirectorClassGroupDirectorHistoryItem) {
 return item.effective_from || item.assigned_at || item.changed_at || null
}

function historyReason(item: SuperDirectorClassGroupDirectorHistoryItem) {
 return reasonLabel(item.replacement_reason || item.end_reason || null)
}

function historyNote(item: SuperDirectorClassGroupDirectorHistoryItem) {
 return item.replacement_note || item.end_note || ''
}

function openAction(type: typeof actionType.value, row: ScopeRow) {
 actionType.value = type
 actionRow.value = row
 actionError.value = ''
 actionForm.newDirectorId = undefined
 actionForm.reason = ''
 actionForm.note = ''
 actionForm.effectiveFrom = new Date().toISOString().slice(0, 10)
 actionOpen.value = true
}

async function submitAction() {
 if (!auth.state.accessToken || !group.value || !actionRow.value) return
 saving.value = true
 actionError.value = ''
 success.value = ''
 try {
 const action = actionType.value
 group.value = await changeSuperDirectorGroupClassDirector(auth.state.accessToken, group.value.id, {
 action,
 class_group_id: actionRow.value.class_group_id,
 current_director_id: action === 'replace' || action === 'clear' ? currentDirectorId.value : null,
 new_director_id: action === 'assign' || action === 'replace' || action === 'reactivate' ? actionForm.newDirectorId || null : null,
 reason: actionForm.reason,
 note: actionForm.note,
 effective_from: actionForm.effectiveFrom,
 temporary_supervision: action === 'clear'
 })
 success.value = 'Responsabilidade atualizada.'
 actionOpen.value = false
 } catch (caught) {
 actionError.value = summarizeSuperDirectorError(caught, 'Não foi possível atualizar a responsabilidade da turma.')
 } finally {
 saving.value = false
 }
}

async function openHistory(row: ScopeRow) {
 if (!auth.state.accessToken) return
 historyRow.value = row
 historyOpen.value = true
 historyLoading.value = true
 historyError.value = ''
 historyItems.value = []
 try {
 const response = await fetchSuperDirectorClassGroupDirectorHistory(auth.state.accessToken, row.class_group_id)
 historyItems.value = response.results || []
 } catch (caught) {
 historyError.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o histórico da turma.')
 } finally {
 historyLoading.value = false
 }
}

onMounted(loadData)
</script>

<template>
 <UDashboardPanel id="super-director-class-directors">
 <template #header>
 <UDashboardNavbar title="Diretores por turma">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <p class="text-sm text-toned">Área de responsabilidade</p>
 <h1 class="text-xl font-semibold text-highlighted">
 {{ course?.code ? `${course?.name} (${course?.code})` : course?.name || 'Diretores por turma' }}
 </h1>
 <p class="mt-1 text-sm text-toned">Ano letivo em gestão: <span class="font-medium text-highlighted">{{ schoolYearCode || '—' }}</span></p>
 </div>
<UButton color="neutral" variant="subtle" icon="i-lucide-arrow-left" label="Voltar às áreas" @click="router.push('/super-director/groups')" />
 </div>

 <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
 <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

 <UPageCard variant="subtle">
 <template #body>
 <div class="grid gap-3 lg:grid-cols-[minmax(220px,1fr)_220px_220px]">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Pesquisar turma ou diretor" />
 <USelect v-model="filters.state" :items="stateOptions" />
 <USelect v-model="filters.curricularYear" :items="curricularYearOptions" />
 </div>
 </template>
 </UPageCard>

 <div v-if="loading" class="rounded-lg border border-default px-4 py-8 text-sm text-toned">
 A carregar diretores por turma...
 </div>

 <div v-else class="overflow-hidden rounded-lg border border-default">
 <div class="hidden border-b border-default bg-muted/40 px-5 py-3 text-xs font-medium uppercase tracking-wide text-toned lg:grid lg:grid-cols-[120px_120px_minmax(360px,1fr)_420px] lg:items-center lg:gap-5">
 <span>Ano</span>
 <span>Turma</span>
 <span>Diretor responsável</span>
 <span class="text-right">Ações</span>
 </div>

 <div v-if="filteredRows.length === 0" class="px-4 py-8 text-center text-sm text-toned">
 Não existem turmas para os filtros selecionados.
 </div>

 <div
 v-for="row in filteredRows"
 :key="row.id"
 class="grid gap-4 border-b border-default px-5 py-4 last:border-b-0 lg:grid-cols-[120px_120px_minmax(360px,1fr)_420px] lg:items-center lg:gap-5"
 >
 <div>
 <p class="text-xs font-medium uppercase tracking-wide text-toned lg:hidden">Ano</p>
 <p class="text-sm text-highlighted">{{ row.curricular_year }}.º ano</p>
 </div>
 <div>
 <p class="text-xs font-medium uppercase tracking-wide text-toned lg:hidden">Turma</p>
 <p class="text-sm font-medium text-highlighted">{{ row.class_group_code }}</p>
 </div>
 <div class="min-w-0">
 <p class="text-xs font-medium uppercase tracking-wide text-toned lg:hidden">Diretor responsável</p>
 <div class="mt-1 flex min-w-0 flex-wrap items-center gap-2 lg:mt-0">
 <UBadge v-if="row.director_ids.length" color="success" variant="soft" :label="directorLabel(row.director_ids[0])" />
 <UBadge v-else-if="row.state === 'unassigned_standby'" color="warning" variant="soft" label="Sem Diretor ativo" />
 <UBadge v-else color="neutral" variant="soft" label="Sem Diretor atribuído" />
 </div>
 <p v-if="row.director_ids.length && row.active_since" class="mt-1 text-xs text-toned">Ativo desde {{ formatDate(row.active_since) }}</p>
 <p v-if="!row.director_ids.length" class="mt-1 text-xs text-toned">
 {{ row.state === 'unassigned_standby' ? 'Supervisão temporária pelo Super Diretor.' : 'Aguardando estágio inicial.' }}
 </p>
 </div>
 <div class="flex flex-wrap items-center gap-2 lg:justify-end">
 <TableActionButton v-if="row.director_ids.length" label="Substituir Diretor" icon="i-lucide-user-round-pen" @click="openAction('replace', row)" />
 <TableActionButton v-if="row.director_ids.length" label="Colocar sem Diretor de Curso" icon="i-lucide-user-minus" color="warning" @click="openAction('clear', row)" />
 <TableActionButton v-if="!row.director_ids.length && row.state === 'never_assigned'" label="Atribuir Diretor" icon="i-lucide-user-plus" color="primary" @click="openAction('assign', row)" />
 <TableActionButton v-if="!row.director_ids.length && row.state === 'unassigned_standby'" label="Reativar/Atribuir" icon="i-lucide-user-check" color="primary" @click="openAction('reactivate', row)" />
 <TableActionButton v-if="row.has_history" label="Ver histórico" icon="i-lucide-history" @click="openHistory(row)" />
 </div>
 </div>
 </div>
 </div>

 <UModal v-model:open="actionOpen" :title="actionTitle" description="Registe a alteração da responsabilidade por turma.">
 <template #body>
 <div class="space-y-4">
 <UAlert v-if="actionError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="actionError" />

 <div class="rounded-lg border border-default px-4 py-3 text-sm">
 <div class="grid gap-2 sm:grid-cols-2">
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Turma</p>
 <p class="font-medium text-highlighted">{{ actionRow?.class_group_code || '—' }}</p>
 </div>
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">{{ currentDirectorId ? 'Diretor atual' : 'Estado atual' }}</p>
 <p class="font-medium text-highlighted">
 {{ currentDirectorId ? directorLabel(currentDirectorId) : actionRow?.state === 'never_assigned' ? 'Sem Diretor atribuído' : 'Sem Diretor ativo' }}
 </p>
 </div>
 </div>
 </div>

 <UAlert
 v-if="actionType === 'clear'"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 title="A supervisão ficará temporariamente pelo Super Diretor."
 description="Use esta opção quando não existe substituto imediato. A turma fica sinalizada como sem Diretor de Curso ativo."
 />

 <UFormField v-if="actionType === 'assign'" label="Diretor a atribuir" required>
 <USelectMenu v-model="actionForm.newDirectorId" :items="directors" value-key="id" label-key="label" :filter-fields="['search', 'label', 'email']" :search-input="{ placeholder: 'Pesquisar diretor' }" placeholder="Selecionar Diretor" />
 </UFormField>

 <UFormField v-if="actionType === 'replace'" label="Novo Diretor" required>
 <USelectMenu v-model="actionForm.newDirectorId" :items="replacementDirectorOptions" value-key="id" label-key="label" :filter-fields="['search', 'label', 'email']" :search-input="{ placeholder: 'Pesquisar diretor' }" placeholder="Selecionar Diretor" />
 </UFormField>

 <UFormField v-if="actionType === 'reactivate'" label="Diretor a atribuir" required>
 <USelectMenu v-model="actionForm.newDirectorId" :items="directors" value-key="id" label-key="label" :filter-fields="['search', 'label', 'email']" :search-input="{ placeholder: 'Pesquisar diretor' }" placeholder="Selecionar Diretor" />
 </UFormField>

 <div class="grid gap-4 sm:grid-cols-2">
 <UFormField v-if="actionType === 'replace' || actionType === 'clear'" label="Motivo" required>
 <USelect v-model="actionForm.reason" :items="reasonOptions" placeholder="Selecionar motivo" />
 </UFormField>
 <UFormField label="Data efetiva" required>
 <UInput v-model="actionForm.effectiveFrom" type="date" />
 </UFormField>
 </div>

 <UFormField label="Nota">
 <UTextarea v-model="actionForm.note" :rows="3" placeholder="Nota opcional." />
 </UFormField>

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="actionOpen = false" />
 <UButton
 :label="actionType === 'assign' ? 'Atribuir Diretor' : actionType === 'clear' ? 'Colocar sem DC' : actionType === 'replace' ? 'Substituir Diretor' : 'Reativar Diretor'"
 :loading="saving"
 @click="submitAction"
 />
 </div>
 </div>
 </template>
 </UModal>

 <UModal v-model:open="historyOpen" title="Histórico da turma" description="Consulte as alterações de responsabilidade desta turma.">
 <template #body>
 <div class="space-y-4">
 <div class="rounded-lg border border-default px-4 py-3 text-sm">
 <div class="grid gap-3 sm:grid-cols-4">
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Ano de escolaridade</p>
 <p class="font-medium text-highlighted">{{ historyRow?.curricular_year || '—' }}.º ano</p>
 </div>
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Turma</p>
 <p class="font-medium text-highlighted">{{ historyRow?.class_group_code || '—' }}</p>
 </div>
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Ano letivo</p>
 <p class="font-medium text-highlighted">{{ schoolYearCode || '—' }}</p>
 </div>
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Diretor atual</p>
 <p class="font-medium text-highlighted">
 {{ activeHistoryItem ? historyDirectorLabel(activeHistoryItem) : 'Sem Diretor ativo' }}
 </p>
 </div>
 </div>
 </div>

 <UAlert v-if="historyError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="historyError" />

 <div v-if="historyLoading" class="rounded-lg border border-default px-4 py-6 text-sm text-toned">
 A carregar histórico...
 </div>

 <div v-else-if="historyItems.length === 0" class="rounded-lg border border-default px-4 py-6 text-sm text-toned">
 Ainda não existem alterações registados para esta turma.
 </div>

 <div v-else class="space-y-4">
 <div class="rounded-lg border border-default px-4 py-3 text-sm">
 <div class="grid gap-3 sm:grid-cols-3">
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Registos</p>
 <p class="font-medium text-highlighted">{{ historyItems.length }}</p>
 </div>
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Responsabilidade atual</p>
 <p class="font-medium text-highlighted">{{ activeHistoryItem ? historyDirectorLabel(activeHistoryItem) : 'Supervisão temporária pelo Super Diretor' }}</p>
 </div>
 <div>
 <p class="text-xs uppercase tracking-wide text-toned">Registos anteriores</p>
 <p class="font-medium text-highlighted">{{ previousHistoryItems.length }}</p>
 </div>
 </div>
 </div>

 <div
 v-for="item in historyItems"
 :key="item.id"
 class="rounded-lg border border-default px-4 py-3"
 >
 <div class="flex flex-wrap items-start justify-between gap-3">
 <div class="min-w-0">
 <div class="flex flex-wrap items-center gap-2">
 <UBadge :color="statusColor(item.status)" variant="soft" :label="statusLabel(item.status)" />
 <span class="text-sm font-medium text-highlighted">{{ historyDirectorLabel(item) }}</span>
 </div>
 <p v-if="historyReason(item)" class="mt-2 text-sm text-toned">
 Motivo: <span class="text-highlighted">{{ historyReason(item) }}</span>
 </p>
 <p v-if="historyNote(item)" class="mt-1 text-sm text-toned">
 Nota: <span class="text-highlighted">{{ historyNote(item) }}</span>
 </p>
 <p v-if="historyChangedByLabel(item)" class="mt-2 text-xs text-toned">
 Registado por {{ historyChangedByLabel(item) }}
 </p>
 </div>
 <div class="shrink-0 text-right text-xs text-toned">
 <p v-if="historyMainDate(item)">Data efetiva</p>
 <p v-if="historyMainDate(item)" class="font-medium text-highlighted">{{ formatDate(historyMainDate(item)) }}</p>
 <p v-if="item.ended_at" class="mt-2">Fim: <span class="font-medium text-highlighted">{{ formatDate(item.ended_at) }}</span></p>
 </div>
 </div>
 </div>
 </div>

 <div class="flex justify-end">
 <UButton label="Fechar" color="neutral" variant="subtle" @click="historyOpen = false" />
 </div>
 </div>
 </template>
 </UModal>
 </template>
 </UDashboardPanel>
</template>
