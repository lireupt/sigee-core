<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useLoading } from '../../composables/useLoading'
import SuperDirectorInvitesNav from '../../components/super-director/SuperDirectorInvitesNav.vue'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import { useAuthStore } from '../../stores/auth'
import {
  companyInviteStatusLabel,
  createSuperDirectorCompanyInvite,
  fetchSuperDirectorPendingCompanyInvites,
  formatSuperDirectorDate,
  resendSuperDirectorCompanyInvite,
  summarizeSuperDirectorError,
  type SuperDirectorPendingCompanyInvite
} from '../../utils/superDirector'

const auth = useAuthStore()
const { withLoading } = useLoading()
const selectedTab = ref('single')

const loading = ref(false)
const saving = ref(false)
const actingId = ref<string | number | null>(null)
const error = ref('')
const success = ref('')
const formError = ref('')
const activeYearCode = ref('')
const items = ref<SuperDirectorPendingCompanyInvite[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const inviteEmail = ref('')

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

const tabItems = [
  { label: 'Convite único', value: 'single', icon: 'i-lucide-send' },
  { label: 'Histórico', value: 'history', icon: 'i-lucide-history' }
]

const fullWidthCardUi = {
  wrapper: 'w-full',
  body: 'w-full'
}

const canSubmitInvite = computed(() => Boolean(inviteEmail.value.trim()) && Boolean(activeYearCode.value) && !saving.value)

async function loadSupportData() {
  if (!auth.state.accessToken) return

  try {
    const context = await fetchPlatformContext(auth.state.accessToken)
    activeYearCode.value = context.active_school_year?.code || ''
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o ano letivo em contexto.')
  }
}

async function loadHistory() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorPendingCompanyInvites(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value
    })
    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o histórico de convites.')
  } finally {
    loading.value = false
  }
}

async function submitInvite() {
  if (!auth.state.accessToken) return

  const email = inviteEmail.value.trim().toLowerCase()
  formError.value = ''

  if (!email) {
    formError.value = 'O correio eletrónico da empresa é obrigatório.'
    return
  }
  if (!activeYearCode.value) {
    formError.value = 'Não existe um ano letivo ativo.'
    return
  }

  saving.value = true
  success.value = ''

  try {
    await withLoading('A enviar convite à empresa...', async () => {
      const response = await createSuperDirectorCompanyInvite(auth.state.accessToken as string, email)
      success.value = response.detail || 'Convite enviado com sucesso.'
      inviteEmail.value = ''
      selectedTab.value = 'history'
      await loadHistory()
    })
  } catch (caught) {
    formError.value = summarizeSuperDirectorError(caught, 'Não foi possível enviar o convite.')
  } finally {
    saving.value = false
  }
}

async function resendInvite(id?: number | string) {
  if (!auth.state.accessToken || !id) return

  actingId.value = id
  error.value = ''
  success.value = ''

  try {
    await withLoading('A reenviar convite à empresa...', async () => {
      await resendSuperDirectorCompanyInvite(auth.state.accessToken as string, id)
      success.value = 'Convite reenviado com sucesso.'
      await loadHistory()
    })
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível reenviar o convite.')
  } finally {
    actingId.value = null
  }
}

watch(
  () => [page.value, pageSize.value],
  async () => {
    if (selectedTab.value === 'history') {
      await loadHistory()
    }
  }
)

watch(
  () => pageSize.value,
  () => {
    page.value = 1
  }
)

watch(selectedTab, async value => {
  if (value === 'single') {
    formError.value = ''
    return
  }
  await loadHistory()
})

onMounted(async () => {
  await loadSupportData()
  await loadHistory()
})
</script>

<template>
  <UDashboardPanel id="super-director-company-invites">
    <template #header>
      <UDashboardNavbar title="Supervisão transversal">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <SuperDirectorInvitesNav />

        <UPageCard
          title="Convites a Empresas"
          description="Envie convites a empresas e acompanhe o respetivo histórico."
          icon="i-lucide-mail-plus"
          variant="subtle"
          class="w-full"
          :ui="fullWidthCardUi"
        >
          <template #body>
            <div class="space-y-6">
              <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
              <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

              <UTabs
                v-model="selectedTab"
                :items="tabItems"
                :content="false"
                class="w-full"
              />

              <UPageCard v-if="selectedTab === 'single'" title="Convite único" icon="i-lucide-send" variant="outline" class="w-full" :ui="fullWidthCardUi">
                <template #body>
                  <div class="max-w-2xl space-y-4">
                    <UAlert v-if="formError" color="error" variant="soft" icon="i-lucide-circle-alert" :title="formError" />

                    <UFormField label="Correio eletrónico da empresa">
                      <UInput v-model="inviteEmail" placeholder="empresa@exemplo.pt" />
                    </UFormField>

                    <div class="rounded-xl border border-default bg-elevated/30 px-4 py-3">
                      <p class="text-sm font-medium text-highlighted">Ano letivo ativo</p>
                      <div class="mt-2 flex items-center gap-2">
                        <UBadge color="info" variant="soft" :label="activeYearCode || 'Sem ano letivo ativo'" />
                        <span class="text-sm text-toned">O convite será associado automaticamente a este ano letivo.</span>
                      </div>
                    </div>

                    <div class="flex justify-end">
                      <UButton label="Enviar convite" icon="i-lucide-send" :loading="saving" :disabled="!canSubmitInvite" @click="submitInvite" />
                    </div>
                  </div>
                </template>
              </UPageCard>

              <UPageCard v-else title="Histórico" icon="i-lucide-history" variant="outline" class="w-full" :ui="fullWidthCardUi">
                <template #body>
                  <div class="space-y-4">
                    <div class="flex justify-end">
                      <UFormField label="Linhas por página">
                        <USelect v-model="pageSize" :items="pageSizeOptions" />
                      </UFormField>
                    </div>

                    <div class="w-full overflow-x-auto rounded-xl border border-default">
                      <table class="w-full min-w-[520px] table-fixed divide-y divide-default text-sm">
                        <thead class="bg-elevated/50">
                          <tr>
                            <th class="px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Criado</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Expira</th>
                            <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
                          </tr>
                        </thead>
                        <tbody class="divide-y divide-default">
                          <tr v-if="loading">
                            <td colspan="5" class="px-4 py-6 text-center text-toned">A carregar convites...</td>
                          </tr>
                          <tr v-else-if="items.length === 0">
                            <td colspan="5" class="px-4 py-6 text-center text-toned">Não existem convites para apresentar.</td>
                          </tr>
                          <tr v-for="item in items" :key="item.id">
                            <td class="px-4 py-3 text-toned">{{ item.email || '—' }}</td>
                            <td class="px-4 py-3 text-toned">{{ companyInviteStatusLabel(item.status) }}</td>
                            <td class="px-4 py-3 text-toned">{{ formatSuperDirectorDate(item.created_at) }}</td>
                            <td class="px-4 py-3 text-toned">{{ formatSuperDirectorDate(item.expires_at) }}</td>
                            <td class="px-4 py-3">
                              <TableActionButton
                                label="Reenviar"
                                icon="i-lucide-refresh-cw"
                                color="neutral"
                                variant="outline"
                                :loading="actingId === item.id"
                                :disabled="actingId !== null && actingId !== item.id"
                                @click="resendInvite(item.id)"
                              />
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>

                    <div class="flex justify-between text-sm text-toned">
                      <span>{{ total }} convite(s) encontrado(s).</span>
                      <UPagination :page="page" :items-per-page="pageSize" :total="total" @update:page="page = $event" />
                    </div>
                  </div>
                </template>
              </UPageCard>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>
</template>
