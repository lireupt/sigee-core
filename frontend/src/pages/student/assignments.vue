<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useLoading } from '../../composables/useLoading'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import {
  fetchAssignmentFollowUpRecords,
  followUpContactTypeLabel,
  followUpParticipantLabel,
  followUpVisibilityColor,
  followUpVisibilityLabel,
  type InternshipFollowUpRecord
} from '../../utils/followUpRecords'
import {
  acceptStudentAssignment,
  declineStudentAssignment,
  fetchStudentAssignments,
  formatStudentDate,
  formatStudentDateTime,
  studentAssignmentStatusColor,
  studentAssignmentStatusLabel,
  studentAssignmentSummary,
  summarizeStudentAssignmentActionError,
  type StudentAssignment
} from '../../utils/student'

const auth = useAuthStore()
const { withLoading } = useLoading()
const { confirmAction } = useSystemDialog()
const loading = ref(false)
const actingId = ref<string | number | null>(null)
const error = ref('')
const success = ref('')
const items = ref<StudentAssignment[]>([])
const archiveStateItems = ref<StudentAssignment[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const selectedStatus = ref('proposed')
const followUpModalOpen = ref(false)
const followUpLoading = ref(false)
const followUpError = ref('')
const selectedAssignmentTitle = ref('')
const followUpRecords = ref<InternshipFollowUpRecord[]>([])

const statusOptions = [
  { label: 'Propostas recebidas', value: 'proposed' },
  { label: 'Aceites', value: 'accepted' },
  { label: 'Recusadas', value: 'declined' },
  { label: 'Concluídos', value: 'completed' }
]

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const proposedCount = computed(() => items.value.filter(item => String(item.status || '').toLowerCase() === 'proposed').length)
const allArchived = computed(() => archiveStateItems.value.length > 0 && archiveStateItems.value.every(item => item.archived_at !== null && item.archived_at !== undefined))
const statusGuidance = computed(() => {
  if (selectedStatus.value === 'proposed') {
    return 'Aqui surgem novas propostas enviadas pela direção de curso. Se estiver em recolocação depois de uma interrupção, a nova continuação também aparecerá nesta lista.'
  }
  if (selectedStatus.value === 'accepted') {
    return 'Aqui acompanha os estágios já aceites e em acompanhamento.'
  }
  if (selectedStatus.value === 'declined') {
    return 'Aqui ficam registados as propostas que decidiu não aceitar.'
  }
  if (selectedStatus.value === 'completed') {
    return 'Aqui consulta os estágios já concluídos.'
  }
  return 'Aqui encontra as propostas e estágios do seu percurso de estágio.'
})

function canRespond(item: StudentAssignment) {
  return String(item.status || '').trim().toLowerCase() === 'proposed' && actingId.value !== item.id
}

function isArchivedAssignment(item: StudentAssignment) {
  return item.archived_at !== null && item.archived_at !== undefined
}

function canViewFollowUp(item: StudentAssignment) {
  return ['accepted', 'completed', 'closed_early'].includes(String(item.status || '').trim().toLowerCase())
}

async function openFollowUpRecords(item: StudentAssignment) {
  if (!auth.state.accessToken || !item.id) return
  selectedAssignmentTitle.value = item.internship?.title || 'Estágio'
  followUpModalOpen.value = true
  followUpLoading.value = true
  followUpError.value = ''
  followUpRecords.value = []
  try {
    followUpRecords.value = await fetchAssignmentFollowUpRecords(auth.state.accessToken, item.id)
  } catch {
    followUpError.value = 'Não foi possível carregar os registos partilhados.'
  } finally {
    followUpLoading.value = false
  }
}

async function loadAssignments() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const [response, archiveResponse] = await Promise.all([
      fetchStudentAssignments(auth.state.accessToken, {
        page: page.value,
        page_size: pageSize.value,
        status: selectedStatus.value
      }),
      fetchStudentAssignments(auth.state.accessToken, { page: 1, page_size: 100 })
    ])
    items.value = response.items
    total.value = response.count
    archiveStateItems.value = archiveResponse.items
  } catch (caught) {
    error.value = summarizeStudentAssignmentActionError(caught, 'Não foi possível carregar as propostas e estágios.')
  } finally {
    loading.value = false
  }
}

async function respondToAssignment(item: StudentAssignment, action: 'accept' | 'decline') {
  if (!auth.state.accessToken || !item.id) return

  const question = action === 'accept'
    ? 'Aceitar esta proposta de estágio?'
    : 'Recusar esta proposta de estágio?'

  const confirmed = await confirmAction({
    title: question,
    description: action === 'accept'
      ? 'Depois de aceitar, o estágio segue para execução.'
      : 'Esta decisão fica registada no histórico da proposta.',
    confirmLabel: action === 'accept' ? 'Aceitar proposta' : 'Recusar proposta',
    color: action === 'accept' ? 'success' : 'warning'
  })
  if (!confirmed) return

  actingId.value = item.id
  error.value = ''
  success.value = ''

  try {
    await withLoading(action === 'accept' ? 'A aceitar proposta...' : 'A recusar proposta...', async () => {
      if (action === 'accept') {
        await acceptStudentAssignment(auth.state.accessToken as string, item.id)
        success.value = 'Proposta aceite com sucesso. O estágio segue agora para execução.'
      } else {
        await declineStudentAssignment(auth.state.accessToken as string, item.id)
        success.value = 'Proposta recusada com sucesso.'
      }
      await loadAssignments()
    })
  } catch (caught) {
    error.value = summarizeStudentAssignmentActionError(
      caught,
      action === 'accept'
        ? 'Não foi possível aceitar a proposta.'
        : 'Não foi possível recusar a proposta.'
    )
  } finally {
    actingId.value = null
  }
}

watch(
  () => [page.value, pageSize.value, selectedStatus.value],
  async () => {
    await loadAssignments()
  }
)

watch(
  () => [pageSize.value, selectedStatus.value],
  () => {
    page.value = 1
  }
)

onMounted(async () => {
  await loadAssignments()
})
</script>

<template>
  <UDashboardPanel id="student-assignments">
    <template #header>
      <UDashboardNavbar title="Área do aluno">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Propostas e estágios"
          description="Aqui encontra as propostas de estágio enviadas pelo diretor e o estado dos seus estágios."
          icon="i-lucide-briefcase-business"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                color="info"
                variant="soft"
                icon="i-lucide-send"
                title="Percurso de estágio"
                :description="statusGuidance"
              />

              <UAlert
                v-if="allArchived"
                color="neutral"
                variant="soft"
                icon="i-lucide-archive"
                title="Estágios arquivados"
                description="Os estágios apresentados ficam disponíveis para consulta e descarregamento de documentos."
              />

              <UAlert
                v-if="selectedStatus === 'proposed' && proposedCount > 0"
                color="warning"
                variant="soft"
                icon="i-lucide-bell"
                :title="`${proposedCount} proposta(s) recebida(s) neste filtro.`"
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
                <UFormField label="Estado">
                  <USelect v-model="selectedStatus" :items="statusOptions" />
                </UFormField>

                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[580px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[25%] px-4 py-3 text-left font-medium text-toned">Estágio</th>
                      <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Contexto</th>
                      <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[15%] px-4 py-3 text-left font-medium text-toned">Datas</th>
                      <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>

                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">
                        A carregar propostas e estágios...
                      </td>
                    </tr>

                    <tr v-else-if="items.length === 0">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">
                        Não existem registos para apresentar neste estado.
                      </td>
                    </tr>

                    <tr v-for="item in items" :key="item.id">
                      <td class="px-4 py-3">
                        <div class="grid gap-1">
                          <strong class="min-w-0 text-highlighted">
                            <TableText :value="item.internship?.title" fallback="Estágio" />
                          </strong>
                          <TableText :value="item.internship?.company_name || item.internship?.company?.name" fallback="Empresa" class="text-xs" muted />
                          <TableText :value="item.internship?.location" fallback="Local a confirmar" class="text-xs" muted />
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="grid gap-1">
                          <span><span class="font-medium text-highlighted">Ano letivo:</span> {{ item.academic_year || '—' }}</span>
                          <span><span class="font-medium text-highlighted">Início planeado:</span> {{ formatStudentDate(item.internship?.planned_start_date) }}</span>
                          <span class="text-xs">{{ item.note || 'Sem nota adicional.' }}</span>
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="grid gap-2">
                          <UBadge v-if="isArchivedAssignment(item)" color="neutral" variant="subtle">
                            Arquivado
                          </UBadge>
                          <UBadge v-else :color="studentAssignmentStatusColor(item.status)" variant="subtle">
                            {{ studentAssignmentStatusLabel(item.status) }}
                          </UBadge>
                          <span class="text-xs text-toned">
                            {{ isArchivedAssignment(item) ? 'O estágio foi concluído e arquivado.' : studentAssignmentSummary(item.status) }}
                          </span>
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="grid gap-1">
                          <span><span class="font-medium text-highlighted">Recebida:</span> {{ formatStudentDateTime(item.proposed_at) }}</span>
                          <span><span class="font-medium text-highlighted">Resposta:</span> {{ formatStudentDateTime(item.responded_at) }}</span>
                        </div>
                      </td>
                      <td class="px-4 py-3">
                        <div class="flex flex-wrap items-center gap-2">
                          <TableActionButton
                            v-if="canRespond(item)"
                            label="Aceitar proposta"
                            icon="i-lucide-check"
                            color="success"
                            :loading="actingId === item.id"
                            @click="respondToAssignment(item, 'accept')"
                          />
                          <TableActionButton
                            v-if="canRespond(item)"
                            label="Recusar proposta"
                            icon="i-lucide-x"
                            color="error"
                            :loading="actingId === item.id"
                            @click="respondToAssignment(item, 'decline')"
                          />
                          <span
                            v-if="!canRespond(item)"
                            class="text-xs text-toned"
                          >
                            {{ studentAssignmentSummary(item.status) }}
                          </span>
                          <UButton
                            v-if="canViewFollowUp(item)"
                            label="Acompanhamento"
                            size="sm"
                            color="neutral"
                            variant="outline"
                            @click="openFollowUpRecords(item)"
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

      <UModal v-model:open="followUpModalOpen" title="Acompanhamento">
        <template #body>
          <div class="space-y-4">
            <p class="text-sm text-toned">{{ selectedAssignmentTitle }}</p>
            <UAlert v-if="followUpError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="followUpError" />
            <div v-if="followUpLoading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
              A carregar registos partilhados...
            </div>
            <div v-else-if="!followUpRecords.length" class="rounded-xl border border-dashed border-default px-4 py-6 text-sm text-toned">
              Ainda não existem contactos ou visitas partilhados consigo.
            </div>
            <div v-else class="space-y-3">
              <div v-for="item in followUpRecords" :key="item.id" class="rounded-xl border border-default px-4 py-3">
                <div class="flex flex-wrap items-center gap-2">
                  <p class="font-medium text-highlighted">{{ formatStudentDateTime(item.contact_date) }}</p>
                  <UBadge color="neutral" variant="subtle">{{ followUpContactTypeLabel(item.contact_type) }}</UBadge>
                  <UBadge :color="followUpVisibilityColor(item.visibility)" variant="subtle">{{ followUpVisibilityLabel(item.visibility) }}</UBadge>
                </div>
                <p class="mt-2 text-sm text-toned">{{ item.summary }}</p>
                <div class="mt-2 grid gap-1 text-sm text-toned">
                  <p><span class="font-medium text-highlighted">Participantes:</span> {{ followUpParticipantLabel(item.participants) }}</p>
                  <p v-if="item.next_steps"><span class="font-medium text-highlighted">Próxima ação:</span> {{ item.next_steps }}</p>
                  <p v-if="item.follow_up_due_date"><span class="font-medium text-highlighted">Data prevista:</span> {{ formatStudentDate(item.follow_up_due_date) }}</p>
                </div>
              </div>
            </div>
          </div>
        </template>
      </UModal>
    </template>
  </UDashboardPanel>
</template>
