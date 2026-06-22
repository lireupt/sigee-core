<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import {
  companyProposalStatusLabel,
  planningStatusColor,
  planningStatusLabel
} from '../../utils/companyArea'
import {
  fetchTutorProposalDetail,
  submitTutorProposal,
  type TutorProposal
} from '../../utils/tutorArea'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { withLoading } = useLoading()

const loading = ref(true)
const actionLoading = ref(false)
const error = ref('')
const success = ref('')
const proposal = ref<TutorProposal | null>(null)

const proposalId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const isDraft = computed(() => String(proposal.value?.status || '').toLowerCase() === 'draft')
const canEdit = computed(() => proposal.value?.can_edit === true)
const canSubmit = computed(() => proposal.value?.can_submit === true)
const createdByOther = computed(() => proposal.value ? proposal.value.created_by_me !== true : false)
const permissionMessage = computed(() => {
  if (!proposal.value) return ''
  if (canEdit.value || canSubmit.value) return ''
  if (!isDraft.value) return 'Esta proposta já foi submetida e não pode ser editada.'
  if (createdByOther.value) return 'Esta proposta foi criada por outro utilizador. Pode consultar, mas não editar nem submeter.'
  return 'Não tem permissão para editar esta proposta.'
})

function formatHoursFromMinutes(value?: number | null, options: { includeMinutesSecondary?: boolean } = {}) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
  const totalMinutes = Number(value)
  const hours = totalMinutes / 60
  const roundedHours = Number.isInteger(hours) ? String(hours) : hours.toFixed(2).replace(/\.00$/, '')
  if (options.includeMinutesSecondary && totalMinutes % 60 !== 0) {
    return `${roundedHours} horas (${totalMinutes} min)`
  }
  return `${roundedHours} horas`
}

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString('pt-PT')
}

function weekdayLabel(value?: string | null) {
  const labels: Record<string, string> = {
    mon: 'Seg',
    tue: 'Ter',
    wed: 'Qua',
    thu: 'Qui',
    fri: 'Sex',
    sat: 'Sáb',
    sun: 'Dom'
  }
  return labels[String(value || '').trim().toLowerCase()] || value || '—'
}

const suggestedDaysLabel = computed(() => {
  const days = (proposal.value?.suggested_days || []).filter(day => day.is_active)
  return days.length ? days.map(day => weekdayLabel(day.weekday)).join(', ') : '—'
})

const finalDaysLabel = computed(() => {
  const days = (proposal.value?.final_days || []).filter(day => day.is_active)
  return days.length ? days.map(day => weekdayLabel(day.weekday)).join(', ') : '—'
})

const proposalStatusMessage = computed(() => {
  const normalized = String(proposal.value?.status || '').trim().toLowerCase()
  if (normalized === 'draft') return 'A proposta ainda está em rascunho. Reveja os dados e submeta quando estiver pronta para análise da direção de curso.'
  if (normalized === 'submitted') return 'A proposta está em análise pela direção de curso. Aguarde a validação e o fecho do planeamento final.'
  if (normalized === 'approved') return 'A proposta foi aprovada. O passo seguinte é fechar o planeamento final e aguardar a colocação de um aluno.'
  if (normalized === 'active') return 'Já existe um aluno atribuído e a proposta entrou em fase de acompanhamento.'
  if (normalized === 'completed') return 'O estágio associado a esta proposta já foi concluído.'
  if (normalized === 'rejected') return 'A proposta foi devolvida pela direção de curso. Reveja o motivo indicado antes de voltar a submetê-la.'
  return 'Consulte o estado da proposta e acompanhe os próximos passos da plataforma.'
})

const planningStatusMessage = computed(() => {
  const normalized = String(proposal.value?.planning_readiness?.status || '').trim().toLowerCase()
  if (normalized === 'validated') return 'Planeamento final fechado. Aguarde agora que a escola avance com a colocação de um aluno.'
  if (normalized === 'ready_for_daily_log') return 'Planeamento final fechado e estágio aceite. A proposta já está em fase de acompanhamento.'
  return 'O planeamento final ainda precisa de ser fechado pela direção de curso antes de a proposta avançar.'
})

async function loadProposal() {
  if (!auth.state.accessToken || !proposalId.value) return
  loading.value = true
  error.value = ''
  try {
    proposal.value = await fetchTutorProposalDetail(auth.state.accessToken, proposalId.value)
  } catch (caught) {
    proposal.value = null
    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar a proposta.')
  } finally {
    loading.value = false
  }
}

async function submitProposal() {
  if (!auth.state.accessToken || !proposal.value?.id || actionLoading.value) return
  actionLoading.value = true
  error.value = ''
  success.value = ''
  try {
    await withLoading('A submeter proposta...', async () => {
      proposal.value = await submitTutorProposal(auth.state.accessToken, proposal.value!.id)
      success.value = 'Proposta submetida para revisão da direção de curso.'
    })
  } catch (caught) {
    error.value = extractApiErrorMessage(caught, 'Não foi possível submeter a proposta.')
  } finally {
    actionLoading.value = false
  }
}

onMounted(async () => {
  await loadProposal()
})
</script>

<template>
  <UDashboardPanel id="tutor-internship-detail">
    <template #header>
      <UDashboardNavbar title="Área do tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="min-w-0 space-y-1">
            <h1 class="truncate text-2xl font-semibold text-highlighted">
              {{ proposal?.title || 'Detalhe da proposta' }}
            </h1>
            <p class="text-sm text-toned">
              Consulta da proposta criada em nome da empresa.
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <UButton label="Voltar" color="neutral" variant="outline" icon="i-lucide-arrow-left" @click="router.push('/tutor/internships')" />
            <UButton v-if="proposal && canEdit" label="Editar rascunho" color="neutral" variant="outline" icon="i-lucide-pencil" @click="router.push(`/tutor/internships/${proposal.id}/edit`)" />
            <UButton v-if="proposal && canSubmit" label="Submeter proposta" icon="i-lucide-send" :loading="actionLoading" @click="submitProposal" />
          </div>
        </div>

        <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
        <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-sm text-toned">
          A carregar proposta...
        </div>

        <template v-else-if="proposal">
          <section class="rounded-xl border border-default bg-elevated/30 p-5">
            <div class="flex flex-wrap items-start justify-between gap-4">
              <div class="min-w-0">
                <div class="mb-2 flex flex-wrap items-center gap-2">
                  <UBadge color="neutral" variant="subtle">
                    {{ companyProposalStatusLabel(proposal.status) }}
                  </UBadge>
                  <UBadge :color="planningStatusColor(proposal.planning_readiness?.status)" variant="subtle">
                    {{ planningStatusLabel(proposal.planning_readiness?.status) }}
                  </UBadge>
                  <UBadge v-if="createdByOther" color="neutral" variant="subtle">
                    Criada por outro utilizador
                  </UBadge>
                </div>
                <h2 class="text-xl font-semibold text-highlighted">{{ proposal.title || 'Proposta sem título' }}</h2>
                <p class="mt-1 text-sm text-toned">{{ proposal.company_name || 'Empresa' }} · {{ proposal.course_name || 'Curso não indicado' }} · {{ proposal.location || 'Local não indicado' }}</p>
              </div>
              <div class="text-sm text-toned sm:text-right">
                <p>Criada por {{ proposal.created_by_name || '—' }}</p>
                <p>Atualizada em {{ formatDate(proposal.updated_at) }}</p>
              </div>
            </div>

            <div class="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div class="rounded-lg border border-default bg-default/50 p-4">
                <div class="flex items-center gap-2 text-primary">
                  <UIcon name="i-lucide-users" class="size-5 shrink-0" />
                  <p class="text-xs font-medium uppercase">Vagas totais</p>
                </div>
                <p class="mt-1 text-2xl font-semibold text-highlighted">{{ proposal.total_vagas ?? proposal.slots ?? '—' }}</p>
              </div>
              <div class="rounded-lg border border-default bg-default/50 p-4">
                <div class="flex items-center gap-2 text-primary">
                  <UIcon name="i-lucide-user-plus" class="size-5 shrink-0" />
                  <p class="text-xs font-medium uppercase">Disponíveis</p>
                </div>
                <p class="mt-1 text-2xl font-semibold text-highlighted">{{ proposal.vagas_disponiveis ?? '—' }}</p>
              </div>
              <div class="rounded-lg border border-default bg-default/50 p-4">
                <div class="flex items-center gap-2 text-primary">
                  <UIcon name="i-lucide-clock-3" class="size-5 shrink-0" />
                  <p class="text-xs font-medium uppercase">Carga diária</p>
                </div>
                <p class="mt-1 text-2xl font-semibold text-highlighted">{{ formatHoursFromMinutes(proposal.final_total_minutes || proposal.suggested_total_minutes) }}</p>
              </div>
              <div class="rounded-lg border border-default bg-default/50 p-4">
                <div class="flex items-center gap-2 text-primary">
                  <UIcon name="i-lucide-badge-check" class="size-5 shrink-0" />
                  <p class="text-xs font-medium uppercase">Carga total</p>
                </div>
                <p class="mt-1 text-2xl font-semibold text-highlighted">{{ formatHoursFromMinutes(proposal.required_total_minutes) }}</p>
              </div>
            </div>
          </section>

          <UAlert
            v-if="createdByOther"
            color="neutral"
            variant="soft"
            icon="i-lucide-info"
            title="Proposta criada por outro utilizador"
            description="A proposta pertence à empresa, mas só o tutor que a criou ou a empresa podem editar este rascunho."
          />

          <UAlert
            v-if="permissionMessage"
            color="warning"
            variant="soft"
            icon="i-lucide-lock-keyhole"
            :title="permissionMessage"
          />

          <section class="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <div class="mb-4 flex items-center gap-2">
                <UIcon name="i-lucide-file-text" class="size-5 text-primary" />
                <h2 class="font-semibold text-highlighted">Conteúdo da proposta</h2>
              </div>
              <div class="grid gap-5 md:grid-cols-2">
                <div>
                  <p class="mb-1 text-sm font-medium text-highlighted">Descrição</p>
                  <p class="whitespace-pre-line text-sm text-toned">{{ proposal.description || 'Sem descrição.' }}</p>
                </div>
                <div>
                  <p class="mb-1 text-sm font-medium text-highlighted">Competências e requisitos</p>
                  <p class="whitespace-pre-line text-sm text-toned">{{ proposal.required_skills || 'Sem requisitos indicados.' }}</p>
                </div>
              </div>
              <div class="mt-5 border-t border-default pt-4">
                <p class="mb-1 text-sm font-medium text-highlighted">Notas de planeamento</p>
                <p class="whitespace-pre-line text-sm text-toned">{{ proposal.suggested_notes || 'Sem notas adicionais.' }}</p>
              </div>
            </div>

            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <div class="mb-4 flex items-center gap-2">
                <UIcon name="i-lucide-calendar-range" class="size-5 text-primary" />
                <h2 class="font-semibold text-highlighted">Estado</h2>
              </div>
              <div class="space-y-4 text-sm">
                <p class="text-toned">{{ proposalStatusMessage }}</p>
                <div class="rounded-lg border border-default bg-elevated/30 p-3">
                  <UBadge :color="planningStatusColor(proposal.planning_readiness?.status)" variant="subtle">
                    {{ planningStatusLabel(proposal.planning_readiness?.status) }}
                  </UBadge>
                  <p class="mt-3 text-toned">{{ planningStatusMessage }}</p>
                </div>
                <ul v-if="proposal.planning_readiness?.reasons?.length" class="list-disc space-y-1 pl-5 text-toned">
                  <li v-for="reason in proposal.planning_readiness.reasons" :key="reason">{{ reason }}</li>
                </ul>
              </div>
            </div>
          </section>

          <section class="grid gap-4 xl:grid-cols-2">
            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <div class="mb-4 flex items-center gap-2">
                <UIcon name="i-lucide-calendar-days" class="size-5 text-primary" />
                <h2 class="font-semibold text-highlighted">Planeamento proposto</h2>
              </div>
              <div class="grid gap-3 sm:grid-cols-2">
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Dias</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ suggestedDaysLabel }}</p>
                </div>
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Horário</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ proposal.suggested_time_start || '—' }} - {{ proposal.suggested_time_end || '—' }}</p>
                </div>
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Pausa</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ proposal.suggested_break_minutes ?? 0 }} min</p>
                </div>
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Carga diária</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ formatHoursFromMinutes(proposal.suggested_total_minutes, { includeMinutesSecondary: true }) }}</p>
                </div>
              </div>
            </div>

            <div class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
              <div class="mb-4 flex items-center gap-2">
                <UIcon name="i-lucide-check-check" class="size-5 text-primary" />
                <h2 class="font-semibold text-highlighted">Planeamento validado</h2>
              </div>
              <div class="grid gap-3 sm:grid-cols-2">
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Período</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ formatDate(proposal.final_start_date) }} a {{ formatDate(proposal.final_end_date) }}</p>
                </div>
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Dias</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ finalDaysLabel }}</p>
                </div>
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Horário</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ proposal.final_time_start || '—' }} - {{ proposal.final_time_end || '—' }}</p>
                </div>
                <div class="rounded-lg border border-default bg-default/40 p-3">
                  <p class="text-xs font-medium uppercase text-muted">Carga diária</p>
                  <p class="mt-1 text-sm font-medium text-highlighted">{{ formatHoursFromMinutes(proposal.final_total_minutes, { includeMinutesSecondary: true }) }}</p>
                </div>
              </div>
            </div>
          </section>
        </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
