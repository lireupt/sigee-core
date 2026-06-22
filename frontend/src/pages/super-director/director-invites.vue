<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useLoading } from '../../composables/useLoading'
import { useSystemDialog } from '../../composables/useSystemDialog'
import SuperDirectorInvitesNav from '../../components/super-director/SuperDirectorInvitesNav.vue'
import { useAuthStore } from '../../stores/auth'
import {
  companyInviteStatusLabel,
  createSuperDirectorInvite,
  fetchSuperDirectorInvites,
  formatSuperDirectorDate,
  formatSuperDirectorDateTime,
  resendSuperDirectorInvite,
  revokeSuperDirectorInvite,
  summarizeSuperDirectorError,
  type SuperDirectorInvite
} from '../../utils/superDirector'
import { getInstitutionConfig } from '../../composables/useInstitutionConfig'
import { institutionEmailPlaceholder } from '../../utils/institutionEmail'

const auth = useAuthStore()
const { withLoading } = useLoading()
const { confirmAction } = useSystemDialog()
const institutionState = getInstitutionConfig()
const ALL_TARGETS = '__all_targets__'
const ALL_STATUSES = '__all_statuses__'

const loading = ref(false)
const saving = ref(false)
const actingId = ref<string | number | null>(null)
const error = ref('')
const success = ref('')
const items = ref<SuperDirectorInvite[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)

const inviteOpen = ref(false)
const inviteEmail = ref('')
const inviteError = ref('')

const filters = reactive({
  target_role: 'course_director',
  status: ALL_STATUSES,
  batch_id: '',
  search: ''
})

const pageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]

const filterTargetOptions = [
  { label: 'Diretores de Curso', value: 'course_director' },
  { label: 'Todos os tipos', value: ALL_TARGETS }
]

const filterStatusOptions = [
  { label: 'Todos os estados', value: ALL_STATUSES },
  { label: 'Pendente', value: 'pending' },
  { label: 'Aceite', value: 'accepted' },
  { label: 'Revogado', value: 'revoked' },
  { label: 'Expirado', value: 'expired' }
]

const canSubmitInvite = computed(() => (
  Boolean(inviteEmail.value.trim())
  && !saving.value
))

function canResendInvite(item: SuperDirectorInvite) {
  const status = String(item.status || '').trim().toLowerCase()
  return ['pending', 'failed', 'expired', 'revoked'].includes(status)
}

function canRevokeInvite(item: SuperDirectorInvite) {
  return String(item.status || '').trim().toLowerCase() === 'pending'
}

async function loadInvites() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorInvites(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      target_role: filters.target_role !== ALL_TARGETS ? filters.target_role : undefined,
      status: filters.status !== ALL_STATUSES ? filters.status : undefined,
      batch_id: filters.batch_id || undefined,
      search: filters.search || undefined
    })
    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os convites de diretores.')
  } finally {
    loading.value = false
  }
}

async function submitInvite() {
  if (!auth.state.accessToken) return

  const email = inviteEmail.value.trim().toLowerCase()
  inviteError.value = ''
  if (!email) {
    inviteError.value = 'O correio eletrónico institucional é obrigatório.'
    return
  }
  saving.value = true
  success.value = ''

  try {
    await withLoading('A enviar convite de diretor...', async () => {
      await createSuperDirectorInvite(auth.state.accessToken as string, {
        email,
        target_role: 'course_director'
      })
      success.value = 'Convite de diretor criado com sucesso.'
      inviteOpen.value = false
      inviteEmail.value = ''
      await loadInvites()
    })
  } catch (caught) {
    inviteError.value = summarizeSuperDirectorError(caught, 'Não foi possível criar o convite.')
  } finally {
    saving.value = false
  }
}

async function resendInvite(item: SuperDirectorInvite) {
  if (!auth.state.accessToken || !item.id) return

  actingId.value = item.id
  error.value = ''
  success.value = ''

  try {
    await withLoading('A reenviar convite de diretor...', async () => {
      await resendSuperDirectorInvite(auth.state.accessToken as string, item.id)
      success.value = 'Convite reenviado com sucesso.'
      await loadInvites()
    })
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível reenviar o convite.')
  } finally {
    actingId.value = null
  }
}

async function revokeInvite(item: SuperDirectorInvite) {
  if (!auth.state.accessToken || !item.id) return
  const confirmed = await confirmAction({
    title: `Revogar o convite de ${item.email}?`,
    description: 'A ligação enviada por correio eletrónico deixa de funcionar.',
    confirmLabel: 'Revogar convite',
    color: 'warning'
  })
  if (!confirmed) return

  actingId.value = item.id
  error.value = ''
  success.value = ''

  try {
    await revokeSuperDirectorInvite(auth.state.accessToken, item.id)
    success.value = 'Convite revogado com sucesso.'
    await loadInvites()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível revogar o convite.')
  } finally {
    actingId.value = null
  }
}

function inviteTypeLabel(item: SuperDirectorInvite) {
  const value = item.target_role || item.role || ''
  if (value === 'course_director') return 'Diretor de Curso'
  if (value === 'student') return 'Aluno'
  if (value === 'staff_technician') return 'Técnico'
  return value || '—'
}

function resetInviteForm() {
  inviteEmail.value = ''
  inviteError.value = ''
}

watch(
  () => [page.value, pageSize.value, filters.target_role, filters.status, filters.batch_id, filters.search],
  async () => {
    await loadInvites()
  }
)

watch(
  () => [filters.target_role, filters.status, filters.batch_id, filters.search],
  () => {
    page.value = 1
  }
)

watch(inviteOpen, (open) => {
  if (open) {
    error.value = ''
  } else {
    resetInviteForm()
  }
})

onMounted(async () => {
  await loadInvites()
})
</script>

<template>
  <UDashboardPanel id="super-director-director-invites">
    <template #header>
      <UDashboardNavbar title="Governação transversal">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <SuperDirectorInvitesNav />

        <UPageCard
          title="Convites de Diretores"
          description="Convites V2 para ativar novos diretores no modelo de governação atual."
          icon="i-lucide-mail"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
              <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

              <div class="flex justify-end">
                <UButton label="Convidar diretor" icon="i-lucide-plus" @click="inviteOpen = true" />
              </div>

              <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                <UFormField label="Tipo">
                  <USelect v-model="filters.target_role" :items="filterTargetOptions" />
                </UFormField>
                <UFormField label="Estado">
                  <USelect v-model="filters.status" :items="filterStatusOptions" />
                </UFormField>
                <UFormField label="Lote">
                  <UInput v-model="filters.batch_id" placeholder="ID do lote" />
                </UFormField>
                <UFormField label="Pesquisar">
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Correio eletrónico" />
                </UFormField>
                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[520px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Tipo</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Ano letivo</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Criado</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Último envio</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="7" class="px-4 py-6 text-center text-toned">A carregar convites...</td>
                    </tr>
                    <tr v-else-if="items.length === 0">
                      <td colspan="7" class="px-4 py-6 text-center text-toned">Não existem convites para apresentar.</td>
                    </tr>
                    <tr v-for="item in items" :key="item.id">
                      <td class="px-4 py-3 text-toned">{{ item.email || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ inviteTypeLabel(item) }}</td>
                      <td class="px-4 py-3 text-toned">{{ item.scope_school_year || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ companyInviteStatusLabel(item.status) }}</td>
                      <td class="px-4 py-3 text-toned">{{ formatSuperDirectorDate(item.created_at) }}</td>
                      <td class="px-4 py-3 text-toned">{{ formatSuperDirectorDateTime(item.sent_at || item.last_sent_at) }}</td>
                      <td class="px-4 py-3">
                        <div v-if="canResendInvite(item) || canRevokeInvite(item)" class="flex gap-2">
                          <TableActionButton v-if="canResendInvite(item)" label="Reenviar" icon="i-lucide-refresh-cw" color="neutral" variant="soft" :loading="actingId === item.id" :disabled="actingId !== null && actingId !== item.id" @click="resendInvite(item)" />
                          <TableActionButton v-if="canRevokeInvite(item)" label="Revogar" icon="i-lucide-ban" color="error" variant="soft" :loading="actingId === item.id" :disabled="actingId !== null && actingId !== item.id" @click="revokeInvite(item)" />
                        </div>
                        <span v-else class="text-sm text-toned">Sem ações disponíveis</span>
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
  </UDashboardPanel>

  <UModal
    v-model:open="inviteOpen"
    title="Convidar Diretor de Curso"
    description="Crie a identidade de Diretor de Curso. O área de responsabilidade é atribuído depois na governação."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="inviteError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="inviteError"
        />
        <UFormField label="Correio eletrónico institucional">
          <UInput
            v-model="inviteEmail"
            :placeholder="institutionEmailPlaceholder('nome.apelido', institutionState.config.allowed_email_domains)"
          />
        </UFormField>

        <UAlert
          color="info"
          variant="soft"
          icon="i-lucide-info"
          title="O convite não atribui curso nem ano de escolaridade."
          description="Depois de aceitar, o Diretor ficará a aguardar a atribuição da área de responsabilidade."
        />

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="inviteOpen = false" />
          <UButton label="Enviar convite" :loading="saving" :disabled="!canSubmitInvite" @click="submitInvite" />
        </div>
      </div>
    </template>
  </UModal>
</template>
