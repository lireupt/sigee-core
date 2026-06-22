<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  companyProposalStatusLabel,
  fetchCompanyProposals,
  fetchCompanyStatus,
  planningStatusColor,
  planningStatusLabel,
  summarizeCompanyResponseError,
  type CompanyProposal,
  type CompanyProposalOrigin
} from '../../utils/companyArea'

const auth = useAuthStore()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const activeYearCode = ref('')
const companyStatus = ref('')
const activeInActiveSchoolYear = ref(false)
const canSubmitOffers = ref(false)
const authorizedCourseCount = ref(0)
const items = ref<CompanyProposal[]>([])
const page = ref(1)
const pageSize = ref(10)
const total = ref(0)
const selectedStatus = ref('all')
const selectedOrigin = ref<CompanyProposalOrigin>('all')
const search = ref('')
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
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

const originOptions = [
  { label: 'Todas', value: 'all' },
  { label: 'Empresa', value: 'company' },
  { label: 'Tutor', value: 'tutor' }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

function isSchoolCreatedProposal(item: CompanyProposal) {
  return item.created_on_behalf_of_company === true || ['director_created', 'super_director_created'].includes(String(item.source || ''))
}

function isTutorCreatedProposal(item: CompanyProposal) {
  return item.source === 'company_tutor_created'
}

function isCompanyCreatedProposal(item: CompanyProposal) {
  return item.source === 'company_created'
}

async function loadSupportData() {
  if (!auth.state.accessToken) return
  try {
    const status = await fetchCompanyStatus(auth.state.accessToken)
    companyStatus.value = String(status.status || '')
    activeYearCode.value = status.active_school_year_code || ''
    activeInActiveSchoolYear.value = status.active_in_active_school_year === true
    authorizedCourseCount.value = Number(status.authorized_course_count || 0)
    canSubmitOffers.value = status.can_submit_offers === true
  } catch {
    activeYearCode.value = ''
    companyStatus.value = ''
    activeInActiveSchoolYear.value = false
    authorizedCourseCount.value = 0
    canSubmitOffers.value = false
  }
}

const proposalAvailabilityMessage = computed(() => {
  const normalized = companyStatus.value.trim().toLowerCase()
  if (normalized !== 'approved') {
    return 'A empresa ainda não pode submeter propostas porque a conta não está aprovada.'
  }
  if (!activeYearCode.value || !activeInActiveSchoolYear.value) {
    return 'A empresa tem de estar ativa no ano letivo ativo antes de submeter propostas.'
  }
  if (authorizedCourseCount.value <= 0) {
    return 'A empresa só pode submeter propostas para cursos autorizados neste ano letivo.'
  }
  return 'A empresa está pronta para submeter propostas na área atual.'
})

async function loadProposals() {
  if (!auth.state.accessToken) return
  loading.value = true
  error.value = ''
  try {
    const response = await fetchCompanyProposals(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      status: selectedStatus.value !== 'all' ? selectedStatus.value : undefined,
      origin: selectedOrigin.value !== 'all' ? selectedOrigin.value : undefined,
      search: search.value.trim() || undefined
    })
    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeCompanyResponseError(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível carregar as propostas de estágio.'
    )
  } finally {
    loading.value = false
  }
}

function openProposal(id?: string | number) {
  if (!id) return
  void router.push(`/company/internships/${id}`)
}

function openCreateProposal() {
  if (!canSubmitOffers.value) return
  proposalModalOpen.value = true
}

function handleProposalCreated(id: string | number) {
  proposalModalOpen.value = false
  void router.push(`/company/internships/${id}`)
}

watch(
  () => [page.value, pageSize.value, selectedStatus.value, selectedOrigin.value, search.value],
  async () => {
    await loadProposals()
  }
)

watch(
  () => [pageSize.value, selectedStatus.value, selectedOrigin.value, search.value],
  () => {
    page.value = 1
  }
)

onMounted(async () => {
  await loadSupportData()
  await loadProposals()
})
</script>

<template>
  <UDashboardPanel id="company-internships">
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
            <h1 class="text-xl font-semibold text-highlighted">Propostas de estágio</h1>
            <p class="text-sm text-toned">
              Crie propostas e acompanhe o estado do planeamento sugerido e final.
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <UButton
              label="Nova proposta"
              icon="i-lucide-plus"
              :disabled="!canSubmitOffers"
              @click="openCreateProposal"
            />
          </div>
        </div>

        <UPageCard
          title="Propostas"
          icon="i-lucide-briefcase-business"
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
                :title="`Ano letivo ativo: ${activeYearCode}`"
                :description="proposalAvailabilityMessage"
              />

              <UAlert
                v-if="error"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="error"
              />

              <div class="grid gap-3 lg:grid-cols-[minmax(260px,1fr)_180px_180px_160px]">
                <UFormField label="Pesquisar">
                  <UInput
                    v-model="search"
                    icon="i-lucide-search"
                    placeholder="Proposta, curso ou local"
                  />
                </UFormField>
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
                            v-if="isSchoolCreatedProposal(item)"
                            color="info"
                            variant="subtle"
                            class="w-fit"
                          >
                            Criada pela escola
                          </UBadge>
                          <UBadge
                            v-else-if="isTutorCreatedProposal(item)"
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
                        <UBadge
                          :color="planningStatusColor(item.planning_readiness?.status)"
                          variant="subtle"
                        >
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
    description="Defina o planeamento proposto. A direção de curso irá rever e fechar o planeamento final."
    :ui="{ content: 'sm:max-w-4xl' }"
  >
    <template #body>
      <CompanyProposalModalForm
        v-if="proposalModalOpen"
        owner="company"
        @cancel="proposalModalOpen = false"
        @saved="handleProposalCreated"
      />
    </template>
  </UModal>
</template>
