<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLoading } from '../../composables/useLoading'
import { useAuthStore } from '../../stores/auth'
import { parseApiFormErrors } from '../../utils/apiForm'
import { extractApiErrorMessage } from '../../lib/apiError'
import {
  createCompanyProposal,
  fetchCompanyProfile,
  fetchCompanyProposalDetail,
  fetchCompanyStatus,
  updateCompanyProposal,
  type CompanyProposalWritePayload
} from '../../utils/companyArea'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { withLoading } = useLoading()

const weekdayOptions = [
  { label: 'Seg', value: 'mon' },
  { label: 'Ter', value: 'tue' },
  { label: 'Qua', value: 'wed' },
  { label: 'Qui', value: 'thu' },
  { label: 'Sex', value: 'fri' },
  { label: 'Sáb', value: 'sat' },
  { label: 'Dom', value: 'sun' }
]

const breakOptions = [
  { label: '0 min', value: 0 },
  { label: '15 min', value: 15 },
  { label: '30 min', value: 30 },
  { label: '45 min', value: 45 },
  { label: '60 min', value: 60 }
]

const loading = ref(true)
const submitting = ref(false)
const error = ref('')
const success = ref('')
const blockedMessage = ref('')
const fieldErrors = ref<Record<string, string>>({})
const courses = ref<Array<{ id: number | string, name: string }>>([])
const companyStatus = ref('')
const activeInActiveSchoolYear = ref(false)

const form = reactive({
  course: '' as string | number,
  title: '',
  description: '',
  location: '',
  slots: 1,
  required_skills: '',
  suggested_time_start: '',
  suggested_time_end: '',
  suggested_break_minutes: 0,
  suggested_notes: '',
  weekdays: [] as string[]
})

const proposalId = computed(() => String((route.params as Record<string, string | undefined>).id || ''))
const isEdit = computed(() => Boolean(proposalId.value))

const dailyMinutes = computed(() => {
  if (!form.suggested_time_start || !form.suggested_time_end) return 0
  const start = new Date(`1970-01-01T${form.suggested_time_start}`)
  const end = new Date(`1970-01-01T${form.suggested_time_end}`)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return 0
  return Math.max(0, ((end.getTime() - start.getTime()) / 60000) - Number(form.suggested_break_minutes || 0))
})

const dailyHours = computed(() => Number((dailyMinutes.value / 60).toFixed(2)))

const courseOptions = computed(() => courses.value.map(course => ({
  label: course.name,
  value: course.id
})))

function validateLocally() {
  const errors: Record<string, string> = {}
  if (!form.course) errors.course = 'Selecione um curso.'
  if (!form.title.trim()) errors.title = 'Indique o título da proposta.'
  if (!form.description.trim()) errors.description = 'Indique a descrição da proposta.'
  if (!form.location.trim()) errors.location = 'Indique o local.'
  if (!form.slots || Number(form.slots) <= 0) errors.slots = 'Indique pelo menos uma vaga.'
  if (!form.weekdays.length) errors.suggested_days = 'Selecione pelo menos um dia.'
  if (!form.suggested_time_start) errors.suggested_time_start = 'Indique a hora de início.'
  if (!form.suggested_time_end) errors.suggested_time_end = 'Indique a hora de fim.'
  if (dailyMinutes.value <= 0) errors.suggested_total_minutes = 'O horário proposto tem de resultar num total diário válido.'
  fieldErrors.value = errors
  return Object.keys(errors).length === 0
}

function buildPayload(): CompanyProposalWritePayload {
  return {
    course: form.course,
    title: form.title.trim(),
    description: form.description.trim(),
    location: form.location.trim(),
    slots: Number(form.slots || 1),
    required_skills: form.required_skills.trim(),
    suggested_time_start: form.suggested_time_start,
    suggested_time_end: form.suggested_time_end,
    suggested_break_minutes: Number(form.suggested_break_minutes || 0),
    suggested_total_minutes: dailyMinutes.value,
    suggested_notes: form.suggested_notes.trim(),
    suggested_days: form.weekdays.map(weekday => ({
      weekday,
      expected_hours: dailyHours.value,
      is_active: true
    }))
  }
}

async function loadPage() {
  loading.value = true
  error.value = ''
  blockedMessage.value = ''
  fieldErrors.value = {}

  try {
    if (!auth.state.accessToken) {
      error.value = 'Sessão inválida.'
      return
    }

    const [status, profile] = await Promise.all([
      fetchCompanyStatus(auth.state.accessToken),
      fetchCompanyProfile(auth.state.accessToken)
    ])

    companyStatus.value = String(status.status || '')
    activeInActiveSchoolYear.value = status.active_in_active_school_year === true

    courses.value = Array.isArray(profile.courses) ? profile.courses : []

    if (status.can_submit_offers !== true) {
      const normalizedStatus = companyStatus.value.trim().toLowerCase()
      if (normalizedStatus !== 'approved') {
        blockedMessage.value = 'A empresa ainda não pode submeter propostas porque a conta não está aprovada.'
      } else if (!activeInActiveSchoolYear.value) {
        blockedMessage.value = 'A empresa tem de estar ativa no ano letivo ativo antes de submeter propostas.'
      } else if (courses.value.length === 0) {
        blockedMessage.value = 'A empresa só pode submeter propostas para cursos autorizados neste ano letivo.'
      } else {
        blockedMessage.value = 'A empresa ainda não pode submeter propostas neste ano letivo.'
      }
    }

    if (isEdit.value) {
      const detail = await fetchCompanyProposalDetail(auth.state.accessToken, proposalId.value)
      if (String(detail.status || '').toLowerCase() !== 'draft') {
        void router.replace(`/company/internships/${proposalId.value}`)
        return
      }
      form.course = detail.course || ''
      form.title = detail.title || ''
      form.description = detail.description || ''
      form.location = detail.location || ''
      form.slots = Number(detail.slots || 1)
      form.required_skills = detail.required_skills || ''
      form.suggested_time_start = detail.suggested_time_start || ''
      form.suggested_time_end = detail.suggested_time_end || ''
      form.suggested_break_minutes = Number(detail.suggested_break_minutes || 0)
      form.suggested_notes = detail.suggested_notes || ''
      form.weekdays = (detail.suggested_days || []).filter(day => day.is_active).map(day => day.weekday)
    }
  } catch (caught) {
    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar o formulário da proposta.')
  } finally {
    loading.value = false
  }
}

async function saveProposal() {
  if (!auth.state.accessToken || submitting.value) return
  error.value = ''
  success.value = ''
  if (!validateLocally()) return
  submitting.value = true

  try {
    await withLoading('A guardar proposta de estágio...', async () => {
      const payload = buildPayload()
      const proposal = isEdit.value
        ? await updateCompanyProposal(auth.state.accessToken as string, proposalId.value, payload)
        : await createCompanyProposal(auth.state.accessToken as string, payload)
      success.value = 'Planeamento proposto guardado com sucesso.'
      void router.push(`/company/internships/${proposal.id}`)
    })
  } catch (caught) {
    const data = typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined
    const parsed = parseApiFormErrors(data, 'Não foi possível guardar a proposta.', {
      suggested_days: 'suggested_days',
      suggested_weekdays: 'suggested_days',
      schedule_notes: 'suggested_notes',
      suggested_notes: 'suggested_notes'
    })
    error.value = parsed.formError
    fieldErrors.value = parsed.fieldErrors
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  await loadPage()
})
</script>

<template>
  <UDashboardPanel id="company-internship-form">
    <template #header>
      <UDashboardNavbar title="Área da empresa">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          :title="isEdit ? 'Editar proposta de estágio' : 'Nova proposta de estágio'"
          description="Defina o planeamento proposto. A direção de curso irá rever e fechar o planeamento final."
          icon="i-lucide-briefcase-business"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-4">
              <UAlert v-if="blockedMessage" color="warning" variant="soft" icon="i-lucide-triangle-alert" :title="blockedMessage" />
              <UAlert v-if="error" color="error" variant="soft" icon="i-lucide-circle-alert" :title="error" />
              <UAlert v-if="success" color="success" variant="soft" icon="i-lucide-circle-check" :title="success" />

              <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-toned">
                A carregar formulário...
              </div>

              <div v-else class="space-y-4">
                <div class="grid gap-4 md:grid-cols-2">
                  <UFormField label="Curso" :error="fieldErrors.course">
                    <USelect v-model="form.course" :items="courseOptions" placeholder="Selecionar curso" />
                  </UFormField>
                  <UFormField label="Vagas" :error="fieldErrors.slots">
                    <UInput v-model="form.slots" type="number" min="1" />
                  </UFormField>
                </div>

                <UFormField label="Título" :error="fieldErrors.title">
                  <UInput v-model="form.title" placeholder="Ex.: Suporte Técnico e Redes" />
                </UFormField>

                <UFormField label="Local" :error="fieldErrors.location">
                  <UInput v-model="form.location" placeholder="Local de realização do estágio" />
                </UFormField>

                <UFormField label="Descrição" :error="fieldErrors.description">
                  <UTextarea v-model="form.description" :rows="5" placeholder="Descreva as atividades e o contexto do estágio." />
                </UFormField>

                <UFormField label="Competências e requisitos" :error="fieldErrors.required_skills">
                  <UTextarea v-model="form.required_skills" :rows="3" placeholder="Opcional" />
                </UFormField>

                <UPageCard title="Planeamento proposto" icon="i-lucide-calendar-range" variant="outline">
                  <template #body>
                    <div class="space-y-4">
                      <p class="text-sm text-toned">
                        Indique os dias e o horário que a empresa propõe. A direção de curso poderá rever e fechar o planeamento final.
                      </p>

                      <p class="text-xs text-toned">
                        A empresa só pode criar propostas para cursos autorizados neste ano letivo.
                      </p>

                      <UFormField label="Dias propostos" :error="fieldErrors.suggested_days">
                        <div class="flex flex-wrap gap-2">
                          <UButton
                            v-for="day in weekdayOptions"
                            :key="day.value"
                            :label="day.label"
                            size="sm"
                            :color="form.weekdays.includes(day.value) ? 'primary' : 'neutral'"
                            :variant="form.weekdays.includes(day.value) ? 'solid' : 'outline'"
                            @click="form.weekdays = form.weekdays.includes(day.value) ? form.weekdays.filter(item => item !== day.value) : [...form.weekdays, day.value]"
                          />
                        </div>
                      </UFormField>

                      <div class="grid gap-4 md:grid-cols-3">
                        <UFormField label="Hora de início" :error="fieldErrors.suggested_time_start">
                          <UInput v-model="form.suggested_time_start" type="time" />
                        </UFormField>
                        <UFormField label="Hora de fim" :error="fieldErrors.suggested_time_end">
                          <UInput v-model="form.suggested_time_end" type="time" />
                        </UFormField>
                        <UFormField label="Pausa" :error="fieldErrors.suggested_break_minutes">
                          <USelect v-model="form.suggested_break_minutes" :items="breakOptions" />
                        </UFormField>
                      </div>

                      <div class="grid gap-3 rounded-xl border border-default bg-elevated/30 px-4 py-3 text-sm text-toned md:grid-cols-3">
                        <p><span class="font-medium text-highlighted">Dias por semana:</span> {{ form.weekdays.length }}</p>
                        <p><span class="font-medium text-highlighted">Total diário:</span> {{ dailyMinutes > 0 ? `${dailyMinutes} min` : 'A definir' }}</p>
                        <p><span class="font-medium text-highlighted">Horas por dia:</span> {{ dailyMinutes > 0 ? `${dailyHours} h` : 'A definir' }}</p>
                      </div>

                      <UFormField label="Notas de planeamento" :error="fieldErrors.suggested_notes">
                        <UTextarea v-model="form.suggested_notes" :rows="3" placeholder="Opcional" />
                      </UFormField>
                    </div>
                  </template>
                </UPageCard>

                <div class="flex flex-wrap justify-end gap-3">
                  <UButton label="Cancelar" color="neutral" variant="outline" @click="router.push('/company/internships')" />
                  <UButton label="Guardar proposta" :loading="submitting" :disabled="!!blockedMessage" @click="saveProposal" />
                </div>
              </div>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>
</template>
