<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useAuthStore } from '../../stores/auth'
import {
  companyStatusLabel,
  fetchDirectorCompanyCatalog,
  fetchDirectorCourses,
  requestDirectorCompanyCourseAssociation,
  summarizeSuperDirectorError,
  type DirectorCompanyCatalogItem,
  type DirectorCourse
} from '../../utils/director'
import { fetchPlatformContext } from '../../utils/platformAdmin'

const auth = useAuthStore()

const ALL = 'all'
const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const success = ref('')
const activeYearCode = ref('')
const items = ref<DirectorCompanyCatalogItem[]>([])
const courses = ref<DirectorCourse[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const confirmOpen = ref(false)
const selectedCompany = ref<DirectorCompanyCatalogItem | null>(null)
const associationNote = ref('')
const detailOpen = ref(false)
const detailCompany = ref<DirectorCompanyCatalogItem | null>(null)

const filters = reactive({
  name: '',
  nif: '',
  course_id: ALL as string | number,
  authorized_course_id: ALL as string | number,
  operational_state: ALL,
  association_state: ALL
})

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 },
  { label: '100', value: 100 }
]

const operationalOptions = [
  { label: 'Todos os estados', value: ALL },
  { label: 'Ativas', value: 'active' },
  { label: 'Inativas', value: 'inactive' }
]

const associationOptions = [
  { label: 'Todas', value: ALL },
  { label: 'Já associadas', value: 'associated' },
  { label: 'Pedido pendente', value: 'pending' },
  { label: 'Disponíveis', value: 'available' },
  { label: 'Inativas', value: 'inactive' }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const courseOptions = computed(() => [
  { label: 'O meu curso', value: ALL },
  ...courses.value.map(course => ({
    label: course.code ? `${course.name} (${course.code})` : course.name,
    value: Number(course.id)
  }))
])
const authorizedCourseOptions = computed(() => [
  { label: 'Todos os cursos', value: ALL },
  ...courses.value.map(course => ({
    label: course.code ? `${course.name} (${course.code})` : course.name,
    value: Number(course.id)
  }))
])

function normalizedFilter(value: string | number) {
  return value === ALL ? undefined : value
}

function normalizedStringFilter(value: string) {
  return value === ALL ? undefined : value
}

function stateLabel(item: DirectorCompanyCatalogItem) {
  if (item.my_course_state === 'associated') return 'Já associada'
  if (item.my_course_state === 'pending') return 'Pedido pendente'
  if (item.my_course_state === 'inactive') return 'Inativa'
  return 'Disponível'
}

function stateColor(item: DirectorCompanyCatalogItem) {
  if (item.my_course_state === 'associated') return 'info'
  if (item.my_course_state === 'pending') return 'warning'
  if (item.my_course_state === 'inactive') return 'error'
  return 'success'
}

function actionLabel(item: DirectorCompanyCatalogItem) {
  if (item.available_action === 'already_associated') return 'Já associada'
  if (item.available_action === 'pending_request') return 'Pedido pendente'
  if (item.available_action === 'inactive') return 'Inativa'
  return 'Pedir associação'
}

function canRequest(item: DirectorCompanyCatalogItem) {
  return item.available_action === 'request_association' && Boolean(item.target_course_id)
}

function annualStatusLabel(item?: DirectorCompanyCatalogItem | null) {
  return item?.annual_status === 'active' ? 'Ativa no ano letivo ativo' : 'Inativa no ano letivo ativo'
}

function activationStatusLabel(value?: string | null) {
  if (value === 'active') return 'Ativa'
  if (value === 'onboarding_required') return 'Por completar'
  return value || '—'
}

function contactSummary(item?: DirectorCompanyCatalogItem | null) {
  if (!item) return '—'
  return item.contact_email || item.company_email || item.contact_mobile || item.phone || '—'
}

async function loadSupportData() {
  if (!auth.state.accessToken) return
  try {
    const context = await fetchPlatformContext(auth.state.accessToken)
    activeYearCode.value = context.active_school_year?.code || ''
    courses.value = await fetchDirectorCourses(auth.state.accessToken, activeYearCode.value || undefined)
    if (courses.value.length === 1) {
      filters.course_id = Number(courses.value[0].id)
    }
  } catch {
    activeYearCode.value = ''
    courses.value = []
  }
}

async function load() {
  if (!auth.state.accessToken) return
  loading.value = true
  error.value = ''
  try {
    const response = await fetchDirectorCompanyCatalog(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      name: filters.name,
      nif: filters.nif,
      course_id: normalizedFilter(filters.course_id),
      authorized_course_id: normalizedFilter(filters.authorized_course_id),
      operational_state: normalizedStringFilter(filters.operational_state),
      association_state: normalizedStringFilter(filters.association_state)
    })
    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o catálogo de empresas.')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.name = ''
  filters.nif = ''
  filters.course_id = courses.value.length === 1 ? Number(courses.value[0].id) : ALL
  filters.authorized_course_id = ALL
  filters.operational_state = ALL
  filters.association_state = ALL
  page.value = 1
  void load()
}

function openRequest(item: DirectorCompanyCatalogItem) {
  if (!canRequest(item)) return
  selectedCompany.value = item
  associationNote.value = ''
  confirmOpen.value = true
}

async function submitAssociationRequest() {
  if (!auth.state.accessToken || !selectedCompany.value?.target_course_id || submitting.value) return
  submitting.value = true
  error.value = ''
  success.value = ''
  try {
    const result = await requestDirectorCompanyCourseAssociation(auth.state.accessToken, selectedCompany.value.uuid, {
      course_id: selectedCompany.value.target_course_id,
      note: associationNote.value.trim() || undefined
    })
    success.value = result.status === 'already_pending'
      ? 'Já existia um pedido pendente para esta empresa.'
      : 'Pedido criado. Aguarda aprovação do Super Diretor.'
    confirmOpen.value = false
    selectedCompany.value = null
    associationNote.value = ''
    await load()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível pedir associação.')
  } finally {
    submitting.value = false
  }
}

function openDetail(item: DirectorCompanyCatalogItem) {
  detailCompany.value = item
  detailOpen.value = true
}

watch(
  () => ({ ...filters, pageSize: pageSize.value }),
  () => {
    page.value = 1
    void load()
  },
  { deep: true }
)

watch(page, () => {
  void load()
})

onMounted(async () => {
  await loadSupportData()
  await load()
})
</script>

<template>
  <UDashboardPanel id="director-company-catalog">
    <template #header>
      <UDashboardNavbar title="Catálogo de empresas" />
    </template>

    <template #body>
      <div class="space-y-4">
        <UPageCard
          title="Catálogo de empresas"
          description="Empresas já registadas no agrupamento para consulta e pedido de associação ao meu curso."
          icon="i-lucide-book-open"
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

              <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
              <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

              <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                <UFormField label="Nome">
                  <UInput v-model="filters.name" icon="i-lucide-search" placeholder="Pesquisar empresa" />
                </UFormField>
                <UFormField label="NIF">
                  <UInput v-model="filters.nif" icon="i-lucide-hash" maxlength="9" placeholder="123456789" />
                </UFormField>
                <UFormField label="Pedir para">
                  <USelect v-model="filters.course_id" :items="courseOptions" />
                </UFormField>
                <UFormField label="Curso autorizado">
                  <USelect v-model="filters.authorized_course_id" :items="authorizedCourseOptions" />
                </UFormField>
                <UFormField label="Estado">
                  <USelect v-model="filters.operational_state" :items="operationalOptions" />
                </UFormField>
                <UFormField label="Estado para o meu curso">
                  <USelect v-model="filters.association_state" :items="associationOptions" />
                </UFormField>
                <UFormField label="Linhas por página">
                  <USelect v-model="pageSize" :items="pageSizeOptions" />
                </UFormField>
              </div>

              <div class="flex justify-end">
                <UButton label="Limpar filtros" color="neutral" variant="outline" icon="i-lucide-rotate-ccw" @click="resetFilters" />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[960px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[26%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
                      <th class="w-[11%] px-4 py-3 text-left font-medium text-toned">NIF</th>
                      <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Localidade</th>
                      <th class="w-[24%] px-4 py-3 text-left font-medium text-toned">Cursos autorizados</th>
                      <th class="w-[14%] px-4 py-3 text-left font-medium text-toned">Estado</th>
                      <th class="w-[180px] px-4 py-3 text-left font-medium text-toned">Ação</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">A carregar catálogo...</td>
                    </tr>
                    <tr v-else-if="items.length === 0">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">Não existem empresas para apresentar.</td>
                    </tr>
                    <tr v-for="item in items" :key="item.uuid">
                      <td class="min-w-0 px-4 py-3">
                        <strong class="text-highlighted"><TableText :value="item.name" /></strong>
                      </td>
                      <td class="px-4 py-3 text-toned">{{ item.nif || '—' }}</td>
                      <td class="px-4 py-3 text-toned"><TableText :value="item.locality || '—'" /></td>
                      <td class="px-4 py-3 text-toned">
                        <div class="flex flex-wrap gap-1">
                          <UBadge
                            v-for="course in item.authorized_courses"
                            :key="course.id"
                            color="neutral"
                            variant="subtle"
                          >
                            {{ course.code || course.name }}
                          </UBadge>
                          <span v-if="!item.authorized_courses.length">—</span>
                        </div>
                      </td>
                      <td class="px-4 py-3">
                        <UBadge :color="stateColor(item)" variant="subtle">{{ stateLabel(item) }}</UBadge>
                      </td>
                      <td class="px-4 py-3">
                        <div class="flex flex-wrap gap-2">
                          <TableActionButton label="Ver detalhes" icon="i-lucide-eye" @click="openDetail(item)" />
                          <TableActionButton
                            :label="actionLabel(item)"
                            icon="i-lucide-send"
                            :color="canRequest(item) ? 'primary' : 'neutral'"
                            :disabled="!canRequest(item)"
                            @click="openRequest(item)"
                          />
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">{{ total }} empresa(s) encontrada(s).</p>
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

        <UModal
          v-model:open="detailOpen"
          title="Detalhes da empresa"
          description="Informação de consulta do registo da empresa no agrupamento."
        >
          <template #body>
            <div v-if="detailCompany" class="max-h-[75dvh] space-y-5 overflow-y-auto">
              <div class="space-y-1">
                <h3 class="text-base font-semibold text-highlighted">{{ detailCompany.name }}</h3>
                <p class="text-sm text-toned">NIF {{ detailCompany.nif || '—' }}</p>
              </div>

              <div class="grid gap-4 md:grid-cols-2">
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Nome legal</p>
                  <p class="text-sm text-highlighted">{{ detailCompany.legal_name || detailCompany.name || '—' }}</p>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Nome comercial</p>
                  <p class="text-sm text-highlighted">{{ detailCompany.trade_name || '—' }}</p>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Morada</p>
                  <p class="text-sm text-highlighted">{{ detailCompany.address_line || '—' }}</p>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Localidade</p>
                  <p class="text-sm text-highlighted">
                    {{ [detailCompany.postal_code, detailCompany.city || detailCompany.locality].filter(Boolean).join(' ') || '—' }}
                  </p>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Correio eletrónico geral</p>
                  <p class="text-sm text-highlighted">{{ detailCompany.company_email || '—' }}</p>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Telefone</p>
                  <p class="text-sm text-highlighted">{{ detailCompany.phone || '—' }}</p>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Site</p>
                  <p class="text-sm text-highlighted">{{ detailCompany.website || '—' }}</p>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Contacto</p>
                  <p class="text-sm text-highlighted">{{ detailCompany.contact_name || contactSummary(detailCompany) }}</p>
                  <p v-if="detailCompany.contact_name" class="text-xs text-toned">{{ contactSummary(detailCompany) }}</p>
                </div>
              </div>

              <div class="grid gap-4 border-t border-default pt-4 md:grid-cols-3">
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Conta</p>
                  <UBadge color="neutral" variant="subtle">{{ companyStatusLabel(detailCompany.account_status) }}</UBadge>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Estado operacional</p>
                  <UBadge :color="detailCompany.activation_status === 'active' ? 'success' : 'error'" variant="subtle">
                    {{ activationStatusLabel(detailCompany.activation_status) }}
                  </UBadge>
                </div>
                <div class="space-y-1">
                  <p class="text-xs font-medium uppercase text-muted">Ano letivo</p>
                  <UBadge :color="detailCompany.annual_status === 'active' ? 'success' : 'error'" variant="subtle">
                    {{ annualStatusLabel(detailCompany) }}
                  </UBadge>
                </div>
              </div>

              <div class="space-y-2 border-t border-default pt-4">
                <p class="text-xs font-medium uppercase text-muted">Cursos autorizados</p>
                <div class="flex flex-wrap gap-2">
                  <UBadge
                    v-for="course in detailCompany.authorized_courses"
                    :key="course.id"
                    color="neutral"
                    variant="subtle"
                  >
                    {{ course.code ? `${course.name} (${course.code})` : course.name }}
                  </UBadge>
                  <span v-if="!detailCompany.authorized_courses.length" class="text-sm text-toned">—</span>
                </div>
              </div>
            </div>
          </template>
          <template #footer>
            <div class="flex w-full justify-end gap-2">
              <UButton label="Fechar" color="neutral" variant="outline" @click="detailOpen = false" />
              <UButton
                v-if="detailCompany && canRequest(detailCompany)"
                label="Pedir associação"
                icon="i-lucide-send"
                @click="detailOpen = false; openRequest(detailCompany)"
              />
            </div>
          </template>
        </UModal>

        <UModal
          v-model:open="confirmOpen"
          title="Pedir associação ao meu curso"
          description="O pedido será enviado para aprovação do Super Diretor."
        >
          <template #body>
            <div class="space-y-4">
              <p class="text-sm text-toned">
                Empresa: <span class="font-medium text-highlighted">{{ selectedCompany?.name }}</span>
              </p>
              <UFormField label="Observação">
                <UTextarea v-model="associationNote" placeholder="Motivo ou contexto do pedido" :rows="4" />
              </UFormField>
            </div>
          </template>
          <template #footer>
            <div class="flex w-full justify-end gap-2">
              <UButton label="Cancelar" color="neutral" variant="outline" :disabled="submitting" @click="confirmOpen = false" />
              <UButton label="Enviar pedido" icon="i-lucide-send" :loading="submitting" @click="submitAssociationRequest" />
            </div>
          </template>
        </UModal>
      </div>
    </template>
  </UDashboardPanel>
</template>
