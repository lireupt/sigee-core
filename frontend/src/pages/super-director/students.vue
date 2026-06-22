<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
  enrollmentStatusLabel,
  fetchSuperDirectorStudents,
  summarizeSuperDirectorError,
  superDirectorStudentLabel,
  type SuperDirectorStudent
} from '../../utils/superDirector'

const auth = useAuthStore()
const router = useRouter()
const ALL_STATUSES = 'all'

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const items = ref<SuperDirectorStudent[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
  search: '',
  status: ALL_STATUSES
})

const statusOptions = [
  { label: 'Todos os estados', value: ALL_STATUSES },
  { label: 'Ativo', value: 'enrolled' },
  { label: 'Suspenso', value: 'suspended' },
  { label: 'Concluído', value: 'completed' },
  { label: 'Transferido', value: 'transferred_out' },
  { label: 'Desistente', value: 'dropped_out' }
]

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 },
  { label: '100', value: 100 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

async function loadSupportData() {
  if (!auth.state.accessToken) return

  try {
    const context = await fetchPlatformContext(auth.state.accessToken)
    activeYearCode.value = context.active_school_year?.code || ''
  } catch {
    activeYearCode.value = ''
  }
}

async function loadStudents() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorStudents(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      search: filters.search || undefined,
      status: filters.status !== ALL_STATUSES ? filters.status : undefined
    })

    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os estudantes.')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.search = ''
  filters.status = ALL_STATUSES
  page.value = 1
}

function openDetail(studentId?: number | string) {
  if (!studentId) return
  void router.push(`/super-director/students/${studentId}`)
}

watch(
  () => [page.value, pageSize.value, filters.search, filters.status],
  async () => {
    await loadStudents()
  }
)

watch(
  () => [filters.search, filters.status],
  () => {
    page.value = 1
  }
)

onMounted(async () => {
  await loadSupportData()
  await loadStudents()
})
</script>

<template>
  <UDashboardPanel id="super-director-students">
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
          title="Acompanhamento de estudantes"
          description="Leitura transversal das matrículas e do estado dos estudantes na área de responsabilidade."
          icon="i-lucide-graduation-cap"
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

              <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                <UFormField label="Pesquisar">
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome, email ou processo" />
                </UFormField>

                <UFormField label="Estado">
                  <USelect v-model="filters.status" :items="statusOptions" />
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
                <table class="w-full min-w-[760px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Nome</th>
                      <th class="w-[9%] px-4 py-3 text-left font-medium text-toned">Processo</th>
                      <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                      <th class="w-[19%] px-4 py-3 text-left font-medium text-toned">Curso</th>
                      <th class="w-[7%] px-4 py-3 text-left font-medium text-toned">Turma</th>
                      <th class="w-[9%] px-4 py-3 text-left font-medium text-toned">Ano de escolaridade</th>
                      <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Ação</th>
                    </tr>
                  </thead>

                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="8" class="px-4 py-6 text-center text-toned">
                        A carregar estudantes...
                      </td>
                    </tr>

                    <tr v-else-if="items.length === 0">
                      <td colspan="8" class="px-4 py-6 text-center text-toned">
                        Não existem estudantes para apresentar.
                      </td>
                    </tr>

                    <tr v-for="item in items" :key="item.student_id">
                      <td class="px-4 py-3 font-medium text-highlighted">
                        <TableText :value="superDirectorStudentLabel(item)" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.student_number || '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.student_email" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.course_name" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.class_group || '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.curricular_year || '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ enrollmentStatusLabel(item.status) }}
                      </td>
                      <td class="px-4 py-3">
                        <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openDetail(item.student_id)" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">
                  {{ total }} estudante(s) encontrado(s).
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
</template>
