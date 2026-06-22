<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import {
  downloadSuperDirectorStudentHistoryPdf,
  enrollmentStatusLabel,
  fetchSuperDirectorStudentHistoryDetail,
  formatSuperDirectorDateTime,
  summarizeSuperDirectorError,
  type SuperDirectorStudentHistoryDetail
} from '../../utils/superDirector'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const loading = ref(false)
const pdfLoading = ref(false)
const error = ref('')
const detail = ref<SuperDirectorStudentHistoryDetail | null>(null)

const studentId = computed(() => String((route.params as Record<string, string | undefined>).studentProfileId || ''))
const student = computed(() => detail.value?.student || null)

function transitionActionLabel(value?: string) {
  if (value === 'progress') return 'Transitou'
  if (value === 'retain') return 'Manteve ano'
  if (value === 'change_class') return 'Mudou de turma'
  if (value === 'complete') return 'Concluiu percurso'
  if (value === 'transfer_out') return 'Transferido'
  if (value === 'do_not_enroll') return 'Não matriculado'
  return value || '—'
}

function assignmentStatusLabel(value?: string) {
  if (value === 'proposed') return 'Proposto'
  if (value === 'accepted') return 'Aceite'
  if (value === 'completed') return 'Concluído'
  if (value === 'closed_early') return 'Fechado antecipadamente'
  if (value === 'interrupted') return 'Interrompido'
  if (value === 'declined') return 'Recusado'
  if (value === 'cancelled') return 'Cancelado'
  return value || '—'
}

function documentStatusLabel(value?: string) {
  if (value === 'uploaded') return 'Carregado'
  if (value === 'validated') return 'Validado'
  if (value === 'rejected') return 'Rejeitado'
  return value || '—'
}

function minutesToHours(value?: number) {
  const minutes = Number(value || 0)
  if (!minutes) return '0 h'
  return `${Math.round((minutes / 60) * 10) / 10} h`
}

async function loadDetail() {
  if (!auth.state.accessToken || !studentId.value) return
  loading.value = true
  error.value = ''

  try {
    detail.value = await fetchSuperDirectorStudentHistoryDetail(auth.state.accessToken, studentId.value)
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar o percurso do aluno.')
  } finally {
    loading.value = false
  }
}

function triggerDownload(file: { blob: Blob, filename: string | null }) {
  const url = URL.createObjectURL(file.blob)
  const link = document.createElement('a')
  link.href = url
  link.download = file.filename || `historico_academico_${studentId.value}.pdf`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

async function downloadPdf() {
  if (!auth.state.accessToken || !studentId.value) return
  pdfLoading.value = true
  error.value = ''

  try {
    const file = await downloadSuperDirectorStudentHistoryPdf(auth.state.accessToken, studentId.value)
    triggerDownload(file)
  } catch (caught) {
    error.value = summarizeSuperDirectorError(caught, 'Não foi possível gerar o relatório PDF.')
  } finally {
    pdfLoading.value = false
  }
}

onMounted(loadDetail)
</script>

<template>
  <UDashboardPanel id="super-director-student-history-detail">
    <template #header>
      <UDashboardNavbar title="Histórico Académico">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p class="text-sm text-toned">Percurso do aluno</p>
            <h1 class="text-xl font-semibold text-highlighted">{{ student?.name || 'Histórico Académico' }}</h1>
            <p class="text-sm text-toned">{{ student?.student_number || 'Sem processo' }} · {{ student?.email || '—' }}</p>
          </div>
          <div class="flex flex-wrap gap-2">
            <UButton label="Voltar" color="neutral" variant="outline" icon="i-lucide-arrow-left" @click="router.push('/super-director/student-history')" />
            <UButton label="Gerar relatório PDF" icon="i-lucide-file-down" :loading="pdfLoading" :disabled="!detail" @click="downloadPdf" />
          </div>
        </div>

        <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />

        <div v-if="loading" class="rounded-lg border border-default px-4 py-8 text-center text-sm text-toned">
          A carregar percurso do aluno...
        </div>

        <template v-else-if="detail">
          <UPageCard title="Identificação" icon="i-lucide-user-round" variant="subtle">
            <template #body>
              <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                <div>
                  <p class="text-xs uppercase tracking-wide text-toned">Nome</p>
                  <p class="font-medium text-highlighted">{{ student?.name || '—' }}</p>
                </div>
                <div>
                  <p class="text-xs uppercase tracking-wide text-toned">N.º de processo</p>
                  <p class="font-medium text-highlighted">{{ student?.student_number || '—' }}</p>
                </div>
                <div>
                  <p class="text-xs uppercase tracking-wide text-toned">Correio eletrónico</p>
                  <p class="font-medium text-highlighted">{{ student?.email || '—' }}</p>
                </div>
                <div>
                  <p class="text-xs uppercase tracking-wide text-toned">NIF</p>
                  <p class="font-medium text-highlighted">{{ student?.nif || '—' }}</p>
                </div>
              </div>
            </template>
          </UPageCard>

          <div class="space-y-4">
            <UPageCard
              v-for="enrollment in detail.enrollments"
              :key="enrollment.id"
              :title="enrollment.school_year || 'Ano letivo'"
              icon="i-lucide-calendar-days"
              variant="subtle"
            >
              <template #body>
                <div class="space-y-5">
                  <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
                    <div>
                      <p class="text-xs uppercase tracking-wide text-toned">Curso</p>
                      <p class="font-medium text-highlighted">{{ enrollment.course?.name || '—' }}</p>
                    </div>
                    <div>
                      <p class="text-xs uppercase tracking-wide text-toned">Ano de escolaridade</p>
                      <p class="font-medium text-highlighted">{{ enrollment.curricular_year ? `${enrollment.curricular_year}.º ano` : '—' }}</p>
                    </div>
                    <div>
                      <p class="text-xs uppercase tracking-wide text-toned">Turma</p>
                      <p class="font-medium text-highlighted">{{ enrollment.class_group_label || enrollment.class_group || '—' }}</p>
                    </div>
                    <div>
                      <p class="text-xs uppercase tracking-wide text-toned">Estado</p>
                      <p class="font-medium text-highlighted">{{ enrollmentStatusLabel(enrollment.status) }}</p>
                    </div>
                    <div>
                      <p class="text-xs uppercase tracking-wide text-toned">Atualizado</p>
                      <p class="font-medium text-highlighted">{{ formatSuperDirectorDateTime(enrollment.updated_at) }}</p>
                    </div>
                  </div>

                  <div class="rounded-lg border border-default">
                    <div class="border-b border-default px-4 py-3">
                      <h3 class="font-medium text-highlighted">Estágios</h3>
                    </div>
                    <div v-if="!enrollment.internship_assignments?.length" class="px-4 py-4 text-sm text-toned">
                      Sem estágios registados neste ano letivo.
                    </div>
                    <div v-for="assignment in enrollment.internship_assignments" v-else :key="assignment.id" class="space-y-4 border-b border-default px-4 py-4 last:border-b-0">
                      <div class="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <p class="font-medium text-highlighted">{{ assignment.internship?.title || 'Estágio' }}</p>
                          <p class="text-sm text-toned">Empresa: {{ assignment.company?.name || '—' }}</p>
                        </div>
                        <UBadge color="neutral" variant="subtle" :label="assignmentStatusLabel(assignment.status)" />
                      </div>

                      <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                        <div>
                          <p class="text-xs uppercase tracking-wide text-toned">Progresso</p>
                          <p class="font-medium text-highlighted">
                            {{ minutesToHours(assignment.progress?.approved_minutes) }} / {{ minutesToHours(assignment.progress?.required_minutes) }}
                          </p>
                        </div>
                        <div>
                          <p class="text-xs uppercase tracking-wide text-toned">Avaliação final</p>
                          <p class="font-medium text-highlighted">
                            {{ assignment.final_evaluation?.available ? `${assignment.final_evaluation.status || 'Disponível'} · ${assignment.final_evaluation.final_grade ?? '—'}` : 'Indisponível' }}
                          </p>
                        </div>
                        <div>
                          <p class="text-xs uppercase tracking-wide text-toned">Mapa Final dos Sumários</p>
                          <p class="font-medium text-highlighted">{{ assignment.final_daily_log_map?.available ? 'Disponível' : 'Indisponível' }}</p>
                        </div>
                        <div>
                          <p class="text-xs uppercase tracking-wide text-toned">Documentos</p>
                          <p class="font-medium text-highlighted">
                            {{ assignment.documents?.total || 0 }} total · {{ assignment.documents?.validated || 0 }} validados
                          </p>
                        </div>
                      </div>

                      <div class="flex flex-wrap gap-2">
                        <UButton
                          v-if="assignment.final_daily_log_map?.pdf_url"
                          label="Mapa Final dos Sumários"
                          size="sm"
                          color="neutral"
                          variant="outline"
                          icon="i-lucide-file-text"
                          :to="assignment.final_daily_log_map.pdf_url"
                          target="_blank"
                        />
                        <UButton
                          v-if="assignment.final_evaluation?.pdf_url"
                          label="Avaliação final"
                          size="sm"
                          color="neutral"
                          variant="outline"
                          icon="i-lucide-file-check"
                          :to="assignment.final_evaluation.pdf_url"
                          target="_blank"
                        />
                      </div>

                      <div v-if="assignment.documents?.items?.length" class="rounded-lg bg-muted/30 px-3 py-2">
                        <p class="mb-2 text-xs font-medium uppercase tracking-wide text-toned">Documentos</p>
                        <div class="space-y-1">
                          <a
                            v-for="document in assignment.documents.items"
                            :key="document.id"
                            class="flex items-center justify-between gap-3 rounded-md px-2 py-1 text-sm hover:bg-elevated/70"
                            :href="document.file_url || undefined"
                            target="_blank"
                          >
                            <span class="text-highlighted">{{ document.name || 'Documento' }}</span>
                            <span class="text-toned">{{ documentStatusLabel(document.status) }}</span>
                          </a>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div class="rounded-lg border border-default">
                    <div class="border-b border-default px-4 py-3">
                      <h3 class="font-medium text-highlighted">Transferências/Transições</h3>
                    </div>
                    <div v-if="!enrollment.transition_decisions?.length" class="px-4 py-4 text-sm text-toned">
                      Sem decisões de transição registados neste ano letivo.
                    </div>
                    <div v-for="decision in enrollment.transition_decisions" v-else :key="decision.id" class="border-b border-default px-4 py-3 text-sm last:border-b-0">
                      <p class="font-medium text-highlighted">{{ transitionActionLabel(decision.action) }}</p>
                      <p class="text-toned">
                        {{ decision.source_school_year || '—' }} / {{ decision.source_class_group || '—' }}
                        ->
                        {{ decision.target_school_year || '—' }} / {{ decision.target_class_group || '—' }}
                      </p>
                      <p v-if="decision.note" class="mt-1 text-toned">Nota: {{ decision.note }}</p>
                    </div>
                  </div>
                </div>
              </template>
            </UPageCard>
          </div>
        </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
