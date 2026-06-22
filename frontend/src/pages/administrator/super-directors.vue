<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useLoading } from '../../composables/useLoading'
import { useAuthStore } from '../../stores/auth'
import {
  fetchPlatformSuperDirectors,
  grantSuperDirector,
  inviteSuperDirector,
  platformRoleLabel,
  searchPlatformUsers,
  summarizePlatformAdminError,
  type PendingSuperDirectorInvite,
  type PlatformAdminUser
} from '../../utils/platformAdmin'
import { getInstitutionConfig } from '../../composables/useInstitutionConfig'
import { institutionEmailPlaceholder } from '../../utils/institutionEmail'

const auth = useAuthStore()
const { withLoading } = useLoading()
const institutionState = getInstitutionConfig()

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const search = ref('')
const superDirectors = ref<PlatformAdminUser[]>([])
const pendingInvites = ref<PendingSuperDirectorInvite[]>([])
const searchResults = ref<PlatformAdminUser[]>([])

const grantOpen = ref(false)
const searchQuery = ref('')
const selectedUserId = ref<number | undefined>(undefined)
const inviteOpen = ref(false)
const inviteEmail = ref('')

const filteredSuperDirectors = computed(() => {
  const term = search.value.trim().toLowerCase()
  if (!term) return superDirectors.value

  return superDirectors.value.filter(item =>
    item.name.toLowerCase().includes(term) || item.email.toLowerCase().includes(term)
  )
})

const searchOptions = computed(() =>
  searchResults.value.map(user => ({
    label: `${user.name} · ${user.email} (${platformRoleLabel(user.role)})`,
    value: user.id
  }))
)

function formatDate(value?: string) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString('pt-PT')
}

async function loadData() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const data = await fetchPlatformSuperDirectors(auth.state.accessToken)
    superDirectors.value = data.users
    pendingInvites.value = data.pending_invites
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível carregar os super diretores.')
  } finally {
    loading.value = false
  }
}

async function runSearch() {
  if (!auth.state.accessToken) return

  const query = searchQuery.value.trim()
  if (query.length < 2) {
    searchResults.value = []
    return
  }

  try {
    const users = await searchPlatformUsers(auth.state.accessToken, query)
    searchResults.value = users.filter(user => !['super_director', 'platform_admin', 'company', 'student'].includes(user.role))
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível pesquisar utilizadores.')
  }
}

async function submitGrant() {
  if (!auth.state.accessToken || !selectedUserId.value) return

  saving.value = true
  error.value = ''
  success.value = ''

  try {
    await grantSuperDirector(auth.state.accessToken, selectedUserId.value)
    success.value = 'Super diretor atribuído com sucesso.'
    grantOpen.value = false
    searchQuery.value = ''
    selectedUserId.value = undefined
    searchResults.value = []
    await loadData()
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível promover o utilizador.')
  } finally {
    saving.value = false
  }
}

async function submitInvite() {
  if (!auth.state.accessToken) return

  const email = inviteEmail.value.trim()
  if (!email) {
    error.value = 'Correio eletrónico é obrigatório.'
    return
  }

  saving.value = true
  error.value = ''
  success.value = ''

  try {
    await withLoading('A enviar convite de super diretor...', async () => {
      await inviteSuperDirector(auth.state.accessToken as string, email)
      success.value = 'Convite enviado com sucesso.'
      inviteOpen.value = false
      inviteEmail.value = ''
      await loadData()
    })
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível enviar o convite.')
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  await loadData()
})
</script>

<template>
  <UDashboardPanel id="admin-super-directors">
    <template #header>
      <UDashboardNavbar title="Administração da plataforma">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Super diretores"
          description="Definir quem assume a função de super diretor na plataforma."
          icon="i-lucide-users"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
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

              <div class="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
                <UFormField label="Pesquisar">
                  <UInput
                    v-model="search"
                    icon="i-lucide-search"
                    placeholder="Filtrar por nome ou correio eletrónico"
                    class="min-w-72"
                  />
                </UFormField>

                <div class="flex flex-wrap gap-2">
                  <UButton
                    label="Promover existente"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-user-plus"
                    @click="grantOpen = true"
                  />
                  <UButton
                    label="Convidar super diretor"
                    icon="i-lucide-mail-plus"
                    @click="inviteOpen = true"
                  />
                </div>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[440px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="px-4 py-3 text-left font-medium text-toned">Nome</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Perfil</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="3" class="px-4 py-6 text-center text-toned">
                        A carregar super diretores...
                      </td>
                    </tr>
                    <tr v-else-if="filteredSuperDirectors.length === 0">
                      <td colspan="3" class="px-4 py-6 text-center text-toned">
                        Não existem super diretores para apresentar.
                      </td>
                    </tr>
                    <tr v-for="user in filteredSuperDirectors" :key="user.id">
                      <td class="px-4 py-3 font-medium text-highlighted">{{ user.name }}</td>
                      <td class="px-4 py-3 text-toned">{{ user.email }}</td>
                      <td class="px-4 py-3 text-toned">{{ platformRoleLabel(user.role) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
        </UPageCard>

        <UPageCard
          title="Convites pendentes"
          description="Convites ativos para futuros super diretores."
          icon="i-lucide-mail"
          variant="subtle"
        >
          <template #body>
            <div class="w-full overflow-x-auto rounded-xl border border-default">
              <table class="w-full min-w-[440px] table-fixed divide-y divide-default text-sm">
                <thead class="bg-elevated/50">
                  <tr>
                    <th class="px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                    <th class="px-4 py-3 text-left font-medium text-toned">Criado</th>
                    <th class="px-4 py-3 text-left font-medium text-toned">Expira</th>
                    <th class="px-4 py-3 text-left font-medium text-toned">Criado por</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-default">
                  <tr v-if="pendingInvites.length === 0">
                    <td colspan="4" class="px-4 py-6 text-center text-toned">
                      Não existem convites pendentes para super diretores.
                    </td>
                  </tr>
                  <tr v-for="invite in pendingInvites" :key="invite.id">
                    <td class="px-4 py-3 font-medium text-highlighted">{{ invite.email }}</td>
                    <td class="px-4 py-3 text-toned">{{ formatDate(invite.created_at) }}</td>
                    <td class="px-4 py-3 text-toned">{{ formatDate(invite.expires_at) }}</td>
                    <td class="px-4 py-3 text-toned">{{ invite.created_by_email || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="grantOpen"
    title="Promover para super diretor"
    description="Pesquise um utilizador existente e promova-o para super diretor."
  >
    <template #body>
      <div class="space-y-4">
        <UFormField label="Pesquisar utilizador">
          <div class="flex gap-2">
            <UInput
              v-model="searchQuery"
              class="flex-1"
              placeholder="Nome ou correio eletrónico"
              @keyup.enter="runSearch"
            />
            <UButton label="Pesquisar" color="neutral" variant="outline" @click="runSearch" />
          </div>
        </UFormField>

        <UFormField label="Selecionar utilizador">
          <USelect
            v-model="selectedUserId"
            :items="searchOptions"
            placeholder="Escolher utilizador"
          />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="grantOpen = false" />
          <UButton label="Promover" :loading="saving" :disabled="!selectedUserId" @click="submitGrant" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="inviteOpen"
    title="Convidar super diretor"
    description="Envie um convite para um novo super diretor através do correio eletrónico institucional."
  >
    <template #body>
      <div class="space-y-4">
        <UFormField label="Correio eletrónico institucional">
          <UInput
            v-model="inviteEmail"
            type="email"
            :placeholder="institutionEmailPlaceholder('nome.apelido', institutionState.config.allowed_email_domains)"
          />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="inviteOpen = false" />
          <UButton label="Enviar convite" :loading="saving" @click="submitInvite" />
        </div>
      </div>
    </template>
  </UModal>
</template>
