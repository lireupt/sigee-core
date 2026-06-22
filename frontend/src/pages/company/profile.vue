<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useLoading } from '../../composables/useLoading'
import { HttpError, httpRequest } from '../../lib/http'
import { extractApiErrorMessage } from '../../lib/apiError'
import CompanyProfileForm from '../../components/company/CompanyProfileForm.vue'
import AdultConsentsSection from '../../components/consents/AdultConsentsSection.vue'
import { useAuthStore } from '../../stores/auth'
import { setCompanyBrandingLogo } from '../../utils/companyBranding'
import { invalidateRequestCache } from '../../utils/requestCache'
import { resolveImageUrl } from '../../utils/images'
import {
  companyFieldLabel,
  companyStatusLabel,
  createCompanyProfileForm,
  fetchCompanyProfile,
  fetchCompanyStatus,
  mapCompanyFieldErrors,
  normalizeCompanyProfileForm,
  summarizeCompanyResponseError,
  type CompanyProfileForm as CompanyProfileFormState,
  type CompanyProfilePayload
} from '../../utils/companyArea'
import { fetchCompanyOnboardingOptions, type CompanyOnboardingCourseOption } from '../../utils/companyPublic'

const auth = useAuthStore()
const { withLoading } = useLoading()

const formRef = ref<InstanceType<typeof CompanyProfileForm> | null>(null)
const loading = ref(true)
const submitting = ref(false)
const error = ref('')
const success = ref('')
const fieldErrors = ref<Record<string, string>>({})
const profileExists = ref(false)
const profile = ref<CompanyProfileFormState>(createCompanyProfileForm())
const status = ref<string | null>(null)
const activeInActiveSchoolYear = ref(false)
const activeSchoolYearCode = ref('')
const activeInActiveSchoolYearActivatedAt = ref<string | null>(null)
const missingFields = ref<string[]>([])
const rejectionReason = ref('')
const activeYearCourses = ref<Array<{ id: number | string, name: string }>>([])
const authorizedCourseCount = ref(0)
const coursesError = ref('')
const validationReady = ref(false)
const courseOptions = ref<CompanyOnboardingCourseOption[]>([])
const logoInput = ref<HTMLInputElement | null>(null)
const logoFile = ref<File | null>(null)
const logoUrl = ref('')
const logoPreviewUrl = ref('')
const removeLogo = ref(false)

const annualStatusLabel = computed(() => {
  if (!activeSchoolYearCode.value) return 'Sem ano letivo ativo'
  return activeInActiveSchoolYear.value ? 'Ativa no ano letivo ativo' : 'Por ativar no ano letivo ativo'
})

const annualActivationDateLabel = computed(() => {
  if (!activeInActiveSchoolYearActivatedAt.value) return ''
  const date = new Date(activeInActiveSchoolYearActivatedAt.value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('pt-PT')
})

const buttonLabel = computed(() => 'Guardar perfil')
const displayedLogoUrl = computed(() => {
  if (logoPreviewUrl.value) return logoPreviewUrl.value
  return resolveImageUrl(logoUrl.value, '')
})
const nextStepLabel = computed(() => {
  const normalizedStatus = String(status.value || '').trim().toLowerCase()
  if (missingFields.value.length > 0) return 'Complete o registo para avançar para validação.'
  if (normalizedStatus === 'pending_review' || normalizedStatus === 'pending') return 'Registo submetido. Aguarde validação e ativação pela escola.'
  if (normalizedStatus === 'rejected') return 'A conta mantém-se rejeitada até existir uma nova decisão da escola.'
  if (!activeInActiveSchoolYear.value) return 'A conta já pode avançar para ativação anual.'
  if (authorizedCourseCount.value <= 0) return 'Falta a autorização de cursos para poder operar.'
  return 'A empresa já reúne as condições necessárias na área atual.'
})

async function loadData() {
  loading.value = true
  error.value = ''
  coursesError.value = ''

  try {
    if (!auth.state.accessToken) {
      error.value = 'Sessão inválida.'
      return
    }

    const profileData = await fetchCompanyProfile(auth.state.accessToken)
    profile.value = normalizeCompanyProfileForm(profileData)
    logoUrl.value = profileData.logo_url || ''
    removeLogo.value = false
    clearLogoSelection()
    setCompanyBrandingLogo(profileData.logo_url || '')
    profileExists.value = true

    const [statusData, options] = await Promise.all([
      fetchCompanyStatus(auth.state.accessToken),
      fetchCompanyOnboardingOptions()
    ])
    status.value = statusData.status || null
    activeInActiveSchoolYear.value = statusData.active_in_active_school_year === true
    activeSchoolYearCode.value = statusData.active_school_year_code || ''
    activeInActiveSchoolYearActivatedAt.value = statusData.active_in_active_school_year_activated_at || null
    missingFields.value = statusData.missing_fields || []
    validationReady.value = statusData.validation_ready === true
    rejectionReason.value = statusData.rejection_reason || ''
    authorizedCourseCount.value = Number(statusData.authorized_course_count || 0)
    courseOptions.value = options.courses || []

    try {
      const currentYearProfile = await fetchCompanyProfile(auth.state.accessToken, activeSchoolYearCode.value || undefined)
      activeYearCourses.value = Array.isArray(currentYearProfile.courses) ? currentYearProfile.courses : []
    } catch (caught) {
      coursesError.value = extractApiErrorMessage(caught, 'Não foi possível carregar os cursos associados.')
    }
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

function clearLogoSelection() {
  if (logoPreviewUrl.value) {
    URL.revokeObjectURL(logoPreviewUrl.value)
  }
  logoPreviewUrl.value = ''
  logoFile.value = null
  if (logoInput.value) {
    logoInput.value.value = ''
  }
}

function openLogoPicker() {
  logoInput.value?.click()
}

function handleLogoSelected(event: Event) {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0] || null
  clearLogoSelection()
  if (!file) {
    return
  }
  logoFile.value = file
  removeLogo.value = false
  logoPreviewUrl.value = URL.createObjectURL(file)
}

function handleRemoveLogo() {
  clearLogoSelection()
  removeLogo.value = true
  logoUrl.value = ''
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
    await withLoading('A guardar perfil da empresa...', async () => {
      let profileResponse: CompanyProfilePayload | null = null
      if (profileExists.value) {
        profileResponse = await httpRequest<CompanyProfilePayload>('/api/companies/me/', {
          method: 'PATCH',
          token: auth.state.accessToken,
          body: profile.value
        })
      } else {
        profileResponse = await httpRequest<CompanyProfilePayload>('/api/companies/me/', {
          method: 'POST',
          token: auth.state.accessToken,
          body: profile.value
        })
        profileExists.value = true
      }

      if (logoFile.value || removeLogo.value) {
        const logoBody = new FormData()
        if (logoFile.value) {
          logoBody.set('logo', logoFile.value)
        }
        if (removeLogo.value) {
          logoBody.set('remove_logo', 'true')
        }
        profileResponse = await httpRequest<CompanyProfilePayload>('/api/companies/me/', {
          method: 'PATCH',
          token: auth.state.accessToken,
          body: logoBody
        })
      }

      invalidateRequestCache('company-status:')
      setCompanyBrandingLogo(profileResponse?.logo_url || '')
      await loadData()
      success.value = missingFields.value.length === 0
        ? 'Perfil guardado com sucesso.'
        : 'Perfil guardado. Complete os campos em falta.'
    })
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

onBeforeUnmount(() => {
  clearLogoSelection()
})
</script>

<template>
  <UDashboardPanel id="company-profile">
    <template #header>
      <UDashboardNavbar title="Perfil da empresa">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-sm text-toned">
        A carregar perfil...
      </div>

      <div v-else class="space-y-6">
        <UAlert
          v-if="rejectionReason"
          color="error"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="`Motivo: ${rejectionReason}`"
        />

        <UAlert
          v-if="String(status || '').trim().toLowerCase() === 'rejected'"
          color="warning"
          variant="soft"
          icon="i-lucide-triangle-alert"
          title="Editar o perfil não volta automaticamente a conta para pendente."
        />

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

        <div class="grid gap-4 xl:grid-cols-2">
          <UPageCard title="Resumo do perfil" icon="i-lucide-list-checks" variant="soft">
            <template #body>
              <div class="space-y-2 text-sm text-toned">
                <p><span class="font-medium text-highlighted">Estado da conta:</span> {{ companyStatusLabel(status) }}</p>
                <p><span class="font-medium text-highlighted">Registo:</span> {{ missingFields.length === 0 ? 'Concluído' : 'Incompleto' }}</p>
                <p><span class="font-medium text-highlighted">Pronta para validação:</span> {{ validationReady ? 'Sim' : 'Não' }}</p>
                <p><span class="font-medium text-highlighted">Campos obrigatórios em falta:</span> {{ missingFields.length }}</p>
                <p><span class="font-medium text-highlighted">Próximo passo:</span> {{ nextStepLabel }}</p>
              </div>
            </template>
          </UPageCard>

          <UPageCard title="Participação no ano letivo ativo" icon="i-lucide-calendar-check-2" variant="subtle">
            <template #body>
              <div class="space-y-2 text-sm text-toned">
                <p><span class="font-medium text-highlighted">Estado:</span> {{ annualStatusLabel }}</p>
                <p><span class="font-medium text-highlighted">Ano letivo ativo:</span> {{ activeSchoolYearCode || 'Sem ano letivo ativo' }}</p>
                <p v-if="annualActivationDateLabel"><span class="font-medium text-highlighted">Ativada em:</span> {{ annualActivationDateLabel }}</p>
                <p><span class="font-medium text-highlighted">Estado da conta:</span> {{ companyStatusLabel(status) }}</p>
                <p><span class="font-medium text-highlighted">Cursos autorizados:</span> {{ authorizedCourseCount }}</p>
              </div>
            </template>
          </UPageCard>

          <UPageCard title="Cursos associados no ano letivo ativo" icon="i-lucide-book-open-text" variant="subtle">
            <template #body>
              <div class="space-y-3 text-sm text-toned">
                <UAlert
                  v-if="coursesError"
                  color="error"
                  variant="soft"
                  icon="i-lucide-circle-alert"
                  :title="coursesError"
                />
                <p v-if="!activeSchoolYearCode">
                  Não existe um ano letivo ativo.
                </p>
                <p v-else-if="activeYearCourses.length === 0">
                  Não existem cursos autorizados para a sua empresa no ano letivo ativo. Contacte a escola.
                </p>
                <ul v-else class="list-disc pl-5">
                  <li v-for="course in activeYearCourses" :key="course.id">
                    {{ course.name }}
                  </li>
                </ul>
                <p class="text-xs text-toned">
                  A empresa só pode submeter propostas para os cursos autorizados neste ano letivo.
                </p>
              </div>
            </template>
          </UPageCard>
        </div>

        <UPageCard
          title="Logótipo"
          description="Opcional. O logótipo aparece na área da empresa quando estiver disponível."
          icon="i-lucide-image"
          variant="subtle"
        >
          <template #body>
            <div class="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div class="flex items-center gap-4">
                <div class="flex size-20 items-center justify-center overflow-hidden rounded-lg border border-default bg-muted">
                  <img
                    v-if="displayedLogoUrl"
                    :src="displayedLogoUrl"
                    alt="Logótipo da empresa"
                    class="size-full object-contain"
                  >
                  <UIcon
                    v-else
                    name="i-lucide-building-2"
                    class="size-8 text-muted"
                  />
                </div>

                <div class="space-y-1 text-sm text-toned">
                  <p class="font-medium text-highlighted">
                    {{ displayedLogoUrl ? 'Logótipo disponível' : 'Sem logótipo carregado' }}
                  </p>
                  <p>Formatos suportados: JPG, PNG, WEBP ou SVG. Tamanho máximo: 5 MB.</p>
                </div>
              </div>

              <div class="flex flex-wrap gap-3">
                <input
                  ref="logoInput"
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/svg+xml"
                  class="hidden"
                  @change="handleLogoSelected"
                >
                <UButton
                  variant="outline"
                  icon="i-lucide-upload"
                  :disabled="submitting"
                  :label="displayedLogoUrl ? 'Substituir logótipo' : 'Carregar logótipo'"
                  @click="openLogoPicker"
                />
                <UButton
                  v-if="displayedLogoUrl"
                  color="neutral"
                  variant="ghost"
                  icon="i-lucide-trash-2"
                  :disabled="submitting"
                  label="Remover"
                  @click="handleRemoveLogo"
                />
              </div>
            </div>
          </template>
        </UPageCard>

        <UPageCard
          v-if="missingFields.length > 0"
          title="Campos em falta"
          description="Estes campos continuam necessários para completar o perfil."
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
          <UButton :label="buttonLabel" :loading="submitting" @click="submitProfile" />
        </div>

        <AdultConsentsSection />
      </div>
    </template>
  </UDashboardPanel>
</template>
