<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import { parseApiFormErrors } from '../../utils/apiForm'
import {
  activateCompanyLocation,
  createCompanyLocation,
  deactivateCompanyLocation,
  fetchCompanyLocationsList,
  fetchCompanySettings,
  summarizeCompanyResponseError,
  updateCompanyLocation,
  type CompanyLocationPayload,
  type CompanyLocationSummary
} from '../../utils/companyArea'

const auth = useAuthStore()
const router = useRouter()
const { confirmAction } = useSystemDialog()

const loading = ref(true)
const error = ref('')
const usesTutors = ref(false)
const locations = ref<CompanyLocationSummary[]>([])
const locationSearch = ref('')
const locationStatusFilter = ref('all')
const locationPage = ref(1)
const locationPageSize = ref(10)
const actionLoadingId = ref<number | null>(null)
const actionError = ref('')
const actionSuccess = ref('')

const modalOpen = ref(false)
const editing = ref<CompanyLocationSummary | null>(null)
const formSaving = ref(false)
const formError = ref('')
const formErrors = ref<Record<string, string>>({})
const form = reactive<Required<CompanyLocationPayload>>({
  name: '',
  address_line: '',
  postal_code: '',
  city: '',
  phone: '',
  email: ''
})

const locationStatusFilterOptions = [
  { label: 'Todos os estados', value: 'all' },
  { label: 'Ativas', value: 'active' },
  { label: 'Inativas', value: 'inactive' }
]
const locationPageSizeOptions = [
  { label: '10', value: 10 },
  { label: '20', value: 20 },
  { label: '50', value: 50 }
]
const filteredLocations = computed(() => {
  const query = locationSearch.value.trim().toLowerCase()
  return locations.value.filter((loc) => {
    if (locationStatusFilter.value === 'active' && loc.is_active === false) return false
    if (locationStatusFilter.value === 'inactive' && loc.is_active !== false) return false
    if (!query) return true
    return [
      loc.name,
      loc.address_line,
      loc.postal_code,
      loc.city,
      loc.phone,
      loc.email
    ].some(value => String(value || '').toLowerCase().includes(query))
  })
})
const locationTotalPages = computed(() => Math.max(1, Math.ceil(filteredLocations.value.length / locationPageSize.value)))
const paginatedLocations = computed(() => {
  const safePage = Math.min(locationPage.value, locationTotalPages.value)
  const start = (safePage - 1) * locationPageSize.value
  return filteredLocations.value.slice(start, start + locationPageSize.value)
})

function locationStatusLabel(loc: CompanyLocationSummary) {
  return loc.is_active === false ? 'Inativa' : 'Ativa'
}

function locationStatusColor(loc: CompanyLocationSummary) {
  return loc.is_active === false ? 'error' : 'success'
}

function locationErrorMessage(caught: unknown, fallback: string) {
  const directMessage = extractApiErrorMessage(caught, '')
  if (directMessage) return directMessage

  if (typeof caught === 'object' && caught !== null) {
    const record = caught as Record<string, unknown>
    const responseData = typeof record.response === 'object' && record.response !== null && 'data' in record.response
      ? (record.response as { data?: unknown }).data
      : undefined
    const responseMessage = summarizeCompanyResponseError(responseData, '')
    if (responseMessage) return responseMessage
  }

  return fallback
}

function resetForm() {
  form.name = ''
  form.address_line = ''
  form.postal_code = ''
  form.city = ''
  form.phone = ''
  form.email = ''
  formErrors.value = {}
  formError.value = ''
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

    locations.value = await fetchCompanyLocationsList(auth.state.accessToken)
  } catch (caught) {
    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar as unidades.')
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editing.value = null
  resetForm()
  modalOpen.value = true
}

function openEdit(loc: CompanyLocationSummary) {
  editing.value = loc
  form.name = loc.name || ''
  form.address_line = loc.address_line || ''
  form.postal_code = loc.postal_code || ''
  form.city = loc.city || ''
  form.phone = loc.phone || ''
  form.email = loc.email || ''
  formErrors.value = {}
  formError.value = ''
  modalOpen.value = true
}

function closeModal() {
  if (formSaving.value) return
  modalOpen.value = false
  editing.value = null
}

async function submitForm() {
  if (!auth.state.accessToken || formSaving.value) return
  formSaving.value = true
  formError.value = ''
  formErrors.value = {}

  const payload: CompanyLocationPayload = {
    name: form.name.trim(),
    address_line: form.address_line.trim(),
    postal_code: form.postal_code.trim(),
    city: form.city.trim(),
    phone: form.phone.trim(),
    email: form.email.trim()
  }

  try {
    if (editing.value) {
      const updated = await updateCompanyLocation(editing.value.id, payload, auth.state.accessToken)
      locations.value = locations.value.map(item => (item.id === updated.id ? updated : item))
      actionSuccess.value = 'Unidade atualizada.'
    } else {
      const created = await createCompanyLocation(payload, auth.state.accessToken)
      locations.value = [...locations.value, created]
      actionSuccess.value = 'Unidade criada.'
    }
    modalOpen.value = false
    editing.value = null
  } catch (caught) {
    const parsed = parseApiFormErrors(
      typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
      'Não foi possível guardar a unidade.'
    )
    formError.value = parsed.formError
    formErrors.value = parsed.fieldErrors
  } finally {
    formSaving.value = false
  }
}

async function handleDeactivate(loc: CompanyLocationSummary) {
  if (!auth.state.accessToken || actionLoadingId.value) return
  const confirmed = await confirmAction({
    title: 'Desativar esta unidade?',
    description: 'A unidade deixa de estar disponível para novas atribuições. Se existirem dependências ativas, a plataforma pode impedir a desativação.',
    confirmLabel: 'Desativar unidade',
    color: 'warning'
  })
  if (!confirmed) return

  actionLoadingId.value = loc.id
  actionError.value = ''
  actionSuccess.value = ''
  try {
    const updated = await deactivateCompanyLocation(loc.id, auth.state.accessToken)
    locations.value = locations.value.map(item => (item.id === updated.id ? updated : item))
    actionSuccess.value = 'Unidade desativada.'
  } catch (caught) {
    actionError.value = locationErrorMessage(caught, 'Não foi possível desativar a unidade.')
  } finally {
    actionLoadingId.value = null
  }
}

async function handleActivate(loc: CompanyLocationSummary) {
  if (!auth.state.accessToken || actionLoadingId.value) return
  actionLoadingId.value = loc.id
  actionError.value = ''
  actionSuccess.value = ''
  try {
    const updated = await activateCompanyLocation(loc.id, auth.state.accessToken)
    locations.value = locations.value.map(item => (item.id === updated.id ? updated : item))
    actionSuccess.value = 'Unidade reativada.'
  } catch (caught) {
    actionError.value = locationErrorMessage(caught, 'Não foi possível reativar a unidade.')
  } finally {
    actionLoadingId.value = null
  }
}

watch([locationSearch, locationStatusFilter, locationPageSize], () => {
  locationPage.value = 1
})

watch(locationTotalPages, (total) => {
  if (locationPage.value > total) locationPage.value = total
})

onMounted(loadData)
</script>

<template>
  <UDashboardPanel id="company-locations">
    <template #header>
      <UDashboardNavbar title="Unidades da empresa">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 class="text-xl font-semibold text-highlighted">Unidades da empresa</h1>
            <p class="text-sm text-toned">
              Crie e organize as unidades físicas onde decorrem os estágios.
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <UButton
              icon="i-lucide-plus"
              label="Criar unidade"
              :disabled="!usesTutors"
              @click="openCreate"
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
          description="Ative a tutoria no painel inicial antes de criar unidades."
        >
          <template #actions>
            <UButton color="primary" label="Abrir dashboard" @click="router.push('/company/dashboard')" />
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
          A carregar unidades...
        </div>

        <template v-else-if="usesTutors">
          <UPageCard v-if="!locations.length" title="Sem unidades" icon="i-lucide-building-2" variant="subtle">
            <template #body>
              <div class="space-y-3 text-sm text-toned">
                <p>Não existem unidades configuradas.</p>
                <UButton icon="i-lucide-plus" label="Criar unidade" @click="openCreate" />
              </div>
            </template>
          </UPageCard>

          <UPageCard v-else title="Unidades" icon="i-lucide-building-2" variant="subtle" class="w-full">
            <template #body>
              <div class="mb-4 grid gap-3 lg:grid-cols-[minmax(260px,1fr)_220px_180px]">
                <UFormField label="Pesquisar">
                  <UInput
                    v-model="locationSearch"
                    icon="i-lucide-search"
                    placeholder="Nome, localidade ou contacto"
                  />
                </UFormField>
                <UFormField label="Estado">
                  <USelect v-model="locationStatusFilter" :items="locationStatusFilterOptions" />
                </UFormField>
                <UFormField label="Linhas por página">
                  <USelect v-model="locationPageSize" :items="locationPageSizeOptions" />
                </UFormField>
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[680px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[22%] px-4 py-3 text-left font-medium text-toned">Nome</th>
                      <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Morada</th>
                      <th class="w-[18%] px-4 py-3 text-left font-medium text-toned">Localidade</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Tutores</th>
                      <th class="w-[10%] px-4 py-3 text-left font-medium text-toned">Estágios</th>
                      <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[8%] px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="!filteredLocations.length">
                      <td colspan="7" class="px-4 py-6 text-center text-toned">Não existem unidades para os filtros selecionados.</td>
                    </tr>
                    <tr v-for="loc in paginatedLocations" :key="loc.id">
                      <td class="px-4 py-3 text-toned">{{ loc.name }}</td>
                      <td class="px-4 py-3 text-toned">{{ loc.address_line || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ loc.city || '—' }}</td>
                      <td class="px-4 py-3 text-toned">{{ loc.tutors_count ?? 0 }}</td>
                      <td class="px-4 py-3 text-toned">{{ loc.assignments_count ?? 0 }}</td>
                      <td class="px-4 py-3">
                        <UBadge :color="locationStatusColor(loc)" variant="subtle">{{ locationStatusLabel(loc) }}</UBadge>
                      </td>
                      <td class="px-4 py-3 whitespace-nowrap">
                        <div class="flex flex-nowrap items-center gap-1">
                          <TableActionButton
                            label="Editar localização"
                            icon="i-lucide-pencil"
                            size="xs"
                            :disabled="Boolean(actionLoadingId)"
                            @click="openEdit(loc)"
                          />
                          <TableActionButton
                            v-if="loc.is_active === false"
                            label="Reativar localização"
                            icon="i-lucide-circle-play"
                            color="success"
                            size="xs"
                            :loading="actionLoadingId === loc.id"
                            @click="handleActivate(loc)"
                          />
                          <TableActionButton
                            v-else
                            label="Desativar localização"
                            icon="i-lucide-circle-stop"
                            color="error"
                            size="xs"
                            :loading="actionLoadingId === loc.id"
                            @click="handleDeactivate(loc)"
                          />
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">{{ filteredLocations.length }} unidade(s) encontrada(s).</p>
                <UPagination
                  :page="locationPage"
                  :items-per-page="locationPageSize"
                  :total="filteredLocations.length"
                  :sibling-count="1"
                  show-edges
                  @update:page="locationPage = Math.min($event, locationTotalPages)"
                />
              </div>
            </template>
          </UPageCard>
        </template>
      </div>
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="modalOpen"
    :title="editing ? 'Editar unidade' : 'Criar unidade'"
    description="Defina o nome e os dados de contacto da unidade da empresa."
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          v-if="formError"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="formError"
        />

        <UFormField label="Nome" required :error="formErrors.name">
          <UInput v-model="form.name" placeholder="Por exemplo, Empresa Exemplo" />
        </UFormField>

        <UFormField label="Morada" :error="formErrors.address_line">
          <UInput v-model="form.address_line" placeholder="Rua e número" />
        </UFormField>

        <div class="grid gap-3 md:grid-cols-2">
          <UFormField label="Código postal" :error="formErrors.postal_code">
            <UInput v-model="form.postal_code" placeholder="0000-000" />
          </UFormField>
          <UFormField label="Localidade" :error="formErrors.city">
            <UInput v-model="form.city" placeholder="Cidade" />
          </UFormField>
          <UFormField label="Telefone" :error="formErrors.phone">
            <UInput v-model="form.phone" placeholder="Opcional" />
          </UFormField>
          <UFormField label="Correio eletrónico" :error="formErrors.email">
            <UInput v-model="form.email" type="email" placeholder="Opcional" />
          </UFormField>
        </div>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="outline" :disabled="formSaving" @click="closeModal" />
          <UButton :label="editing ? 'Guardar' : 'Criar'" :loading="formSaving" @click="submitForm" />
        </div>
      </div>
    </template>
  </UModal>
</template>
