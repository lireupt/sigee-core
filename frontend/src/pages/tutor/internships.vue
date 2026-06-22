<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  companyProposalStatusLabel,
  planningStatusColor,
  planningStatusLabel
} from '../../utils/companyArea'
import {
  fetchTutorProposalContext,
  fetchTutorProposals,
  type CompanyProposalOrigin,
  type TutorProposal
} from '../../utils/tutorArea'

const auth = useAuthStore()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const companyName = ref('')
const canSubmitOffers = ref(false)
const activeYearCode = ref('')
const contextMessage = ref('')
const items = ref<TutorProposal[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const selectedStatus = ref('all')
const selectedOrigin = ref<CompanyProposalOrigin>('all')
const proposalModalOpen = ref(false)

const statusOptions = [
  { label: 'Todas', value: 'all' },
  { label: 'Rascunhos', value: 'draft' },
  { label: 'Submetidas', value: 'submitted' },
  { label: 'Aprovadas', value: 'approved' },
  { label: 'Rejeitadas', value: 'rejected' },
  { label: 'Ativas', value: 'active' },
  { label: 'Concluídas', value: 'completed' }
]

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

const originOptions = [
  { label: 'Todas', value: 'all' },
  { label: 'Empresa', value: 'company' },
  { label: 'Tutor', value: 'tutor' }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

function isTutorCreatedProposal(item: TutorProposal) {
  return item.source === 'company_tutor_created'
}

function isCompanyCreatedProposal(item: TutorProposal) {
  return item.source === 'company_created'
}

async function loadContext() {
  if (!auth.state.accessToken) return
  contextMessage.value = ''
  try {
    const context = await fetchTutorProposalContext(auth.state.accessToken)
    companyName.value = context.company_name || ''
    canSubmitOffers.value = context.can_submit_offers === true
    activeYearCode.value = context.active_school_year_code || ''
  } catch {
    companyName.value = ''
    canSubmitOffers.value = false
    activeYearCode.value = ''
    contextMessage.value = 'Não tem uma associação ativa a uma empresa.'
  }
}

async function loadProposals() {
  if (!auth.state.accessToken) return
  loading.value = true
  error.value = ''
  try {
    const response = await fetchTutorProposals(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      status: selectedStatus.value !== 'all' ? selectedStatus.value : undefined,
      origin: selectedOrigin.value !== 'all' ? selectedOrigin.value : undefined
    })
    items.value = response.items
    total.value = response.count
  } catch {
    error.value = 'Não foi possível carregar as propostas de estágio.'
  } finally {
    loading.value = false
  }
}

function openProposal(id?: string | number) {
  if (!id) return
  void router.push(`/tutor/internships/${id}`)
}

function openCreateProposal() {
  if (!canSubmitOffers.value) return
  proposalModalOpen.value = true
}

function handleProposalCreated(id: string | number) {
  proposalModalOpen.value = false
  void router.push(`/tutor/internships/${id}`)
}

watch(
  () => [page.value, pageSize.value, selectedStatus.value, selectedOrigin.value],
  async () => {
    await loadProposals()
  }
)

watch(
  () => [pageSize.value, selectedStatus.value, selectedOrigin.value],
  () => {
    page.value = 1
  }
)

onMounted(async () => {
  await loadContext()
  await loadProposals()
})
</script>

<template>
  <UDashboardPanel id="tutor-internships">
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
          title="Propostas de estágio"
          description="Crie propostas e acompanhe o estado do planeamento sugerido e final."
          icon="i-lucide-briefcase-business"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="activeYearCode"
                color="info"
                variant="soft"
                icon="i-lucide-calendar-check-2"
                :title="`Ano letivo ativo: ${activeYearCode}`"
                :description="canSubmitOffers ? 'A empresa está pronta para submeter propostas na área atual.' : 'A empresa ainda não pode submeter propostas na área atual.'"
              />

              <UAlert
                v-if="contextMessage"
                color="warning"
                variant="soft"
                icon="i-lucide-triangle-alert"
                :title="contextMessage"
              />

              <UAlert
                v-if="error"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="error"
              />

              <div class="flex flex-wrap items-end justify-between gap-3">
                <div class="grid gap-3 md:grid-cols-3">
                  <UFormField label="Estado">
                    <USelect v-model="selectedStatus" :items="statusOptions" />
                  </UFormField>
                  <UFormField label="Origem">
                    <USelect v-model="selectedOrigin" :items="originOptions" />
                  </UFormField>
                  <UFormField label="Linhas por página">
                    <USelect v-model="pageSize" :items="pageSizeOptions" />
                  </UFormField>
                </div>

                <UButton
                  v-if="canSubmitOffers"
                  label="Nova proposta"
                  icon="i-lucide-plus"
                  @click="openCreateProposal"
                />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[520px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[34%] px-4 py-3 text-left font-medium text-toned">Proposta</th>
                      <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Curso</th>
                      <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Planeamento</th>
                      <th class="w-[96px] px-4 py-3 text-left font-medium text-toned">Ação</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">A carregar propostas...</td>
                    </tr>
                    <tr v-else-if="items.length === 0">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">Ainda não existem propostas para apresentar.</td>
                    </tr>
                    <tr v-for="item in items" :key="item.id">
                      <td class="px-4 py-3">
                        <div class="grid gap-1">
                          <strong class="min-w-0 text-highlighted">
                            <TableText :value="item.title" fallback="Proposta de estágio" />
                          </strong>
                          <TableText
                            :value="item.location"
                            fallback="Local a definir"
                            class="text-xs"
                            muted
                          />
                          <UBadge
                            v-if="isTutorCreatedProposal(item)"
                            color="warning"
                            variant="subtle"
                            class="w-fit"
                          >
                            Criada pelo tutor
                          </UBadge>
                          <UBadge
                            v-else-if="isCompanyCreatedProposal(item)"
                            color="primary"
                            variant="subtle"
                            class="w-fit"
                          >
                            Criada pela empresa
                          </UBadge>
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.course_name" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <div class="grid gap-2">
                          <UBadge color="neutral" variant="subtle">
                            {{ companyProposalStatusLabel(item.status) }}
                          </UBadge>
                          <span v-if="item.rejection_reason" class="text-xs text-error">{{ item.rejection_reason }}</span>
                        </div>
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <UBadge :color="planningStatusColor(item.planning_readiness?.status)" variant="subtle">
                          {{ planningStatusLabel(item.planning_readiness?.status) }}
                        </UBadge>
                      </td>
                      <td class="px-4 py-3">
                        <TableActionButton label="Abrir proposta" icon="i-lucide-arrow-up-right" @click="openProposal(item.id)" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">{{ total }} proposta(s).</p>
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
    v-model:open="proposalModalOpen"
    title="Nova proposta de estágio"
    description="Defina o planeamento proposto. A empresa mantém a responsabilidade institucional."
    :ui="{ content: 'sm:max-w-4xl' }"
  >
    <template #body>
      <CompanyProposalModalForm
        v-if="proposalModalOpen"
        owner="tutor"
        @cancel="proposalModalOpen = false"
        @saved="handleProposalCreated"
      />
    </template>
  </UModal>
</template>
