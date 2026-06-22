<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { HttpError } from '../../lib/http'
import { lookupAndFillCompanyDataByNif, summarizeCompanyLookupWarning } from '../../utils/companyPublic'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import {
  companyParticipationLabel,
  companyStatusLabel,
  createSuperDirectorManagedCompany,
  fetchPendingCompanyAssociationRequests,
  fetchSuperDirectorCompanies,
  fetchSuperDirectorCourses,
  lookupCompanyByNifInternal,
  requestCompanyCourseAssociation,
  summarizeSuperDirectorError,
  type CompanyInternalLookupResponse,
  type SuperDirectorCompany,
  type SuperDirectorCourse
} from '../../utils/superDirector'

const auth = useAuthStore()
const router = useRouter()
const ALL_STATUS = 'all'
const ALL_PARTICIPATION = 'all'
const ALL_VALIDATION_READINESS = 'all'

const loading = ref(false)
const error = ref('')
const success = ref('')
const activeYearCode = ref('')
const items = ref<SuperDirectorCompany[]>([])
const courses = ref<SuperDirectorCourse[]>([])
const createOpen = ref(false)
const saving = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const pendingAssociationRequests = ref(0)
const pendingAssociationRequestsLoading = ref(false)

const filters = reactive({
  search: '',
  status: ALL_STATUS,
  active_in_active_school_year: ALL_PARTICIPATION,
  validation_ready: ALL_VALIDATION_READINESS
})
const form = reactive({
  legal_name: '',
  vat_number: '',
  company_email: '',
  phone: '',
  address_line: '',
  contact_name: '',
  contact_email: '',
  contact_mobile: '',
  course_ids: [] as number[],
  data_origin: {} as Record<string, string>,
  lookup_meta: {} as Record<string, string>,
  activate_now: true
})
const lookupLoading = ref(false)
const lookupNotice = ref('')
const lookupNoticeColor = ref<'primary' | 'warning'>('primary')

const internalLookupLoading = ref(false)
const duplicateOpen = ref(false)
const duplicateInfo = ref<CompanyInternalLookupResponse | null>(null)
const associationCourseId = ref<number | undefined>(undefined)
const associationSubmitting = ref(false)
const associationNotice = ref('')

const statusOptions = [
  { label: 'Todas as contas', value: ALL_STATUS },
  { label: 'Contas aprovadas', value: 'APPROVED' },
  { label: 'Contas pendentes', value: 'PENDING' },
  { label: 'Contas rejeitadas', value: 'REJECTED' }
]

const participationOptions = [
  { label: 'Todas', value: ALL_PARTICIPATION },
  { label: 'Ativas no ano letivo ativo', value: 'true' },
  { label: 'Inativas no ano letivo ativo', value: 'false' }
]

const validationReadinessOptions = [
  { label: 'Todas', value: ALL_VALIDATION_READINESS },
  { label: 'Prontas para validação', value: 'true' },
  { label: 'Registo ainda incompleto', value: 'false' }
]

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 },
  { label: '100', value: 100 }
]
const courseOptions = computed(() =>
  courses.value.map(course => ({
    id: Number(course.id),
    label: course.code ? `${course.name} (${course.code})` : course.name
  }))
)
const selectedCoursesSummary = computed(() => {
  const count = form.course_ids.length
  return count ? `${count} curso(s) selecionado(s)` : 'Selecionar cursos'
})
const normalizedVatNumber = computed(() => String(form.vat_number || '').replace(/\D/g, '').slice(0, 9))
const canLookupVatNumber = computed(() => /^\d{9}$/.test(normalizedVatNumber.value))

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const associationRequestsButtonLabel = computed(() =>
  pendingAssociationRequests.value > 0
    ? `Pedidos de associação (${pendingAssociationRequests.value})`
    : 'Pedidos de associação'
)

async function loadSupportData() {
  if (!auth.state.accessToken) return

  try {
    const context = await fetchPlatformContext(auth.state.accessToken)
    activeYearCode.value = context.active_school_year?.code || ''
    const response = await fetchSuperDirectorCourses(auth.state.accessToken, {
      page_size: 500,
      active: 'true',
      school_year: activeYearCode.value || undefined
    })
    courses.value = response.items
  } catch {
    activeYearCode.value = ''
    courses.value = []
  }
}

async function loadPendingAssociationRequestsCount() {
  if (!auth.state.accessToken) return
  pendingAssociationRequestsLoading.value = true
  try {
    const response = await fetchPendingCompanyAssociationRequests(auth.state.accessToken, { status: 'pending' })
    pendingAssociationRequests.value = response.results.length
  } catch {
    pendingAssociationRequests.value = 0
  } finally {
    pendingAssociationRequestsLoading.value = false
  }
}

function resetForm() {
  form.legal_name = ''
  form.vat_number = ''
  form.company_email = ''
  form.phone = ''
  form.address_line = ''
  form.contact_name = ''
  form.contact_email = ''
  form.contact_mobile = ''
  form.course_ids = []
  form.data_origin = {}
  form.lookup_meta = {}
  form.activate_now = true
  lookupNotice.value = ''
  lookupNoticeColor.value = 'primary'
  associationCourseId.value = undefined
  associationNotice.value = ''
}

function setLookupWarning(message: string) {
  lookupNoticeColor.value = 'warning'
  lookupNotice.value = message
}

async function lookupCompanyByVatNumber() {
  if (!auth.state.accessToken) return

  form.vat_number = normalizedVatNumber.value
  lookupNotice.value = ''
  associationNotice.value = ''

  if (!canLookupVatNumber.value) {
    setLookupWarning('Introduza um NIF português válido com 9 dígitos.')
    return
  }

  lookupLoading.value = true
  internalLookupLoading.value = true

  try {
    // STEP 1: internal lookup first. Always.
    let internalResult: CompanyInternalLookupResponse
    try {
      internalResult = await lookupCompanyByNifInternal(auth.state.accessToken, form.vat_number)
    } catch (caught) {
      setLookupWarning(
        caught instanceof HttpError
          ? caught.message || 'Não foi possível verificar o NIF na plataforma.'
          : 'Não foi possível verificar o NIF na plataforma.'
      )
      return
    }

    if (internalResult.exists) {
      duplicateInfo.value = internalResult
      duplicateOpen.value = true
      lookupNoticeColor.value = 'warning'
      lookupNotice.value = 'Esta empresa já se encontra registada na plataforma. Consulte o detalhe antes de criar um novo registo.'
      return
    }

    // STEP 2: external NIF.pt lookup only as autofill helper.
    try {
      const result = await lookupAndFillCompanyDataByNif(form, form.vat_number, auth.state.accessToken, 'super_director')
      Object.assign(form, result.form)
      lookupNoticeColor.value = 'primary'
      lookupNotice.value = `Esta empresa ainda não existe na plataforma. ${result.notice}`
    } catch (caught) {
      form.lookup_meta = {}
      lookupNoticeColor.value = 'primary'
      lookupNotice.value = `Esta empresa ainda não existe na plataforma. ${summarizeCompanyLookupWarning(caught)}`
    }
  } finally {
    lookupLoading.value = false
    internalLookupLoading.value = false
  }
}

async function checkDuplicateNifBeforeSave() {
  if (!auth.state.accessToken) return false
  form.vat_number = normalizedVatNumber.value
  if (!canLookupVatNumber.value) return false

  const result = await lookupCompanyByNifInternal(auth.state.accessToken, form.vat_number)
  if (!result.exists) return false

  duplicateInfo.value = result
  duplicateOpen.value = true
  lookupNoticeColor.value = 'warning'
  lookupNotice.value = 'Esta empresa já se encontra registada na plataforma. Consulte o detalhe antes de criar uma nova empresa.'
  return true
}

async function requestAssociationFromDuplicate() {
  if (!auth.state.accessToken) return
  if (!duplicateInfo.value || !duplicateInfo.value.exists) return
  if (!associationCourseId.value) {
    associationNotice.value = 'Selecione o curso para associar.'
    return
  }
  associationSubmitting.value = true
  associationNotice.value = ''
  try {
    const result = await requestCompanyCourseAssociation(
      auth.state.accessToken,
      duplicateInfo.value.company.uuid,
      { course_id: associationCourseId.value }
    )
    if (result.status === 'already_active') {
      success.value = 'Esta empresa já está ativa para este curso.'
    } else if (result.status === 'already_pending') {
      success.value = 'Já existe um pedido pendente para associar esta empresa a este curso.'
    } else {
      success.value = 'Pedido criado. Pode aprová-lo na fila de pedidos pendentes.'
    }
    duplicateOpen.value = false
    duplicateInfo.value = null
    createOpen.value = false
    resetForm()
    await loadCompanies()
    await loadPendingAssociationRequestsCount()
  } catch (caught) {
    associationNotice.value = summarizeSuperDirectorError(
      caught,
      'Não foi possível criar o pedido de associação.'
    )
  } finally {
    associationSubmitting.value = false
  }
}

async function saveCompany() {
  if (!auth.state.accessToken) return
  saving.value = true
  error.value = ''
  success.value = ''
  try {
    form.vat_number = normalizedVatNumber.value
    if (await checkDuplicateNifBeforeSave()) {
      return
    }
    const created = await createSuperDirectorManagedCompany(auth.state.accessToken, {
      ...form,
      school_year: activeYearCode.value || undefined
    })
    success.value = form.activate_now
      ? 'Empresa adicionada e ativada para os cursos escolhidos. Foi enviado correio eletrónico com ativação opcional da conta.'
      : 'Empresa adicionada como pendente. Reveja-a na fila de pedidos pendentes para a ativar.'
    createOpen.value = false
    resetForm()
    await loadCompanies()
    await loadPendingAssociationRequestsCount()
    if (created.id) {
      void router.push(`/super-director/companies/${created.id}`)
    }
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível adicionar a empresa.')
  } finally {
    saving.value = false
  }
}

async function loadCompanies() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorCompanies(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      search: filters.search || undefined,
      status: filters.status !== ALL_STATUS ? filters.status : undefined,
      active_in_active_school_year:
        filters.active_in_active_school_year !== ALL_PARTICIPATION
          ? filters.active_in_active_school_year
          : undefined,
      validation_ready:
        filters.validation_ready !== ALL_VALIDATION_READINESS
          ? filters.validation_ready
          : undefined
    })

    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as empresas.')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.search = ''
  filters.status = ALL_STATUS
  filters.active_in_active_school_year = ALL_PARTICIPATION
  filters.validation_ready = ALL_VALIDATION_READINESS
  page.value = 1
}

function openDetail(id?: number | string) {
  if (!id) return
  void router.push(`/super-director/companies/${id}`)
}
watch(
  () => [page.value, pageSize.value, filters.search, filters.status, filters.active_in_active_school_year, filters.validation_ready],
  async () => {
    await loadCompanies()
  }
)

watch(
  () => [filters.search, filters.status, filters.active_in_active_school_year, filters.validation_ready],
  () => {
    page.value = 1
  }
)

onMounted(async () => {
  await loadSupportData()
  await Promise.all([
    loadCompanies(),
    loadPendingAssociationRequestsCount()
  ])
})
</script>

<template>
  <UDashboardPanel id="super-director-companies">
    <template #header>
      <UDashboardNavbar title="Supervisão transversal">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Acompanhamento de empresas"
          description="Conta global, participação anual e cursos autorizados por ano letivo."
          icon="i-lucide-building-2"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="activeYearCode"
                color="info"
                variant="soft"
                icon="i-lucide-calendar-check-2"
                :title="`Ano letivo em contexto: ${activeYearCode}`"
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

              <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
                <UFormField label="Pesquisar">
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome ou email" />
                </UFormField>

                <UFormField label="Conta">
                  <USelect v-model="filters.status" :items="statusOptions" />
                </UFormField>

                <UFormField label="Participação anual">
                  <USelect v-model="filters.active_in_active_school_year" :items="participationOptions" />
                </UFormField>

                <UFormField label="Prontidão para validação">
                  <USelect v-model="filters.validation_ready" :items="validationReadinessOptions" />
                </UFormField>

                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="flex flex-wrap justify-end gap-2">
                <UButton
                  :label="associationRequestsButtonLabel"
                  icon="i-lucide-network"
                  :color="pendingAssociationRequests > 0 ? 'warning' : 'neutral'"
                  :variant="pendingAssociationRequests > 0 ? 'soft' : 'outline'"
                  :loading="pendingAssociationRequestsLoading"
                  @click="router.push('/super-director/company-association-requests')"
                >
                  <template v-if="pendingAssociationRequests > 0" #trailing>
                    <UBadge color="warning" variant="solid" size="sm">
                      {{ pendingAssociationRequests }} pendentes
                    </UBadge>
                  </template>
                </UButton>
                <UButton
                  label="Limpar filtros"
                  color="neutral"
                  variant="outline"
                  icon="i-lucide-rotate-ccw"
                  @click="resetFilters"
                />
                <UButton
                  label="Adicionar empresa"
                  icon="i-lucide-plus"
                  @click="createOpen = true"
                />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Nome</th>
                      <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Conta</th>
                      <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Registo</th>
                      <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Participação anual</th>
                      <th class="w-[96px] px-4 py-3 text-left font-medium text-toned">Ação</th>
                    </tr>
                  </thead>

                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        A carregar empresas...
                      </td>
                    </tr>

                    <tr v-else-if="items.length === 0">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        Não existem empresas para apresentar.
                      </td>
                    </tr>

                    <tr v-for="item in items" :key="item.id">
                      <td class="px-4 py-3 font-medium text-highlighted">
                        <TableText :value="item.legal_name || item.trade_name" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        <TableText :value="item.company_email || item.contact_email" />
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ companyStatusLabel(item.status) }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.profile_completed ? 'Pronta para validação' : 'Registo incompleto' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ companyParticipationLabel(item) }}
                      </td>
                      <td class="px-4 py-3">
                        <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openDetail(item.id)" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">
                  {{ total }} empresa(s) encontrada(s).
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
    </template>
  </UDashboardPanel>

  <UModal
    v-model:open="createOpen"
    title="Adicionar empresa"
    description="Crie uma empresa sem criar conta de utilizador. O correio eletrónico de ativação é opcional."
  >
    <template #body>
      <div class="space-y-4">
        <div class="grid gap-3 md:grid-cols-2">
          <UFormField label="Nome" required>
            <UInput v-model="form.legal_name" placeholder="Nome da empresa" />
          </UFormField>
          <UFormField label="NIF" required help="Verifica primeiro a plataforma; só depois consulta dados públicos.">
            <div class="flex gap-2">
              <UInput v-model="form.vat_number" maxlength="9" placeholder="123456789" class="min-w-0 flex-1" />
              <UButton
                icon="i-lucide-search"
                color="neutral"
                variant="outline"
                aria-label="Verificar NIF na plataforma e preencher dados"
                :loading="lookupLoading || internalLookupLoading"
                :disabled="!canLookupVatNumber || saving"
                @click="lookupCompanyByVatNumber"
              />
            </div>
          </UFormField>
          <UFormField label="Correio eletrónico" required>
            <UInput v-model="form.company_email" type="email" placeholder="empresa@exemplo.pt" />
          </UFormField>
          <UFormField label="Telefone">
            <UInput v-model="form.phone" placeholder="Telefone geral" />
          </UFormField>
          <UFormField label="Pessoa de contacto" required>
            <UInput v-model="form.contact_name" placeholder="Nome do contacto" />
          </UFormField>
          <UFormField label="Correio eletrónico do contacto">
            <UInput v-model="form.contact_email" type="email" placeholder="contacto@exemplo.pt" />
          </UFormField>
          <UFormField label="Telefone do contacto">
            <UInput v-model="form.contact_mobile" placeholder="Contacto direto" />
          </UFormField>
          <UFormField label="Morada">
            <UInput v-model="form.address_line" placeholder="Morada" />
          </UFormField>
        </div>

        <UAlert
          v-if="lookupNotice"
          :color="lookupNoticeColor"
          variant="soft"
          icon="i-lucide-search-check"
          :title="lookupNotice"
        />

        <UFormField label="Cursos autorizados" required>
          <USelectMenu
            v-model="form.course_ids"
            :items="courseOptions"
            value-key="id"
            label-key="label"
            multiple
            class="w-full"
          >
            <template #default>
              <span class="block truncate text-left">{{ selectedCoursesSummary }}</span>
            </template>
          </USelectMenu>
        </UFormField>

        <UFormField label="Ativação">
          <div class="flex flex-col gap-2 text-sm">
            <label class="flex items-center gap-2">
              <input v-model="form.activate_now" type="radio" :value="true" />
              <span>Guardar e ativar agora (cria participação anual e cursos autorizados)</span>
            </label>
            <label class="flex items-center gap-2">
              <input v-model="form.activate_now" type="radio" :value="false" />
              <span>Guardar como pendente de revisão (fica na fila para aprovação posterior)</span>
            </label>
          </div>
        </UFormField>

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="createOpen = false" />
          <UButton label="Adicionar empresa" icon="i-lucide-plus" :loading="saving" @click="saveCompany" />
        </div>
      </div>
    </template>
  </UModal>

  <UModal
    v-model:open="duplicateOpen"
    title="Esta empresa já existe na plataforma"
    description="Não é possível duplicar o registo. Pode criar um pedido pendente de associação ao curso pretendido."
  >
    <template #body>
      <div v-if="duplicateInfo && duplicateInfo.exists" class="space-y-4">
        <div class="rounded-lg border border-default bg-elevated/30 p-4 space-y-1">
          <p class="font-medium text-highlighted">{{ duplicateInfo.company.legal_name }}</p>
          <p class="text-sm text-toned">NIF: {{ duplicateInfo.company.nif }}</p>
          <p class="text-sm text-toned">Estado: {{ companyStatusLabel(duplicateInfo.company.status) }}</p>
          <p v-if="duplicateInfo.active_courses_in_active_school_year.length" class="text-sm text-toned">
            Cursos autorizados no ano letivo
            <span v-if="duplicateInfo.active_school_year_code">{{ duplicateInfo.active_school_year_code }}</span
            >:
            <span class="font-medium">
              {{ duplicateInfo.active_courses_in_active_school_year.map(c => c.name).join(', ') }}
            </span>
          </p>
          <p v-else class="text-sm text-toned">Sem cursos autorizados no ano letivo atual.</p>
        </div>

        <UFormField label="Curso a associar" required>
          <USelect
            v-model="associationCourseId"
            :items="courseOptions.map(c => ({ label: c.label, value: c.id }))"
          />
        </UFormField>

        <UAlert
          v-if="associationNotice"
          color="warning"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="associationNotice"
        />

        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="duplicateOpen = false" />
          <UButton
            label="Solicitar associação ao curso"
            icon="i-lucide-link"
            :loading="associationSubmitting"
            @click="requestAssociationFromDuplicate"
          />
        </div>
      </div>
    </template>
  </UModal>
</template>
