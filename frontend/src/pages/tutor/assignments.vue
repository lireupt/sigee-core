<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  companyAssignmentStatusLabel,
  type CompanyInternshipListItem
} from '../../utils/companyArea'
import { fetchTutorAssignments, type TutorAssignmentListItem } from '../../utils/tutorArea'

const auth = useAuthStore()
const router = useRouter()

const items = ref<TutorAssignmentListItem[]>([])
const loading = ref(false)
const error = ref('')

const activeYearCode = computed(() => {
  const code = items.value.find(item => item.school_year)?.school_year
  return code || ''
})

const operationalItems = computed(() =>
  items.value.filter(item => ['accepted', 'interruption_requested'].includes(String(item.status || '').trim().toLowerCase()))
)

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('pt-PT')
}

function openAssignment(id?: string | number) {
  if (!id) return
  void router.push(`/tutor/assignments/${id}`)
}

function asCompanyListItem(item: TutorAssignmentListItem): CompanyInternshipListItem {
  return item as unknown as CompanyInternshipListItem
}

async function loadPage() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    items.value = await fetchTutorAssignments(auth.state.accessToken)
  } catch {
    error.value = 'Não foi possível carregar os estágios em curso.'
    items.value = []
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadPage()
})
</script>

<template>
  <UDashboardPanel id="tutor-assignments">
    <template #header>
      <UDashboardNavbar title="Área do tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Estágios em curso"
          description="Consulta dos estágios atualmente em acompanhamento na empresa."
          icon="i-lucide-book-user"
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
                description="Esta área mostra os estágios atribuídos ao tutor e permite acompanhar o respetivo diário de estágio."
              />

              <UAlert
                v-if="error"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="error"
              />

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
                    <tr v-else-if="operationalItems.length === 0">
                      <td colspan="10" class="px-4 py-6 text-center text-toned">Não existem estágios para apresentar neste momento.</td>
                    </tr>
                    <tr v-for="item in operationalItems" :key="item.id">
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
                      <td class="px-4 py-3 text-toned">{{ asCompanyListItem(item).curricular_year || '—' }}</td>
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
                          <UBadge color="success" variant="subtle">
                            Tutor atribuído
                          </UBadge>
                          <p v-if="item.company_location_name" class="truncate text-xs text-muted">
                            {{ item.company_location_name }}
                          </p>
                        </div>
                      </td>
                      <td class="px-4 py-3">
                        <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openAssignment(item.id)" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>
</template>
