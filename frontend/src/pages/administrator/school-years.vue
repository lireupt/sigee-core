<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  activateSchoolYear,
  canActivateSchoolYear,
  canCloseSchoolYear,
  canEditSchoolYear,
  closeSchoolYear,
  createSchoolYear,
  fetchPlatformContext,
  fetchSchoolYears,
  formatPlatformDate,
  schoolYearStatusLabel,
  summarizePlatformAdminError,
  type SchoolYear,
  type SchoolYearForm,
  updateSchoolYear
} from '../../utils/platformAdmin'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()

const loading = ref(false)
const saving = ref(false)
const acting = ref(false)
const error = ref('')
const success = ref('')
const search = ref('')
const statusFilter = ref('all')
const activeYearCode = ref('')
const requiresSetup = ref(false)
const schoolYears = ref<SchoolYear[]>([])

const formOpen = ref(false)
const formMode = ref<'create' | 'edit'>('create')
const editingId = ref<number | null>(null)
const form = reactive<SchoolYearForm>({
  code: '',
  starts_on: '',
  ends_on: ''
})

const actionOpen = ref(false)
const actionType = ref<'activate' | 'close'>('activate')
const actionTarget = ref<SchoolYear | null>(null)
const confirmText = ref('')

const filteredYears = computed(() => {
  const term = search.value.trim().toLowerCase()

  return schoolYears.value.filter((item) => {
    const status = (item.status || '').toLowerCase()
    const matchesStatus = statusFilter.value === 'all' || status === statusFilter.value
    const matchesSearch = !term
      || (item.code || '').toLowerCase().includes(term)
      || status.includes(term)

    return matchesStatus && matchesSearch
  })
})

const actionTitle = computed(() => actionType.value === 'activate' ? 'Ativar ano letivo' : 'Fechar ano letivo')
const actionButtonLabel = computed(() => actionType.value === 'activate' ? 'Ativar' : 'Fechar')
const canConfirmAction = computed(() => confirmText.value.trim().toUpperCase() === 'CONFIRMAR')

function resetMessages() {
  error.value = ''
  success.value = ''
}

function resetForm() {
  form.code = ''
  form.starts_on = ''
  form.ends_on = ''
  editingId.value = null
}

function openCreateModal() {
  resetMessages()
  resetForm()
  formMode.value = 'create'
  formOpen.value = true
}

function openEditModal(item: SchoolYear) {
  resetMessages()
  formMode.value = 'edit'
  editingId.value = item.id
  form.code = item.code || ''
  form.starts_on = item.starts_on || ''
  form.ends_on = item.ends_on || ''
  formOpen.value = true
}

function closeFormModal() {
  formOpen.value = false
}

function openActionModal(type: 'activate' | 'close', item: SchoolYear) {
  resetMessages()
  actionType.value = type
  actionTarget.value = item
  confirmText.value = ''
  actionOpen.value = true
}

function closeActionModal() {
  actionOpen.value = false
  actionTarget.value = null
  confirmText.value = ''
}

function validateForm() {
  if (!form.code.trim()) return 'O código do ano letivo é obrigatório.'
  if (!form.starts_on) return 'A data de início é obrigatória.'
  if (!form.ends_on) return 'A data de fim é obrigatória.'
  return ''
}

async function loadPage() {
  if (!auth.state.accessToken) return

  loading.value = true
  resetMessages()

  try {
    const [context, years] = await Promise.all([
      fetchPlatformContext(auth.state.accessToken),
      fetchSchoolYears(auth.state.accessToken)
    ])

    activeYearCode.value = context.active_school_year?.code || ''
    requiresSetup.value = context.requires_setup === true || context.has_active_school_year === false
    schoolYears.value = years
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível carregar os anos letivos.')
  } finally {
    loading.value = false
  }
}

async function submitForm() {
  if (!auth.state.accessToken) return

  const validationError = validateForm()
  if (validationError) {
    error.value = validationError
    return
  }

  saving.value = true
  resetMessages()

  try {
    if (formMode.value === 'create') {
      await createSchoolYear(auth.state.accessToken, { ...form })
      success.value = 'Ano letivo criado com sucesso.'
    } else if (editingId.value) {
      await updateSchoolYear(auth.state.accessToken, editingId.value, { ...form })
      success.value = 'Ano letivo atualizado com sucesso.'
    }

    closeFormModal()
    await loadPage()
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível guardar o ano letivo.')
  } finally {
    saving.value = false
  }
}

async function submitAction() {
  if (!auth.state.accessToken || !actionTarget.value?.id || !canConfirmAction.value) return

  acting.value = true
  resetMessages()

  try {
    if (actionType.value === 'activate') {
      await activateSchoolYear(auth.state.accessToken, actionTarget.value.id)
      success.value = 'Ano letivo ativado com sucesso.'
    } else {
      await closeSchoolYear(auth.state.accessToken, actionTarget.value.id)
      success.value = 'Ano letivo fechado com sucesso.'
    }

    closeActionModal()
    await loadPage()
  } catch (caught) {
    error.value = summarizePlatformAdminError(
      caught,
      actionType.value === 'activate'
        ? 'Não foi possível ativar o ano letivo.'
        : 'Não foi possível fechar o ano letivo.'
    )
  } finally {
    acting.value = false
  }
}

onMounted(async () => {
  await loadPage()
})
</script>

<template>
  <UDashboardPanel id="admin-school-years">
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
          title="Anos letivos"
          description="Gestão central dos anos letivos da plataforma."
          icon="i-lucide-calendar-range"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="activeYearCode"
                color="info"
                variant="soft"
                icon="i-lucide-info"
                :title="`Ano ativo atual: ${activeYearCode}`"
              />

              <UAlert
                v-else-if="requiresSetup"
                color="warning"
                variant="soft"
                icon="i-lucide-triangle-alert"
                title="Sem ano letivo ativo"
                description="Crie um ano letivo e ative-o para libertar os fluxos da plataforma da plataforma."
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

              <div class="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
                <div class="grid gap-3 sm:grid-cols-2 lg:w-full lg:max-w-2xl">
                  <UFormField label="Pesquisar">
                    <UInput
                      v-model="search"
                      icon="i-lucide-search"
                      placeholder="Filtrar por código ou estado"
                    />
                  </UFormField>

                  <UFormField label="Estado">
                    <USelect
                      v-model="statusFilter"
                      :items="[
                        { label: 'Todos', value: 'all' },
                        { label: 'Ativo', value: 'active' },
                        { label: 'Planeado', value: 'planned' },
                        { label: 'Fechado', value: 'closed' }
                      ]"
                    />
                  </UFormField>
                </div>

                <UButton
                  label="Novo ano letivo"
                  icon="i-lucide-plus"
                  :loading="loading"
                  @click="openCreateModal"
                />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[440px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="px-4 py-3 text-left font-medium text-toned">Código</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Início</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Fim</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
                    </tr>
                  </thead>

                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">
                        A carregar anos letivos...
                      </td>
                    </tr>

                    <tr v-else-if="filteredYears.length === 0">
                      <td colspan="5" class="px-4 py-6 text-center text-toned">
                        Não existem anos letivos para apresentar.
                      </td>
                    </tr>

                    <tr v-for="item in filteredYears" :key="item.id" class="align-top">
                      <td class="px-4 py-3 font-medium text-highlighted">
                        {{ item.code }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ formatPlatformDate(item.starts_on) }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ formatPlatformDate(item.ends_on) }}
                      </td>
                      <td class="px-4 py-3">
                        <UBadge variant="subtle">
                          {{ schoolYearStatusLabel(item.status) }}
                        </UBadge>
                      </td>
                      <td class="px-4 py-3">
                        <div class="flex flex-wrap gap-2">
                          <TableActionButton
                            v-if="canEditSchoolYear(item)"
                            label="Editar"
                            icon="i-lucide-pencil"
                            @click="openEditModal(item)"
                          />
                          <TableActionButton
                            v-if="canActivateSchoolYear(item)"
                            label="Ativar"
                            icon="i-lucide-circle-play"
                            color="success"
                            @click="openActionModal('activate', item)"
                          />
                          <TableActionButton
                            v-if="canCloseSchoolYear(item)"
                            label="Fechar"
                            icon="i-lucide-circle-stop"
                            color="error"
                            @click="openActionModal('close', item)"
                          />
                        </div>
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
    v-model:open="formOpen"
    :title="formMode === 'create' ? 'Novo ano letivo' : 'Editar ano letivo'"
    description="Defina o código e o intervalo de datas do ano letivo."
  >
    <template #body>
      <div class="space-y-4">
        <UFormField label="Código">
          <UInput v-model="form.code" placeholder="2026/2027" />
        </UFormField>

        <UFormField label="Data de início">
          <UInput v-model="form.starts_on" type="date" />
        </UFormField>

        <UFormField label="Data de fim">
          <UInput v-model="form.ends_on" type="date" />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="closeFormModal" />
          <UButton
            :label="formMode === 'create' ? 'Criar' : 'Guardar'"
            :loading="saving"
            @click="submitForm"
          />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="actionOpen"
    :title="actionTitle"
    description="Esta operação altera o estado global do ano letivo."
  >
    <template #body>
      <div class="space-y-4">
        <p class="text-sm leading-6 text-toned">
          Vai {{ actionType === 'activate' ? 'ativar' : 'fechar' }}
          <strong>{{ actionTarget?.code }}</strong>.
        </p>

        <UFormField label="Confirmação" help="Escreva CONFIRMAR para continuar.">
          <UInput v-model="confirmText" placeholder="CONFIRMAR" />
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="closeActionModal" />
          <UButton
            :label="actionButtonLabel"
            :color="actionType === 'activate' ? 'success' : 'error'"
            :disabled="!canConfirmAction"
            :loading="acting"
            @click="submitAction"
          />
        </div>
      </div>
    </template>
  </UModal>
</template>
