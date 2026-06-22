<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useAuthStore } from '../../stores/auth'
import { fetchPlatformContext, type SchoolYear } from '../../utils/platformAdmin'
import {
  approveSuperDirectorTimesheet,
  fetchAvailableSchoolYears,
  fetchSuperDirectorTimesheets,
  formatSuperDirectorDate,
  rejectSuperDirectorTimesheet,
  summarizeSuperDirectorError,
  timesheetStatusLabel,
  type SuperDirectorTimesheet
} from '../../utils/superDirector'

const auth = useAuthStore()
const CONTEXT_YEAR = '__context_year__'
const ALL_STATUSES = '__all_statuses__'

const loading = ref(false)
const acting = ref(false)
const error = ref('')
const success = ref('')
const activeYearCode = ref('')
const items = ref<SuperDirectorTimesheet[]>([])
const schoolYears = ref<SchoolYear[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const actionTarget = ref<SuperDirectorTimesheet | null>(null)
const detailTarget = ref<SuperDirectorTimesheet | null>(null)

const detailOpen = ref(false)
const approveOpen = ref(false)
const rejectOpen = ref(false)
const rejectionReason = ref('')

const filters = reactive({
  school_year: CONTEXT_YEAR,
  status: ALL_STATUSES,
  search: '',
  course: '',
  company: ''
})

const yearOptions = computed(() => {
  const options = [{ label: 'Ano letivo em contexto', value: CONTEXT_YEAR }]
  schoolYears.value.forEach(item => {
    options.push({ label: item.code, value: item.code })
  })
  return options
})

const statusOptions = [
  { label: 'Todos os estados', value: ALL_STATUSES },
  { label: 'Rascunho', value: 'draft' },
  { label: 'Submetido', value: 'submitted' },
  { label: 'Aprovado', value: 'approved' },
  { label: 'Rejeitado', value: 'rejected' }
]

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 },
  { label: '100', value: 100 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

function canApproveOrReject(item: SuperDirectorTimesheet) {
  return String(item.status || '').trim().toLowerCase() === 'submitted'
}

async function loadSupportData() {
  if (!auth.state.accessToken) return

  try {
    const [context, years] = await Promise.all([
      fetchPlatformContext(auth.state.accessToken),
      fetchAvailableSchoolYears(auth.state.accessToken)
    ])

    activeYearCode.value = context.active_school_year?.code || ''
    schoolYears.value = years
  } catch {
    activeYearCode.value = ''
    schoolYears.value = []
  }
}

async function loadTimesheets() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorTimesheets(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      search: filters.search || undefined,
      status: filters.status !== ALL_STATUSES ? filters.status : undefined,
      course: filters.course || undefined,
      company: filters.company || undefined,
      school_year: filters.school_year !== CONTEXT_YEAR ? filters.school_year : undefined
    })

    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os registos de horas.')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.school_year = CONTEXT_YEAR
  filters.status = ALL_STATUSES
  filters.search = ''
  filters.course = ''
  filters.company = ''
  page.value = 1
}

function openApprove(item: SuperDirectorTimesheet) {
  actionTarget.value = item
  approveOpen.value = true
}

function openDetail(item: SuperDirectorTimesheet) {
  detailTarget.value = item
  detailOpen.value = true
}

function openReject(item: SuperDirectorTimesheet) {
  actionTarget.value = item
  rejectionReason.value = ''
  rejectOpen.value = true
}

async function submitApprove() {
  if (!auth.state.accessToken || !actionTarget.value?.id) return

  acting.value = true
  error.value = ''
  success.value = ''

  try {
    await approveSuperDirectorTimesheet(auth.state.accessToken, actionTarget.value.id)
    approveOpen.value = false
    success.value = 'Registo de horas aprovado com sucesso.'
    await loadTimesheets()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível aprovar o registo de horas.')
  } finally {
    acting.value = false
    actionTarget.value = null
  }
}

async function submitReject() {
  if (!auth.state.accessToken || !actionTarget.value?.id) return

  acting.value = true
  error.value = ''
  success.value = ''

  try {
    await rejectSuperDirectorTimesheet(auth.state.accessToken, actionTarget.value.id, rejectionReason.value.trim())
    rejectOpen.value = false
    success.value = 'Registo de horas rejeitado com sucesso.'
    rejectionReason.value = ''
    await loadTimesheets()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível rejeitar o registo de horas.')
  } finally {
    acting.value = false
    actionTarget.value = null
  }
}

watch(
  () => [page.value, pageSize.value, filters.school_year, filters.status, filters.search, filters.course, filters.company],
  async () => {
    await loadTimesheets()
  }
)

watch(
  () => [filters.school_year, filters.status, filters.search, filters.course, filters.company],
  () => {
    page.value = 1
  }
)

onMounted(async () => {
  await loadSupportData()
  await loadTimesheets()
})
</script>

<template>
  <UDashboardPanel id="super-director-timesheets">
    <template #header>
      <UDashboardNavbar title="Supervisão transversal">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Acompanhamento de registos de horas"
          description="Supervisão transversal dos registos de horas e das situações que exigem decisão."
          icon="i-lucide-clock-3"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="activeYearCode"
                color="info"
                variant="soft"
                icon="i-lucide-calendar-check-2"
                :title="`Ano letivo em contexto: ${activeYearCode}`"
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

              <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                <UFormField label="Pesquisar">
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Aluno ou texto livre" />
                </UFormField>

                <UFormField label="Ano letivo">
                  <USelect v-model="filters.school_year" :items="yearOptions" />
                </UFormField>

                <UFormField label="Estado">
                  <USelect v-model="filters.status" :items="statusOptions" />
                </UFormField>

                <UFormField label="Curso">
                  <UInput v-model="filters.course" placeholder="ID, código ou nome" />
                </UFormField>

                <UFormField label="Empresa">
                  <UInput v-model="filters.company" placeholder="ID, UUID, nome ou email" />
                </UFormField>

                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="flex justify-end">
                <UButton
                  label="Limpar filtros"
                  color="neutral"
                  variant="outline"
                  icon="i-lucide-rotate-ccw"
                  @click="resetFilters"
                />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="px-4 py-3 text-left font-medium text-toned">Data</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Aluno</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Empresa</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Minutos</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>

                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        A carregar registos de horas...
                      </td>
                    </tr>

                    <tr v-else-if="items.length === 0">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        Não existem registos de horas para apresentar.
                      </td>
                    </tr>

                    <tr v-for="item in items" :key="item.id">
                      <td class="px-4 py-3 text-toned">
                        {{ formatSuperDirectorDate(item.date) }}
                      </td>
                      <td class="px-4 py-3 font-medium text-highlighted">
                        {{ item.student_label || item.student_email || `#${item.student}` }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.company_name || '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.total_minutes ?? '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ timesheetStatusLabel(item.status) }}
                      </td>
                      <td class="px-4 py-3">
                        <div class="flex flex-wrap gap-2">
                          <TableActionButton
                            label="Ver detalhe"
                            icon="i-lucide-eye"
                            @click="openDetail(item)"
                          />
                          <TableActionButton
                            v-if="canApproveOrReject(item)"
                            label="Aprovar"
                            icon="i-lucide-check"
                            color="success"
                            @click="openApprove(item)"
                          />
                          <TableActionButton
                            v-if="canApproveOrReject(item)"
                            label="Rejeitar"
                            icon="i-lucide-x"
                            color="error"
                            @click="openReject(item)"
                          />
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">
                  {{ total }} registo(s) encontrado(s).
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
    v-model:open="detailOpen"
    title="Detalhe do registo"
    description="Contexto do registo de horas selecionado."
  >
    <template #body>
      <div class="grid gap-2 text-sm">
        <p><span class="font-medium text-highlighted">Data:</span> {{ formatSuperDirectorDate(detailTarget?.date) }}</p>
        <p><span class="font-medium text-highlighted">Aluno:</span> {{ detailTarget?.student_label || detailTarget?.student_email || detailTarget?.student || '—' }}</p>
        <p><span class="font-medium text-highlighted">Empresa:</span> {{ detailTarget?.company_name || '—' }}</p>
        <p><span class="font-medium text-highlighted">Curso:</span> {{ detailTarget?.course_name || '—' }}</p>
        <p><span class="font-medium text-highlighted">Minutos:</span> {{ detailTarget?.total_minutes ?? '—' }}</p>
        <p><span class="font-medium text-highlighted">Estado:</span> {{ timesheetStatusLabel(detailTarget?.status) }}</p>
        <p><span class="font-medium text-highlighted">Notas:</span> {{ detailTarget?.notes || '—' }}</p>

        <div class="flex justify-end">
          <UButton label="Fechar" color="neutral" variant="subtle" @click="detailOpen = false" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="approveOpen"
    title="Aprovar registo de horas"
    description="Confirme a aprovação do registo selecionado."
  >
    <template #body>
      <div class="space-y-4">
        <p class="text-sm text-toned">
          {{ actionTarget?.student_label || actionTarget?.student_email || 'Registo selecionado' }}
          em {{ formatSuperDirectorDate(actionTarget?.date) }}.
        </p>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="approveOpen = false" />
          <UButton label="Aprovar" color="success" :loading="acting" @click="submitApprove" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="rejectOpen"
    title="Rejeitar registo de horas"
    description="Pode indicar um motivo de rejeição."
  >
    <template #body>
      <div class="space-y-4">
        <UFormField label="Motivo da rejeição">
          <UTextarea
            v-model="rejectionReason"
            :rows="3"
            placeholder="Motivo opcional"
          />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="rejectOpen = false" />
          <UButton label="Rejeitar" color="error" :loading="acting" @click="submitReject" />
        </div>
      </div>
    </template>
  </UModal>
</template>
