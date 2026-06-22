<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import { parseApiFormErrors } from '../../utils/apiForm'
import {
  createCompanyTutorInvite,
  fetchCompanyLocationsList,
  fetchCompanySettings,
  fetchCompanyTutorInvites,
  invitedByLabel,
  resendCompanyTutorInvite,
  revokeCompanyTutorInvite,
  summarizeCompanyResponseError,
  tutorInviteStatusColor,
  tutorInviteStatusLabel,
  type CompanyLocationSummary,
  type CompanyTutorInvite,
  type CompanyTutorInvitePayload
} from '../../utils/companyArea'

const auth = useAuthStore()
const router = useRouter()
const { withLoading } = useLoading()
const { confirmAction } = useSystemDialog()

const loading = ref(true)
const error = ref('')
const usesTutors = ref(false)
const invites = ref<CompanyTutorInvite[]>([])
const locations = ref<CompanyLocationSummary[]>([])
const pendingInviteSearch = ref('')
const pendingInvitePage = ref(1)
const pendingInvitePageSize = ref(10)
const historyInviteSearch = ref('')
const historyInviteStatusFilter = ref('all')
const historyInvitePage = ref(1)
const historyInvitePageSize = ref(10)
const actionId = ref('')
const actionError = ref('')
const actionSuccess = ref('')

const createModalOpen = ref(false)
const creating = ref(false)
const createFormError = ref('')
const createErrors = ref<Record<string, string>>({})
const createForm = reactive<CompanyTutorInvitePayload>({
  email: '',
  first_name: '',
  last_name: '',
  phone: '',
  position: '',
  default_location: undefined
})

const locationOptions = computed(() => [
  ...locations.value
    .filter(loc => loc.is_active !== false)
    .map(loc => ({ label: loc.name, value: loc.id }))
])
const hasActiveLocations = computed(() => locationOptions.value.length > 0)

const invitePageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]
const historyInviteStatusFilterOptions = [
  { label: 'Todos os estados', value: 'all' },
  { label: 'Aceites', value: 'accepted' },
  { label: 'Revogados', value: 'revoked' },
  { label: 'Expirados', value: 'expired' }
]
const pendingInvites = computed(() => invites.value.filter(i => (i.status || '').toLowerCase() === 'pending'))
const otherInvites = computed(() => invites.value.filter(i => (i.status || '').toLowerCase() !== 'pending'))
const filteredPendingInvites = computed(() => {
  const query = pendingInviteSearch.value.trim().toLowerCase()
  if (!query) return pendingInvites.value
  return pendingInvites.value.filter(invite => inviteMatchesSearch(invite, query))
})
const pendingInviteTotalPages = computed(() => Math.max(1, Math.ceil(filteredPendingInvites.value.length / pendingInvitePageSize.value)))
const paginatedPendingInvites = computed(() => {
  const safePage = Math.min(pendingInvitePage.value, pendingInviteTotalPages.value)
  const start = (safePage - 1) * pendingInvitePageSize.value
  return filteredPendingInvites.value.slice(start, start + pendingInvitePageSize.value)
})
const filteredHistoryInvites = computed(() => {
  const query = historyInviteSearch.value.trim().toLowerCase()
  return otherInvites.value.filter((invite) => {
    if (historyInviteStatusFilter.value !== 'all' && (invite.status || '').toLowerCase() !== historyInviteStatusFilter.value) {
      return false
    }
    return !query || inviteMatchesSearch(invite, query)
  })
})
const historyInviteTotalPages = computed(() => Math.max(1, Math.ceil(filteredHistoryInvites.value.length / historyInvitePageSize.value)))
const paginatedHistoryInvites = computed(() => {
  const safePage = Math.min(historyInvitePage.value, historyInviteTotalPages.value)
  const start = (safePage - 1) * historyInvitePageSize.value
  return filteredHistoryInvites.value.slice(start, start + historyInvitePageSize.value)
})

function inviteMatchesSearch(invite: CompanyTutorInvite, query: string) {
  return [
    invite.first_name,
    invite.last_name,
    invite.email,
    invite.phone,
    invite.position,
    invite.default_location_name,
    invitedByLabel(invite),
    tutorInviteStatusLabel(invite.status)
  ].some(value => String(value || '').toLowerCase().includes(query))
}

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('pt-PT')
}

function resetCreateForm() {
  createForm.email = ''
  createForm.first_name = ''
  createForm.last_name = ''
  createForm.phone = ''
  createForm.position = ''
  createForm.default_location = undefined
  createErrors.value = {}
  createFormError.value = ''
}

async function loadData() {
  loading.value = true
  error.value = ''

  try {
    if (!auth.state.accessToken) {
      error.value = 'Sessão inválida.'
      return
    }

    const settings = await fetchCompanySettings(auth.state.accessToken)
    usesTutors.value = settings.uses_tutors === true

    const [list, locs] = await Promise.all([
      fetchCompanyTutorInvites(auth.state.accessToken),
      fetchCompanyLocationsList(auth.state.accessToken)
    ])
    invites.value = list
    locations.value = locs
  } catch (caught) {
    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar os convites.')
  } finally {
    loading.value = false
  }
}

function openCreateModal() {
  resetCreateForm()
  createModalOpen.value = true
}

function closeCreateModal() {
  if (creating.value) return
  createModalOpen.value = false
}

async function submitCreate() {
  if (!auth.state.accessToken || creating.value) return
  createErrors.value = {}
  createFormError.value = ''

  const clientErrors: Record<string, string> = {}
  if (!createForm.email.trim()) clientErrors.email = 'Correio eletrónico obrigatório.'
  if (!createForm.first_name.trim()) clientErrors.first_name = 'Primeiro nome obrigatório.'
  if (!createForm.last_name.trim()) clientErrors.last_name = 'Apelido obrigatório.'
  if (!createForm.phone.trim()) clientErrors.phone = 'Telefone obrigatório.'
  if (!createForm.position.trim()) clientErrors.position = 'Cargo/função obrigatório.'
  if (hasActiveLocations.value && !createForm.default_location) {
    clientErrors.default_location = 'Selecione a unidade do tutor.'
  }
  if (Object.keys(clientErrors).length) {
    createErrors.value = clientErrors
    createFormError.value = 'Existem campos obrigatórios por preencher.'
    return
  }

  creating.value = true
  try {
    await withLoading('A enviar convite de tutor...', async () => {
      const payload: CompanyTutorInvitePayload = {
        email: createForm.email.trim(),
        first_name: createForm.first_name.trim(),
        last_name: createForm.last_name.trim(),
        phone: createForm.phone.trim(),
        position: createForm.position.trim(),
        default_location: createForm.default_location
      }
      const created = await createCompanyTutorInvite(payload, auth.state.accessToken)
      invites.value = [created, ...invites.value]
      actionSuccess.value = 'Convite enviado.'
      createModalOpen.value = false
    })
  } catch (caught) {
    const parsed = parseApiFormErrors(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível enviar o convite.'
    )
    createFormError.value = parsed.formError
    createErrors.value = parsed.fieldErrors
  } finally {
    creating.value = false
  }
}

async function handleResend(invite: CompanyTutorInvite) {
  if (!auth.state.accessToken || actionId.value) return
  actionId.value = invite.id
  actionError.value = ''
  actionSuccess.value = ''
  try {
    await withLoading('A reenviar convite de tutor...', async () => {
      const updated = await resendCompanyTutorInvite(invite.id, auth.state.accessToken as string)
      invites.value = invites.value.map(item => (item.id === updated.id ? updated : item))
      actionSuccess.value = 'Convite reenviado.'
    })
  } catch (caught) {
    actionError.value = summarizeCompanyResponseError(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível reenviar o convite.'
    )
  } finally {
    actionId.value = ''
  }
}

async function handleRevoke(invite: CompanyTutorInvite) {
  if (!auth.state.accessToken || actionId.value) return
  const confirmed = await confirmAction({
    title: 'Revogar este convite?',
    description: 'A ligação enviada por correio eletrónico deixa de funcionar.',
    confirmLabel: 'Revogar convite',
    color: 'warning'
  })
  if (!confirmed) return
  actionId.value = invite.id
  actionError.value = ''
  actionSuccess.value = ''
  try {
    const updated = await revokeCompanyTutorInvite(invite.id, auth.state.accessToken)
    invites.value = invites.value.map(item => (item.id === updated.id ? updated : item))
    actionSuccess.value = 'Convite revogado.'
  } catch (caught) {
    actionError.value = summarizeCompanyResponseError(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível revogar o convite.'
    )
  } finally {
    actionId.value = ''
  }
}

watch([pendingInviteSearch, pendingInvitePageSize], () => {
  pendingInvitePage.value = 1
})

watch(pendingInviteTotalPages, (total) => {
  if (pendingInvitePage.value > total) pendingInvitePage.value = total
})

watch([historyInviteSearch, historyInviteStatusFilter, historyInvitePageSize], () => {
  historyInvitePage.value = 1
})

watch(historyInviteTotalPages, (total) => {
  if (historyInvitePage.value > total) historyInvitePage.value = total
})

onMounted(loadData)
</script>

<template>
  <UDashboardPanel id="company-tutor-invites">
    <template #header>
      <UDashboardNavbar title="Convites de tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-xl font-semibold text-highlighted">Convites de tutor</h1>
            <p class="text-sm text-toned">
              Convide tutores para acompanhar estagiários e veja o estado dos convites enviados.
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <UButton
              icon="i-lucide-mail-plus"
              label="Convidar tutor"
              :disabled="!usesTutors"
              @click="openCreateModal"
            />
            <UButton
              color="neutral"
              variant="outline"
              icon="i-lucide-rotate-ccw"
              :loading="loading"
              label="Atualizar"
              @click="loadData"
            />
          </div>
        </div>

        <UAlert
          v-if="!loading && !usesTutors"
          color="warning"
          variant="soft"
          icon="i-lucide-triangle-alert"
          title="A tutoria está inativa."
          description="Ative a tutoria no modo tutor antes de enviar convites."
        >
          <template #actions>
            <UButton color="primary" label="Abrir modo tutor" @click="router.push('/company/tutor-mode')" />
          </template>
        </UAlert>

        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />
        <UAlert
          v-if="actionError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="actionError"
        />
        <UAlert
          v-if="actionSuccess"
          color="success"
          variant="soft"
          icon="i-lucide-circle-check"
          :title="actionSuccess"
        />

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-sm text-toned">
          A carregar convites...
        </div>

        <template v-else-if="usesTutors">
          <UPageCard title="Pendentes" icon="i-lucide-mail" variant="subtle" class="w-full">
            <template #body>
              <p v-if="!pendingInvites.length" class="text-sm text-toned">
                Não existem convites pendentes.
              </p>

              <div v-else>
                <div class="mb-4 grid gap-3 lg:grid-cols-[minmax(260px,1fr)_180px]">
                  <UFormField label="Pesquisar">
                    <UInput
                      v-model="pendingInviteSearch"
                      icon="i-lucide-search"
                      placeholder="Nome, email, unidade ou contacto"
                    />
                  </UFormField>
                  <UFormField label="Linhas por página">
                    <USelect v-model="pendingInvitePageSize" :items="invitePageSizeOptions" />
                  </UFormField>
                </div>

                <div class="w-full overflow-x-auto rounded-xl border border-default">
                  <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
                    <thead class="bg-elevated/50">
                      <tr>
                        <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Tutor</th>
                        <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Contacto</th>
                        <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Unidade</th>
                        <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Convidado por</th>
                        <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Reenvios</th>
                        <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Ações</th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                      <tr v-if="!filteredPendingInvites.length">
                        <td colspan="6" class="px-4 py-6 text-center text-toned">Não existem convites pendentes para os filtros selecionados.</td>
                      </tr>
                      <tr v-for="invite in paginatedPendingInvites" :key="invite.id">
                        <td class="px-4 py-3">
                          <p class="font-medium text-highlighted">{{ [invite.first_name, invite.last_name].filter(Boolean).join(' ') || invite.email }}</p>
                          <p class="text-xs text-muted">{{ invite.position || '—' }}</p>
                        </td>
                        <td class="px-4 py-3 text-toned">
                          <p>{{ invite.email }}</p>
                          <p class="text-xs text-muted">{{ invite.phone || '—' }}</p>
                        </td>
                        <td class="px-4 py-3 text-toned">{{ invite.default_location_name || '—' }}</td>
                        <td class="px-4 py-3 text-toned">{{ invitedByLabel(invite) }}</td>
                        <td class="px-4 py-3 text-toned">{{ invite.resend_count ?? 0 }}</td>
                        <td class="px-4 py-3 whitespace-nowrap">
                          <div class="flex flex-nowrap items-center gap-1">
                            <TableActionButton
                              label="Reenviar convite"
                              icon="i-lucide-send"
                              size="xs"
                              :loading="actionId === invite.id"
                              @click="handleResend(invite)"
                            />
                            <TableActionButton
                              label="Revogar convite"
                              icon="i-lucide-circle-x"
                              color="error"
                              size="xs"
                              :loading="actionId === invite.id"
                              @click="handleRevoke(invite)"
                            />
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                  <p class="text-sm text-toned">{{ filteredPendingInvites.length }} convite(s) pendente(s) encontrado(s).</p>
                  <UPagination
                    :page="pendingInvitePage"
                    :items-per-page="pendingInvitePageSize"
                    :total="filteredPendingInvites.length"
                    :sibling-count="1"
                    show-edges
                    @update:page="pendingInvitePage = Math.min($event, pendingInviteTotalPages)"
                  />
                </div>
              </div>
            </template>
          </UPageCard>

          <UPageCard title="Histórico" icon="i-lucide-history" variant="subtle" class="w-full">
            <template #body>
              <p v-if="!otherInvites.length" class="text-sm text-toned">
                Sem registos para apresentar.
              </p>

              <div v-else>
                <div class="mb-4 grid gap-3 lg:grid-cols-[minmax(260px,1fr)_220px_180px]">
                  <UFormField label="Pesquisar">
                    <UInput
                      v-model="historyInviteSearch"
                      icon="i-lucide-search"
                      placeholder="Nome, email, unidade ou contacto"
                    />
                  </UFormField>
                  <UFormField label="Estado">
                    <USelect v-model="historyInviteStatusFilter" :items="historyInviteStatusFilterOptions" />
                  </UFormField>
                  <UFormField label="Linhas por página">
                    <USelect v-model="historyInvitePageSize" :items="invitePageSizeOptions" />
                  </UFormField>
                </div>

                <div class="w-full overflow-x-auto rounded-xl border border-default">
                  <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
                    <thead class="bg-elevated/50">
                      <tr>
                        <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Tutor</th>
                        <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Contacto</th>
                        <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Convidado por</th>
                        <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                        <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Criado em</th>
                        <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Aceite em</th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                      <tr v-if="!filteredHistoryInvites.length">
                        <td colspan="6" class="px-4 py-6 text-center text-toned">Não existem convites no histórico para os filtros selecionados.</td>
                      </tr>
                      <tr v-for="invite in paginatedHistoryInvites" :key="invite.id">
                        <td class="px-4 py-3">
                          <p class="font-medium text-highlighted">{{ [invite.first_name, invite.last_name].filter(Boolean).join(' ') || invite.email }}</p>
                          <p class="text-xs text-muted">{{ invite.position || '—' }}<span v-if="invite.default_location_name"> · {{ invite.default_location_name }}</span></p>
                        </td>
                        <td class="px-4 py-3 text-toned">
                          <p>{{ invite.email }}</p>
                          <p class="text-xs text-muted">{{ invite.phone || '—' }}</p>
                        </td>
                        <td class="px-4 py-3 text-toned">{{ invitedByLabel(invite) }}</td>
                        <td class="px-4 py-3">
                          <UBadge :color="tutorInviteStatusColor(invite.status)" variant="subtle">
                            {{ tutorInviteStatusLabel(invite.status) }}
                          </UBadge>
                        </td>
                        <td class="px-4 py-3 text-toned">{{ formatDate(invite.created_at) }}</td>
                        <td class="px-4 py-3 text-toned">{{ formatDate(invite.accepted_at) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                  <p class="text-sm text-toned">{{ filteredHistoryInvites.length }} convite(s) no histórico encontrado(s).</p>
                  <UPagination
                    :page="historyInvitePage"
                    :items-per-page="historyInvitePageSize"
                    :total="filteredHistoryInvites.length"
                    :sibling-count="1"
                    show-edges
                    @update:page="historyInvitePage = Math.min($event, historyInviteTotalPages)"
                  />
                </div>
              </div>
            </template>
          </UPageCard>
        </template>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="createModalOpen"
    title="Convidar tutor"
    description="Envie um convite por correio eletrónico para que o tutor crie a sua conta."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="createFormError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="createFormError"
        />

        <UFormField label="Correio eletrónico" required :error="createErrors.email">
          <UInput v-model="createForm.email" type="email" placeholder="tutor@empresa.pt" />
        </UFormField>

        <div class="grid gap-3 md:grid-cols-2">
          <UFormField label="Primeiro nome" required :error="createErrors.first_name">
            <UInput v-model="createForm.first_name" placeholder="Primeiro nome" />
          </UFormField>
          <UFormField label="Apelido" required :error="createErrors.last_name">
            <UInput v-model="createForm.last_name" placeholder="Apelido" />
          </UFormField>
          <UFormField label="Telefone" required :error="createErrors.phone">
            <UInput v-model="createForm.phone" placeholder="+351 912 000 000" />
          </UFormField>
          <UFormField label="Cargo/Função" required :error="createErrors.position">
            <UInput v-model="createForm.position" placeholder="Por exemplo, Chefe de unidade" />
          </UFormField>
        </div>

        <UFormField
          label="Unidade"
          :required="hasActiveLocations"
          :error="createErrors.default_location"
          :help="hasActiveLocations ? 'Obrigatória porque a empresa tem unidades ativas.' : 'Sem unidades ativas disponíveis.'"
        >
          <USelect
            v-model="createForm.default_location"
            :items="locationOptions"
            :disabled="!hasActiveLocations"
            placeholder="Selecionar unidade"
          />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="outline" :disabled="creating" @click="closeCreateModal" />
          <UButton label="Enviar convite" icon="i-lucide-send" :loading="creating" @click="submitCreate" />
        </div>
      </div>
    </template>
  </UModal>
</template>
