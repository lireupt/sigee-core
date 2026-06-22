<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useAuthStore } from '../../stores/auth'
import {
  auditActorLabel,
  fetchAuditEvents,
  fetchPlatformContext,
  fetchSchoolYears,
  formatPlatformDateTime,
  summarizePlatformAdminError,
  type DomainEventItem,
  type SchoolYear
} from '../../utils/platformAdmin'

const auth = useAuthStore()
const ACTIVE_YEAR_VALUE = '__active_year__'

const loading = ref(false)
const error = ref('')
const items = ref<DomainEventItem[]>([])
const schoolYears = ref<SchoolYear[]>([])
const activeYearCode = ref('')

const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
  school_year: ACTIVE_YEAR_VALUE,
  event_type: '',
  actor: '',
  entity_type: '',
  course: '',
  date_from: '',
  date_to: '',
  search: ''
})

const yearOptions = computed(() => {
  const options = [{ label: 'Ano ativo', value: ACTIVE_YEAR_VALUE }]

  schoolYears.value.forEach((item) => {
    options.push({ label: item.code, value: item.code })
  })

  return options
})

const showingHistoricalYear = computed(() => {
  return filters.school_year !== ACTIVE_YEAR_VALUE
    && Boolean(filters.school_year && activeYearCode.value && filters.school_year !== activeYearCode.value)
})

async function loadSupportData() {
  if (!auth.state.accessToken) return

  try {
    const [context, years] = await Promise.all([
      fetchPlatformContext(auth.state.accessToken),
      fetchSchoolYears(auth.state.accessToken)
    ])

    activeYearCode.value = context.active_school_year?.code || ''
    schoolYears.value = years
  } catch {
    // A página continua funcional mesmo sem estes apoios.
  }
}

async function loadAudit() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    const response = await fetchAuditEvents(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      ordering: '-occurred_at',
      school_year: filters.school_year !== ACTIVE_YEAR_VALUE ? filters.school_year : undefined,
      event_type: filters.event_type || undefined,
      actor: filters.actor || undefined,
      entity_type: filters.entity_type || undefined,
      course: filters.course || undefined,
      date_from: filters.date_from || undefined,
      date_to: filters.date_to || undefined,
      search: filters.search || undefined
    })

    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível carregar a auditoria.')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.school_year = ACTIVE_YEAR_VALUE
  filters.event_type = ''
  filters.actor = ''
  filters.entity_type = ''
  filters.course = ''
  filters.date_from = ''
  filters.date_to = ''
  filters.search = ''
  page.value = 1
}

watch(
  () => [
    page.value,
    pageSize.value,
    filters.school_year,
    filters.event_type,
    filters.actor,
    filters.entity_type,
    filters.course,
    filters.date_from,
    filters.date_to,
    filters.search
  ],
  async () => {
    await loadAudit()
  }
)

onMounted(async () => {
  await loadSupportData()
  await loadAudit()
})
</script>

<template>
  <UDashboardPanel id="admin-audit">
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
          title="Auditoria"
          description="Eventos de domínio e histórico da plataforma."
          icon="i-lucide-history"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert
                v-if="showingHistoricalYear"
                color="warning"
                variant="soft"
                icon="i-lucide-triangle-alert"
                :title="`A visualizar o ano letivo ${filters.school_year} em modo histórico.`"
              />

              <UAlert
                v-if="error"
                color="error"
                variant="soft"
                icon="i-lucide-circle-alert"
                :title="error"
              />

              <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                <UFormField label="Pesquisa geral">
                  <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Pesquisar eventos" />
                </UFormField>

                <UFormField label="Ano letivo">
                  <USelect v-model="filters.school_year" :items="yearOptions" />
                </UFormField>

                <UFormField label="Evento">
                  <UInput v-model="filters.event_type" placeholder="event_type" />
                </UFormField>

                <UFormField label="Ator">
                  <UInput v-model="filters.actor" placeholder="Nome ou email" />
                </UFormField>

                <UFormField label="Entidade">
                  <UInput v-model="filters.entity_type" placeholder="entity_type" />
                </UFormField>

                <UFormField label="Curso">
                  <UInput v-model="filters.course" placeholder="ID, código ou nome" />
                </UFormField>

                <UFormField label="Data inicial">
                  <UInput v-model="filters.date_from" type="date" />
                </UFormField>

                <UFormField label="Data final">
                  <UInput v-model="filters.date_to" type="date" />
                </UFormField>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3">
                <div class="flex items-center gap-3">
                  <UFormField label="Linhas por página">
                    <USelect
                      v-model="pageSize"
                      :items="[
                        { label: '20', value: 20 },
                        { label: '50', value: 50 },
                        { label: '100', value: 100 }
                      ]"
                    />
                  </UFormField>
                </div>

                <UButton
                  label="Limpar filtros"
                  color="neutral"
                  variant="outline"
                  icon="i-lucide-rotate-ccw"
                  @click="resetFilters"
                />
              </div>

              <div class="w-full overflow-x-auto rounded-xl border border-default">
                <table class="w-full min-w-[640px] table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="px-4 py-3 text-left font-medium text-toned">Data/Hora</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Evento</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Ator</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Ano letivo</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Curso</th>
                      <th class="px-4 py-3 text-left font-medium text-toned">Entidade</th>
                    </tr>
                  </thead>

                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        A carregar eventos...
                      </td>
                    </tr>

                    <tr v-else-if="items.length === 0">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">
                        Não existem eventos de auditoria para apresentar.
                      </td>
                    </tr>

                    <tr v-for="(item, index) in items" :key="item.id ?? `${item.occurred_at}-${index}`">
                      <td class="px-4 py-3 text-toned">
                        {{ formatPlatformDateTime(item.occurred_at) }}
                      </td>
                      <td class="px-4 py-3 font-medium text-highlighted">
                        {{ item.event_type || '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ auditActorLabel(item) }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.scope_school_year_label || '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.scope_course_label || '—' }}
                      </td>
                      <td class="px-4 py-3 text-toned">
                        {{ item.entity_type || '—' }} / {{ item.entity_id || '—' }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
                <p class="text-sm text-toned">
                  {{ total }} evento(s) encontrado(s).
                </p>

                <UPagination
                  :page="page"
                  :items-per-page="pageSize"
                  :total="total"
                  @update:page="page = $event"
                />
              </div>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>
</template>
