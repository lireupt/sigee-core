<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import {
  fetchPlatformAdmins,
  grantPlatformAdmin,
  platformRoleLabel,
  revokePlatformAdmin,
  searchPlatformUsers,
  summarizePlatformAdminError,
  type PlatformAdminUser
} from '../../utils/platformAdmin'

const auth = useAuthStore()

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const search = ref('')
const admins = ref<PlatformAdminUser[]>([])
const searchResults = ref<PlatformAdminUser[]>([])

const grantOpen = ref(false)
const searchQuery = ref('')
const selectedUserId = ref<number | undefined>(undefined)
const revokeOpen = ref(false)
const revokeTarget = ref<PlatformAdminUser | null>(null)

const filteredAdmins = computed(() => {
  const term = search.value.trim().toLowerCase()
  if (!term) return admins.value

  return admins.value.filter(item =>
    item.name.toLowerCase().includes(term) || item.email.toLowerCase().includes(term)
  )
})

const searchOptions = computed(() =>
  searchResults.value.map(user => ({
    label: `${user.name} · ${user.email} (${platformRoleLabel(user.role)})`,
    value: user.id
  }))
)

async function loadAdmins() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    admins.value = await fetchPlatformAdmins(auth.state.accessToken)
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível carregar os administradores da plataforma.')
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
    searchResults.value = users.filter(user => user.role !== 'platform_admin')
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
    await grantPlatformAdmin(auth.state.accessToken, selectedUserId.value)
    success.value = 'Administrador da plataforma atribuído com sucesso.'
    grantOpen.value = false
    selectedUserId.value = undefined
    searchQuery.value = ''
    searchResults.value = []
    await loadAdmins()
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível atribuir permissões.')
  } finally {
    saving.value = false
  }
}

async function submitRevoke() {
  if (!auth.state.accessToken || !revokeTarget.value) return

  saving.value = true
  error.value = ''
  success.value = ''

  try {
    await revokePlatformAdmin(auth.state.accessToken, revokeTarget.value.id)
    success.value = 'Administrador da plataforma revogado com sucesso.'
    revokeOpen.value = false
    revokeTarget.value = null
    await loadAdmins()
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível revogar permissões.')
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  await loadAdmins()
})
</script>

<template>
  <UDashboardPanel id="admin-platform-admins">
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
          title="Administradores técnicos"
          description="Gestão de acessos platform_admin."
          icon="i-lucide-shield-check"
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

                <UButton
                  label="Adicionar administrador"
                  icon="i-lucide-plus"
                  @click="grantOpen = true"
                />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[440px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="px-4 py-3 text-left font-medium text-toned">Nome</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Perfil</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="4" class="px-4 py-6 text-center text-toned">
                        A carregar administradores...
                      </td>
                    </tr>
                    <tr v-else-if="filteredAdmins.length === 0">
                      <td colspan="4" class="px-4 py-6 text-center text-toned">
                        Não existem administradores da plataforma para apresentar.
                      </td>
                    </tr>
                    <tr v-for="admin in filteredAdmins" :key="admin.id">
                      <td class="px-4 py-3 font-medium text-highlighted">{{ admin.name }}</td>
                      <td class="px-4 py-3 text-toned">{{ admin.email }}</td>
                      <td class="px-4 py-3 text-toned">{{ platformRoleLabel(admin.role) }}</td>
                      <td class="px-4 py-3">
                        <TableActionButton
                          label="Revogar"
                          icon="i-lucide-user-x"
                          color="error"
                          variant="soft"
                          @click="revokeTarget = admin; revokeOpen = true"
                        />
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

  <UModal
    v-model:open="grantOpen"
    title="Adicionar administrador da plataforma"
    description="Pesquise um utilizador existente e atribua permissões de administração."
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
          <UButton label="Atribuir" :loading="saving" :disabled="!selectedUserId" @click="submitGrant" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="revokeOpen"
    title="Revogar administrador da plataforma"
    description="Esta operação remove o acesso de administração à plataforma."
  >
    <template #body>
      <div class="space-y-4">
        <p class="text-sm text-toned">
          Vai revogar permissões a <strong>{{ revokeTarget?.name || revokeTarget?.email }}</strong>.
        </p>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="revokeOpen = false" />
          <UButton label="Revogar" color="error" :loading="saving" @click="submitRevoke" />
        </div>
      </div>
    </template>
  </UModal>
</template>
