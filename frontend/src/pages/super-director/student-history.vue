<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  enrollmentStatusLabel,
  fetchSuperDirectorStudentHistory,
  summarizeSuperDirectorError,
  type SuperDirectorStudentHistoryListItem
} from '../../utils/superDirector'

const auth = useAuthStore()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const items = ref<SuperDirectorStudentHistoryListItem[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
  search: ''
})

const pageSizeOptions = [
  { label: '20', value: 20 },
  { label: '50', value: 50 },
  { label: '100', value: 100 }
]

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

async function loadItems() {
  if (!auth.state.accessToken) return
  loading.value = true
  error.value = ''

  try {
    const response = await fetchSuperDirectorStudentHistory(auth.state.accessToken, {
      page: page.value,
      page_size: pageSize.value,
      search: filters.search || undefined
    })
    items.value = response.items
    total.value = response.count
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o histórico académico.')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.search = ''
  page.value = 1
}

function openDetail(id?: number | string) {
  if (!id) return
  void router.push(`/super-director/student-history/${id}`)
}

watch(
  () => [page.value, pageSize.value, filters.search],
  async () => {
    await loadItems()
  }
)

watch(
  () => filters.search,
  () => {
    page.value = 1
  }
)

onMounted(loadItems)
</script>

<template>
  <UDashboardPanel id="super-director-student-history">
    <template #header>
      <UDashboardNavbar title="Histórico Académico">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="w-full max-w-none space-y-4">
        <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />

        <div class="grid gap-3 md:grid-cols-[minmax(260px,1fr)_160px_auto]">
          <UFormField label="Pesquisar">
            <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome, processo, email ou NIF" />
          </UFormField>
          <UFormField label="Linhas por página">
            <USelect v-model="pageSize" class="w-full min-w-0" :items="pageSizeOptions" />
          </UFormField>
          <div class="flex items-end">
            <UButton label="Limpar filtros" color="neutral" variant="outline" icon="i-lucide-rotate-ccw" @click="resetFilters" />
          </div>
        </div>

        <div class="divide-y divide-default rounded-lg border border-default text-sm">
          <div class="hidden grid-cols-[minmax(180px,1.4fr)_120px_minmax(190px,1.2fr)_minmax(150px,1fr)_120px_110px_90px] gap-3 bg-elevated/50 px-3 py-3 font-medium text-toned lg:grid">
            <span>Aluno</span>
            <span>Processo</span>
            <span>Correio eletrónico</span>
            <span>Curso</span>
            <span>Ano letivo</span>
            <span>Estado</span>
            <span>Ação</span>
          </div>

          <div v-if="loading" class="px-3 py-8 text-center text-toned">
            A carregar histórico académico...
          </div>
          <div v-else-if="items.length === 0" class="px-3 py-8 text-center text-toned">
            Não existem alunos para apresentar.
          </div>

          <div
            v-for="item in items"
            v-else
            :key="item.id"
            class="grid gap-3 px-3 py-3 lg:grid-cols-[minmax(180px,1.4fr)_120px_minmax(190px,1.2fr)_minmax(150px,1fr)_120px_110px_90px] lg:items-center"
          >
            <div class="min-w-0">
              <p class="truncate font-medium text-highlighted" :title="item.name || 'Aluno'">{{ item.name || 'Aluno' }}</p>
              <p class="truncate text-xs text-toned lg:hidden" :title="item.email || ''">{{ item.email || '—' }}</p>
            </div>
            <p class="text-toned">
              <span class="text-xs font-medium text-toned lg:hidden">Processo: </span>{{ item.student_number || '—' }}
            </p>
            <p class="hidden truncate text-toned lg:block" :title="item.email || ''">{{ item.email || '—' }}</p>
            <p class="truncate text-toned" :title="item.latest_course || ''">
              <span class="text-xs font-medium text-toned lg:hidden">Curso: </span>{{ item.latest_course || '—' }}
            </p>
            <p class="text-toned">
              <span class="text-xs font-medium text-toned lg:hidden">Ano letivo: </span>{{ item.latest_school_year || '—' }}
            </p>
            <p class="text-toned">
              <span class="text-xs font-medium text-toned lg:hidden">Estado: </span>{{ enrollmentStatusLabel(item.latest_status) }}
            </p>
            <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openDetail(item.id)" />
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
          <p class="text-sm text-toned">{{ total }} aluno(s) encontrado(s).</p>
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
  </UDashboardPanel>
</template>
