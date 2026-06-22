<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import {
  approveCompanyAssociationRequest,
  fetchPendingCompanyAssociationRequests,
  rejectCompanyAssociationRequest,
  summarizeSuperDirectorError,
  type CompanyAssociationRequest
} from '../../utils/superDirector'

const auth = useAuthStore()

const loading = ref(false)
const error = ref('')
const success = ref('')
const items = ref<CompanyAssociationRequest[]>([])
const statusFilter = ref<'pending' | 'approved' | 'rejected'>('pending')
const rejectingId = ref<number | null>(null)
const rejectReason = ref('')
const processing = ref<number | null>(null)
const rejectOpen = computed({
  get: () => rejectingId.value !== null,
  set: (value: boolean) => {
    if (!value) {
      rejectingId.value = null
    }
  }
})

const statusOptions = [
  { label: 'Pendentes', value: 'pending' },
  { label: 'Aprovados', value: 'approved' },
  { label: 'Rejeitados', value: 'rejected' }
]

const filteredCount = computed(() => items.value.length)
const emptyTitle = computed(() =>
  statusFilter.value === 'pending'
    ? 'Não existem pedidos de associação pendentes.'
    : 'Não existem pedidos a apresentar.'
)

async function load() {
  if (!auth.state.accessToken) return
  loading.value = true
  error.value = ''
  try {
    const result = await fetchPendingCompanyAssociationRequests(auth.state.accessToken, {
      status: statusFilter.value
    })
    items.value = result.results
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar os pedidos.')
    items.value = []
  } finally {
    loading.value = false
  }
}

async function approve(item: CompanyAssociationRequest) {
  if (!auth.state.accessToken) return
  processing.value = item.id
  error.value = ''
  success.value = ''
  try {
    await approveCompanyAssociationRequest(auth.state.accessToken, item.id)
    success.value = `Pedido #${item.id} aprovado. Empresa ativada para o curso ${item.course.name}.`
    await load()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível aprovar o pedido.')
  } finally {
    processing.value = null
  }
}

function openReject(itemId: number) {
  rejectingId.value = itemId
  rejectReason.value = ''
}

async function confirmReject() {
  if (!auth.state.accessToken || rejectingId.value === null) return
  const id = rejectingId.value
  processing.value = id
  error.value = ''
  success.value = ''
  try {
    await rejectCompanyAssociationRequest(auth.state.accessToken, id, rejectReason.value || undefined)
    success.value = `Pedido #${id} rejeitado.`
    rejectingId.value = null
    rejectReason.value = ''
    await load()
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível rejeitar o pedido.')
  } finally {
    processing.value = null
  }
}

onMounted(load)
</script>

<template>
  <UDashboardPanel id="super-director-company-association-requests">
    <template #header>
      <UDashboardNavbar title="Pedidos de associação de empresas">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Pedidos de associação de empresas a cursos"
          description="Empresas criadas/pedidas por Diretores que aguardam ativação ou associação ao curso solicitado."
          icon="i-lucide-network"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
              <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

              <div class="flex flex-wrap items-center gap-3">
                <UFormField label="Estado">
                  <USelect v-model="statusFilter" :items="statusOptions" @update:model-value="load" />
                </UFormField>
                <p class="ml-auto text-sm text-toned">{{ filteredCount }} pedido(s).</p>
              </div>

              <div class="w-full overflow-x-auto rounded-lg border border-default">
                <table class="min-w-[980px] w-full table-fixed divide-y divide-default text-sm">
                  <thead class="bg-elevated/50">
                    <tr>
                      <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">NIF</th>
                      <th class="w-[20%] px-4 py-3 text-left font-medium text-toned">Curso</th>
                      <th class="w-[12%] px-4 py-3 text-left font-medium text-toned">Ano letivo</th>
                      <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Pedido por</th>
                      <th class="w-[12%] px-4 py-3 text-right font-medium text-toned">Ação</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-default">
                    <tr v-if="loading">
                      <td colspan="6" class="px-4 py-6 text-center text-toned">A carregar...</td>
                    </tr>
                    <tr v-else-if="!items.length">
                      <td colspan="6" class="px-6 py-10 text-center">
                        <div class="mx-auto max-w-lg space-y-2">
                          <p class="font-medium text-highlighted">{{ emptyTitle }}</p>
                          <p class="text-sm text-toned">
                            Quando um Diretor de Curso solicitar associação de uma empresa ao seu curso, o pedido aparecerá aqui.
                          </p>
                        </div>
                      </td>
                    </tr>
                    <tr v-for="item in items" :key="item.id">
                      <td class="px-4 py-3 align-middle">
                        <p class="font-medium text-highlighted">
                          <TableText :value="item.company.legal_name" />
                        </p>
                        <p class="text-xs text-toned">Estado: {{ item.company.status }}</p>
                      </td>
                      <td class="px-4 py-3 align-middle text-toned">{{ item.company.nif }}</td>
                      <td class="px-4 py-3 align-middle text-toned">
                        <TableText :value="item.course.name" />
                      </td>
                      <td class="px-4 py-3 align-middle text-toned">{{ item.school_year.code }}</td>
                      <td class="px-4 py-3 align-middle text-toned">
                        <TableText :value="item.requested_by?.name || item.requested_by?.email || '—'" />
                      </td>
                      <td class="px-4 py-3 align-middle whitespace-nowrap text-right">
                        <div v-if="item.status === 'pending'" class="flex justify-end gap-2">
                          <TableActionButton
                            label="Aprovar"
                            size="xs"
                            icon="i-lucide-check"
                            :loading="processing === item.id"
                            @click="approve(item)"
                          />
                          <TableActionButton
                            label="Rejeitar"
                            size="xs"
                            color="neutral"
                            variant="outline"
                            icon="i-lucide-x"
                            :disabled="processing === item.id"
                            @click="openReject(item.id)"
                          />
                        </div>
                        <p v-else-if="item.status === 'approved'" class="text-xs text-success">Aprovado em {{ item.reviewed_at }}</p>
                        <p v-else class="text-xs text-error">
                          Rejeitado{{ item.rejection_reason ? `: ${item.rejection_reason}` : '' }}
                        </p>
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

  <UModal v-model:open="rejectOpen" title="Rejeitar pedido" description="Indique opcionalmente o motivo. O Diretor que pediu será notificado.">
    <template #body>
      <div class="space-y-3">
        <UFormField label="Motivo (opcional)">
          <UTextarea v-model="rejectReason" :rows="3" />
        </UFormField>
        <div class="flex justify-end gap-2">
          <UButton label="Cancelar" color="neutral" variant="subtle" @click="rejectOpen = false" />
          <UButton label="Rejeitar" color="error" :loading="processing === rejectingId" @click="confirmReject" />
        </div>
      </div>
    </template>
  </UModal>
</template>
