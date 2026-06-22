<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  assignmentOperationalStateColor,
  assignmentOperationalStateLabel,
  companyAssignmentStatusLabel,
  fetchCompanyInternships,
  fetchCompanyStatus,
  summarizeCompanyResponseError,
  type CompanyInternshipListItem
} from '../../utils/companyArea'

const auth = useAuthStore()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<CompanyInternshipListItem[]>([])
const search = ref('')
const selectedStatus = ref('all')
const selectedResponsibility = ref('all')
const page = ref(1)
const pageSize = ref(10)

const statusOptions = [
  { label: 'Todos os estados', value: 'all' },
  { label: 'Em curso', value: 'accepted' },
  { label: 'Interrupção pedida', value: 'interruption_requested' }
]
const responsibilityOptions = [
  { label: 'Todas', value: 'all' },
  { label: 'Empresa', value: 'institutional_company' },
  { label: 'Tutor', value: 'assigned_to_tutor' },
  { label: 'Requer atenção', value: 'attention' }
]
const pageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

const operationalItems = computed(() =>
  items.value.filter(item => ['accepted', 'interruption_requested'].includes(String(item.status || '').trim().toLowerCase()))
)
const filteredItems = computed(() => {
  const query = search.value.trim().toLowerCase()
  return operationalItems.value.filter((item) => {
    const status = String(item.status || '').trim().toLowerCase()
    const responsibility = String(item.assignment_operational_state || '').trim().toLowerCase()
    if (selectedStatus.value !== 'all' && status !== selectedStatus.value) return false
    if (selectedResponsibility.value === 'attention' && !['needs_reassignment', 'orphaned'].includes(responsibility)) return false
    if (selectedResponsibility.value !== 'all' && selectedResponsibility.value !== 'attention' && responsibility !== selectedResponsibility.value) return false
    if (!query) return true
    return [
      item.student_name,
      item.student_email,
      item.course_name,
      item.class_group,
      item.company_tutor_name
    ].some(value => String(value || '').toLowerCase().includes(query))
  })
})
const attentionItems = computed(() =>
  operationalItems.value.filter(item => ['needs_reassignment', 'orphaned'].includes(String(item.assignment_operational_state || '').trim().toLowerCase()))
)
const totalPages = computed(() => Math.max(1, Math.ceil(filteredItems.value.length / pageSize.value)))
const paginatedItems = computed(() => {
  const safePage = Math.min(page.value, totalPages.value)
  const start = (safePage - 1) * pageSize.value
  return filteredItems.value.slice(start, start + pageSize.value)
})

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('pt-PT')
}

function openAssignment(id?: string | number) {
  if (!id) return
  void router.push(`/company/assignments/${id}`)
}

async function loadPage() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const [status, internships] = await Promise.all([
      fetchCompanyStatus(auth.state.accessToken),
      fetchCompanyInternships(auth.state.accessToken, { page_size: 200 })
    ])
    activeYearCode.value = status.active_school_year_code || ''
    items.value = internships.items
  } catch (caught) {
    error.value = summarizeCompanyResponseError(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível carregar os estágios em curso.'
    )
    items.value = []
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadPage()
})

watch([search, selectedStatus, selectedResponsibility, pageSize], () => {
  page.value = 1
})

watch(totalPages, (total) => {
  if (page.value > total) page.value = total
})
</script>

<template>
  <UDashboardPanel id="company-assignments">
    <template #header>
      <UDashboardNavbar title="Área da empresa">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-xl font-semibold text-highlighted">Estágios em curso</h1>
            <p class="text-sm text-toned">
              Consulte os estágios atualmente em acompanhamento na empresa.
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <UButton
              color="neutral"
              variant="outline"
              icon="i-lucide-rotate-ccw"
              :loading="loading"
              label="Atualizar"
              @click="loadPage"
            />
          </div>
        </div>

        <UPageCard
          title="Estágios"
          icon="i-lucide-book-user"
          variant="subtle"
          class="w-full"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="activeYearCode"
                color="info"
                variant="soft"
                icon="i-lucide-calendar-check-2"
                :title="`Ano letivo em contexto: ${activeYearCode}`"
                description="Esta área mostra os estágios da empresa e permite acompanhar o respetivo diário de estágio em modo de consulta."
              />

              <UAlert
                v-if="error"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="error"
              />

              <UAlert
                v-if="attentionItems.length"
                color="warning"
                variant="soft"
                icon="i-lucide-triangle-alert"
                :title="`${attentionItems.length} estágio(s) requerem atenção`"
                description="Existem estágios sem tutor ou com inconsistência. Abra o detalhe para atribuir ou substituir tutor."
              />

              <div class="grid gap-3 lg:grid-cols-[minmax(260px,1fr)_220px_220px_180px]">
                <UFormField label="Pesquisar">
                  <UInput
                    v-model="search"
                    icon="i-lucide-search"
                    placeholder="Aluno, curso, turma ou tutor"
                  />
                </UFormField>
                <UFormField label="Estado">
                  <USelect v-model="selectedStatus" :items="statusOptions" />
                </UFormField>
                <UFormField label="Responsabilidade">
                  <USelect v-model="selectedResponsibility" :items="responsibilityOptions" />
                </UFormField>
                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[860px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Nome do aluno</th>
                      <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                      <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Curso</th>
                      <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Turma</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Ano de escolaridade</th>
                      <th class="w-[9%] px-4 py-3 text-left font-medium text-toned">Início</th>
                      <th class="w-[9%] px-4 py-3 text-left font-medium text-toned">Fim</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estado do estágio</th>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Responsabilidade</th>
                      <th class="w-[96px] px-4 py-3 text-left font-medium text-toned">Ação</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="10" class="px-4 py-6 text-center text-toned">A carregar estágios...</td>
                    </tr>
                    <tr v-else-if="filteredItems.length === 0">
                      <td colspan="10" class="px-4 py-6 text-center text-toned">Não existem estágios para os filtros selecionados.</td>
                    </tr>
                    <tr v-for="item in paginatedItems" :key="item.id">
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.student_name" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.student_email" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.course_name" />
                      </td>
                      <td class="px-4 py-3 text-toned">{{ item.class_group || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ item.curricular_year || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ formatDate(item.internship_start_date) }}</td>
                      <td class="px-4 py-3 text-toned">{{ formatDate(item.internship_end_date) }}</td>
                      <td class="px-4 py-3">
                        <UBadge
                          :color="String(item.status || '').trim().toLowerCase() === 'interruption_requested' ? 'warning' : 'success'"
                          variant="subtle"
                        >
                          {{ companyAssignmentStatusLabel(item.status) }}
                        </UBadge>
                      </td>
                      <td class="px-4 py-3">
                        <div class="space-y-1">
                          <UBadge :color="assignmentOperationalStateColor(item.assignment_operational_state)" variant="subtle">
                            {{ assignmentOperationalStateLabel(item.assignment_operational_state) }}
                          </UBadge>
                          <p v-if="item.company_tutor_name" class="truncate text-xs text-muted">
                            {{ item.company_tutor_name }}
                          </p>
                        </div>
                      </td>
                      <td class="px-4 py-3">
                        <TableActionButton
                          :label="String(item.assignment_operational_state || '').trim().toLowerCase() === 'needs_reassignment' ? 'Atribuir tutor' : 'Ver detalhe'"
                          :icon="String(item.assignment_operational_state || '').trim().toLowerCase() === 'needs_reassignment' ? 'i-lucide-user-plus' : 'i-lucide-eye'"
                          @click="openAssignment(item.id)"
                        />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">{{ filteredItems.length }} estágio(s) encontrado(s).</p>
                <UPagination
                  :page="page"
                  :items-per-page="pageSize"
                  :total="filteredItems.length"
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
</template>
