<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../../../stores/auth'
import {
  fetchDirectorAssignmentOverview,
  summarizeSuperDirectorError,
  type DirectorAssignmentOverview,
  type DirectorAssignmentOverviewItem
} from '../../../utils/director'

const auth = useAuthStore()

const loading = ref(false)
const error = ref('')
const overview = ref<DirectorAssignmentOverview>({
  ready_to_complete: [],
  missing_logs: [],
  pending_exceptions: [],
  missing_documents: [],
  pending_evaluation: [],
  recently_completed: []
})

const sections = computed(() => [
  {
    key: 'ready_to_complete',
    title: 'Prontas a concluir',
    description: 'Estágios em curso sem bloqueios na checklist de conclusão.',
    icon: 'i-lucide-badge-check',
    items: overview.value.ready_to_complete
  },
  {
    key: 'missing_logs',
    title: 'Sumários em falta',
    description: 'Estágios em curso com sumários ou dias esperados por resolver. Pode acumular com outras pendências.',
    icon: 'i-lucide-file-warning',
    items: overview.value.missing_logs
  },
  {
    key: 'pending_exceptions',
    title: 'Justificações pendentes',
    description: 'Estágios em curso com exceções ainda por decidir. Pode acumular com outras pendências.',
    icon: 'i-lucide-triangle-alert',
    items: overview.value.pending_exceptions
  },
  {
    key: 'missing_documents',
    title: 'Documentos obrigatórios',
    description: 'Estágios em curso com documentos obrigatórios em falta ou não validados. Pode acumular com outras pendências.',
    icon: 'i-lucide-folder-clock',
    items: overview.value.missing_documents
  },
  {
    key: 'pending_evaluation',
    title: 'Avaliação final pendente',
    description: 'Estágios em curso já encerrados sem avaliação final finalizada.',
    icon: 'i-lucide-clipboard-check',
    items: overview.value.pending_evaluation
  },
  {
    key: 'recently_completed',
    title: 'Concluídas recentemente',
    description: 'Últimos estágios em estado final formal.',
    icon: 'i-lucide-history',
    items: overview.value.recently_completed
  }
])
const totalItems = computed(() => sections.value.reduce((sum, section) => sum + section.items.length, 0))

async function loadOverview() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''

  try {
    overview.value = await fetchDirectorAssignmentOverview(auth.state.accessToken)
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar a visão geral dos estágios.')
  } finally {
    loading.value = false
  }
}

function studentLabel(item: DirectorAssignmentOverviewItem) {
  return item.student_name || item.student_email || 'Aluno'
}

function assignmentLink(item: DirectorAssignmentOverviewItem) {
  return `/director/assignments/${encodeURIComponent(String(item.id))}`
}

onMounted(async () => {
  await loadOverview()
})
</script>

<template>
  <div class="space-y-6">
    <div class="flex justify-end">
      <UButton
        label="Atualizar"
        color="neutral"
        variant="outline"
        icon="i-lucide-rotate-ccw"
        :loading="loading"
        @click="loadOverview"
      />
    </div>

    <UPageCard
      title="Pendentes de fecho"
      description="Resumo dos estágios em acompanhamento e das tarefas pendentes."
      icon="i-lucide-layout-list"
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
            v-else-if="!loading && totalItems === 0"
            color="success"
            variant="soft"
            icon="i-lucide-circle-check"
            title="Não existem pendências relevantes neste momento."
          />
          <UAlert
            v-else-if="!loading"
            color="info"
            variant="soft"
            icon="i-lucide-info"
            title="As secções podem sobrepor-se quando o mesmo estágio tem mais do que uma pendência."
          />

          <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-sm text-toned">
            A carregar visão geral dos estágios...
          </div>

          <div v-else class="grid gap-4 xl:grid-cols-2">
            <section
              v-for="section in sections"
              :key="section.key"
              class="rounded-lg border border-default p-4"
            >
              <div class="space-y-3">
                <div class="flex items-start gap-3">
                  <UIcon :name="section.icon" class="mt-0.5 size-5 shrink-0 text-primary" />
                  <div class="min-w-0">
                    <h2 class="text-base font-semibold text-highlighted">
                      {{ section.title }}
                    </h2>
                    <p class="text-sm text-toned">
                      {{ section.description }}
                    </p>
                  </div>
                </div>

                <p class="text-sm text-toned">
                  {{ section.items.length }} estágio(ões)
                </p>

                <div v-if="section.items.length === 0" class="rounded-lg border border-dashed border-default px-3 py-4 text-sm text-toned">
                  Sem estágios nesta categoria.
                </div>

                <div v-else class="divide-y divide-default rounded-lg border border-default">
                  <div
                    v-for="item in section.items"
                    :key="item.id"
                    class="flex flex-wrap items-center justify-between gap-3 px-3 py-3"
                  >
                    <div class="min-w-0">
                      <p class="font-medium text-highlighted">
                        {{ studentLabel(item) }}
                      </p>
                      <p class="text-sm text-toned">
                        {{ item.company || 'Empresa' }}
                      </p>
                      <p v-if="item.internship_title" class="text-xs text-muted">
                        {{ item.internship_title }}
                      </p>
                    </div>

                    <UButton
                      label="Abrir"
                      size="sm"
                      color="neutral"
                      variant="outline"
                      :to="assignmentLink(item)"
                    />
                  </div>
                </div>
              </div>
            </section>
          </div>
        </div>
      </template>
    </UPageCard>
  </div>
</template>
