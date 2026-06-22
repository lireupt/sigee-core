<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { HttpError, httpRequest } from '../../lib/http'
import { extractApiErrorMessage } from '../../lib/apiError'
import CompanyProfileForm from '../../components/company/CompanyProfileForm.vue'
import { useAuthStore } from '../../stores/auth'
import { invalidateRequestCache } from '../../utils/requestCache'
import {
  companyFieldLabel,
  companyStatusLabel,
  createCompanyProfileForm,
  fetchCompanyProfile,
  fetchCompanyStatus,
  mapCompanyFieldErrors,
  normalizeCompanyProfileForm,
  summarizeCompanyResponseError,
  type CompanyProfileForm as CompanyProfileFormState
} from '../../utils/companyArea'
import { fetchCompanyOnboardingOptions, type CompanyOnboardingCourseOption } from '../../utils/companyPublic'

const router = useRouter()
const auth = useAuthStore()

const formRef = ref<InstanceType<typeof CompanyProfileForm> | null>(null)
const loading = ref(true)
const submitting = ref(false)
const error = ref('')
const success = ref('')
const fieldErrors = ref<Record<string, string>>({})
const profileExists = ref(false)
const profile = ref<CompanyProfileFormState>(createCompanyProfileForm())
const activeInActiveSchoolYear = ref(false)
const activeSchoolYearCode = ref('')
const missingFields = ref<string[]>([])
const profileCompleted = ref(false)
const validationReady = ref(false)
const status = ref<string | null>(null)
const authorizedCourseCount = ref(0)
const courseOptions = ref<CompanyOnboardingCourseOption[]>([])

const annualStatusLabel = computed(() => {
  if (!activeSchoolYearCode.value) return 'Sem ano letivo ativo'
  return activeInActiveSchoolYear.value ? 'Ativa no ano letivo ativo' : 'Por ativar no ano letivo ativo'
})

const nextStepLabel = computed(() => {
  if (!profileCompleted.value) return 'Complete os campos obrigatórios para ficar pronta para validação.'
  if (validationReady.value) return 'Registo concluído. Aguarde a validação do Super Diretor.'
  return 'Consulte o estado da conta e acompanhe os próximos passos.'
})

async function loadData() {
  loading.value = true
  error.value = ''

  try {
    if (!auth.state.accessToken) {
      error.value = 'Sessão inválida.'
      return
    }

    const profileData = await fetchCompanyProfile(auth.state.accessToken)
    profile.value = normalizeCompanyProfileForm(profileData)
    profileExists.value = true

    const [statusData, options] = await Promise.all([
      fetchCompanyStatus(auth.state.accessToken),
      fetchCompanyOnboardingOptions()
    ])
    status.value = statusData.status || null
    activeInActiveSchoolYear.value = statusData.active_in_active_school_year === true
    activeSchoolYearCode.value = statusData.active_school_year_code || ''
    missingFields.value = statusData.missing_fields || []
    profileCompleted.value = statusData.profile_completed === true
    validationReady.value = statusData.validation_ready === true
    authorizedCourseCount.value = Number(statusData.authorized_course_count || 0)
    courseOptions.value = options.courses || []
  } catch (caught) {
    if (caught instanceof HttpError && caught.status === 404) {
      profileExists.value = false
      return
    }

    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar o perfil.')
  } finally {
    loading.value = false
  }
}

async function submitProfile() {
  error.value = ''
  success.value = ''
  fieldErrors.value = {}

  const isValid = formRef.value?.validate() ?? true
  if (!isValid || !auth.state.accessToken) {
    if (!isValid) {
      error.value = 'Existem campos obrigatórios por preencher.'
    }
    return
  }

  submitting.value = true

  try {
    if (profileExists.value) {
      await httpRequest('/api/companies/me/', {
        method: 'PATCH',
        token: auth.state.accessToken,
        body: profile.value
      })
    } else {
      await httpRequest('/api/companies/me/', {
        method: 'POST',
        token: auth.state.accessToken,
        body: profile.value
      })
      profileExists.value = true
    }

    invalidateRequestCache('company-status:')
    await loadData()

    if (profileCompleted.value) {
      success.value = 'Registo submetido. Aguarde validação e ativação pela escola.'
      await router.replace('/company/dashboard')
      return
    }

    success.value = 'Perfil guardado. Complete os campos em falta.'
  } catch (caught) {
    if (caught instanceof HttpError) {
      fieldErrors.value = mapCompanyFieldErrors(caught.data)
      error.value = summarizeCompanyResponseError(caught.data, 'Não foi possível guardar o perfil.')
    } else {
      error.value = 'Não foi possível guardar o perfil.'
    }
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void loadData()
})
</script>

<template>
  <UDashboardPanel id="company-onboarding">
    <template #header>
      <UDashboardNavbar title="Registo da empresa">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div v-if="loading" class="text-sm text-toned">
        A carregar perfil...
      </div>

      <div v-else class="space-y-6">
        <UAlert
          v-if="success"
          color="success"
          variant="soft"
          icon="i-lucide-check-circle"
          :title="success"
        />

        <UAlert
          v-if="error"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <UPageCard
          title="Resumo do registo"
          description="O registo prepara a validação da conta, mas não substitui a aprovação, a ativação anual ou a autorização por curso."
          icon="i-lucide-list-checks"
          variant="soft"
        >
          <template #body>
            <div class="space-y-2 text-sm text-toned">
              <p><span class="font-medium text-highlighted">Estado da conta:</span> {{ companyStatusLabel(status) }}</p>
              <p><span class="font-medium text-highlighted">Registo:</span> {{ profileCompleted ? 'Concluído' : 'Incompleto' }}</p>
              <p><span class="font-medium text-highlighted">Campos obrigatórios em falta:</span> {{ missingFields.length }}</p>
              <p><span class="font-medium text-highlighted">Próximo passo:</span> {{ nextStepLabel }}</p>
            </div>
          </template>
        </UPageCard>

        <UPageCard
          title="Participação no ano letivo ativo"
          description="A conta pode existir e ter registo completo sem estar ainda aprovada, ativa no ano letivo ou autorizada por curso."
          icon="i-lucide-calendar-check-2"
          variant="subtle"
        >
          <template #body>
            <div class="space-y-2 text-sm text-toned">
              <p><span class="font-medium text-highlighted">Estado:</span> {{ annualStatusLabel }}</p>
              <p><span class="font-medium text-highlighted">Ano letivo ativo:</span> {{ activeSchoolYearCode || 'Sem ano letivo ativo' }}</p>
              <p><span class="font-medium text-highlighted">Cursos autorizados:</span> {{ authorizedCourseCount }}</p>
            </div>
          </template>
        </UPageCard>

        <UPageCard
          v-if="missingFields.length > 0"
          title="Campos em falta"
          description="Campos ainda necessários para concluir o registo."
          icon="i-lucide-list-checks"
          variant="soft"
        >
          <template #body>
            <ul class="list-disc pl-5 text-sm text-toned">
              <li v-for="field in missingFields" :key="field">
                {{ companyFieldLabel(field) }}
              </li>
            </ul>
          </template>
        </UPageCard>

        <CompanyProfileForm
          ref="formRef"
          v-model="profile"
          :errors="fieldErrors"
          :disabled="submitting"
          :course-options="courseOptions"
          :active-school-year="activeSchoolYearCode"
          lock-identity-fields
        />

        <div class="flex flex-wrap gap-3">
          <UButton label="Guardar perfil" :loading="submitting" @click="submitProfile" />
        </div>
      </div>
    </template>
  </UDashboardPanel>
</template>
