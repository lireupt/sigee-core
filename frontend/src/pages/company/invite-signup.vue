<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { httpRequest, HttpError } from '../../lib/http'
import CompanyProfilePublicForm from '../../components/company/CompanyProfilePublicForm.vue'
import {
  createCompanyPublicProfileForm,
  fetchCompanyOnboardingOptions,
  normalizeCompanyFieldErrors,
  summarizeCompanyError,
  type CompanyOnboardingCourseOption,
  type CompanyPublicProfileForm
} from '../../utils/companyPublic'

type InvitationInfo = {
  email?: string
  role?: string
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const routeParams = computed(() => route.params as Record<string, string | string[] | undefined>)
const token = computed(() => String(routeParams.value.token || ''))
const formRef = ref<InstanceType<typeof CompanyProfilePublicForm> | null>(null)
const profile = ref<CompanyPublicProfileForm>(createCompanyPublicProfileForm())
const password1 = ref('')
const password2 = ref('')
const error = ref('')
const success = ref('')
const loading = ref(false)
const optionsLoading = ref(false)
const fieldErrors = ref<Record<string, string>>({})
const status = ref<'loading' | 'valid' | 'expired' | 'invalid' | 'session_conflict'>('loading')
const expiredTitle = ref('Convite expirado')
const info = ref<InvitationInfo | null>(null)
const activeSchoolYear = ref('')
const courseOptions = ref<CompanyOnboardingCourseOption[]>([])
const sessionConflictMessage = ref('')

function normalizeEmail(value?: string | null) {
  return String(value || '').trim().toLowerCase()
}

async function signOutAndStay() {
  await auth.logout()
  await router.replace(`/company/invite/${token.value}`)
}

onMounted(async () => {
  if (!token.value) {
    error.value = 'Convite inválido.'
    status.value = 'invalid'
    return
  }

  try {
    optionsLoading.value = true
    const data = await httpRequest<InvitationInfo>(`/api/invitations/${token.value}/`)

    if (data.role && data.role !== 'company') {
      error.value = 'Este convite não corresponde a uma empresa.'
      status.value = 'invalid'
      return
    }

    info.value = data
    profile.value.company_email = data.email || ''
    if (auth.isAuthenticated.value) {
      const sessionEmail = normalizeEmail(auth.state.userEmail)
      const inviteEmail = normalizeEmail(data.email)
      if ((auth.appRole.value || '') !== 'company') {
        sessionConflictMessage.value = 'Já existe uma sessão iniciada com outra conta. Para continuar com este convite, termine sessão e volte a abrir a ligação enviada por correio eletrónico.'
        status.value = 'session_conflict'
        return
      }
      if (sessionEmail && inviteEmail && sessionEmail !== inviteEmail) {
        sessionConflictMessage.value = 'Já existe uma sessão iniciada com outra empresa. Para continuar com este convite, termine sessão e volte a abrir a ligação enviada por correio eletrónico.'
        status.value = 'session_conflict'
        return
      }
    }

    const options = await fetchCompanyOnboardingOptions()
    activeSchoolYear.value = options.active_school_year || ''
    courseOptions.value = options.courses || []
    status.value = 'valid'
  } catch (caught) {
    if (caught instanceof HttpError && caught.status === 410) {
      expiredTitle.value = caught.message || 'Convite expirado'
      status.value = 'expired'
      return
    }

    error.value = caught instanceof HttpError ? caught.message || 'Convite inválido.' : 'Convite inválido.'
    status.value = 'invalid'
  } finally {
    optionsLoading.value = false
  }
})

async function submit() {
  error.value = ''
  success.value = ''
  fieldErrors.value = {}
  loading.value = true

  try {
    const isValid = formRef.value?.validate() ?? true
    if (!isValid) {
      return
    }

    await httpRequest('/api/companies/invite-signup/', {
      method: 'POST',
      body: {
        invitation_token: token.value,
        nif: profile.value.vat_number,
        company_name: profile.value.legal_name,
        password1: password1.value,
        password2: password2.value,
        legal_name: profile.value.legal_name,
        address_line: profile.value.address_line,
        postal_code: profile.value.postal_code,
        city: profile.value.city,
        company_email: profile.value.company_email,
        contact_name: profile.value.contact_name,
        contact_email: profile.value.contact_email,
        requested_course_ids: profile.value.requested_course_ids,
        requested_areas: profile.value.requested_areas,
        data_origin: profile.value.data_origin,
        lookup_meta: profile.value.lookup_meta
      }
    })

    success.value = 'Conta criada. Complete o registo após iniciar sessão.'
    await router.replace('/company/login')
  } catch (caught) {
    if (caught instanceof HttpError) {
      fieldErrors.value = normalizeCompanyFieldErrors(caught.data)
      error.value = summarizeCompanyError(caught.data, 'Não foi possível concluir o registo.')
    } else {
      error.value = 'Não foi possível concluir o registo.'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="space-y-6">
    <UPageCard
      :title="status === 'expired' ? expiredTitle : 'Convite de empresa'"
      :description="status === 'valid' ? 'Conclua o registo da empresa a partir do convite recebido.' : 'Validação do convite em curso.'"
      icon="i-lucide-mail-plus"
      variant="subtle"
    >
      <template #body>
        <div class="space-y-5">
          <p v-if="info?.email && status !== 'expired'" class="text-sm text-toned">
            Correio eletrónico do convite: <span class="font-medium text-highlighted">{{ info.email }}</span>
          </p>

          <UAlert
            v-if="status === 'expired'"
            color="warning"
            variant="soft"
            icon="i-lucide-triangle-alert"
            title="Este convite já não é válido."
          />

          <UAlert
            v-else-if="status === 'session_conflict'"
            color="warning"
            variant="soft"
            icon="i-lucide-user-round-x"
            :title="sessionConflictMessage"
          />

          <UAlert
            v-else-if="error"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="error"
          />

          <UAlert
            v-if="success"
            color="primary"
            variant="soft"
            icon="i-lucide-check-circle"
            :title="success"
          />

          <div v-if="status === 'expired'" class="flex flex-wrap gap-3">
            <UButton to="/company/login" label="Ir para acesso de empresa" />
          </div>

          <div v-else-if="status === 'session_conflict'" class="flex flex-wrap gap-3">
            <UButton label="Terminar sessão" @click="signOutAndStay" />
            <UButton color="neutral" variant="ghost" label="Voltar" @click="router.back()" />
          </div>

          <div v-else-if="status === 'valid'" class="space-y-6">
            <CompanyProfilePublicForm
              ref="formRef"
              v-model="profile"
              :errors="fieldErrors"
              :course-options="courseOptions"
              :active-school-year="activeSchoolYear"
              :disabled="loading || optionsLoading"
            />

            <UPageCard
              title="Segurança"
              description="Defina a palavra-passe da conta criada a partir do convite."
              icon="i-lucide-lock-keyhole"
              variant="soft"
            >
              <template #body>
                <div class="grid gap-4 sm:grid-cols-2">
                  <UFormField label="Palavra-passe" name="password1" required :error="fieldErrors.password1">
                    <UInput
                      v-model="password1"
                      type="password"
                      class="w-full"
                      placeholder="Introduza a palavra-passe"
                      :disabled="loading"
                    />
                  </UFormField>

                  <UFormField label="Confirmar palavra-passe" name="password2" required :error="fieldErrors.password2">
                    <UInput
                      v-model="password2"
                      type="password"
                      class="w-full"
                      placeholder="Repita a palavra-passe"
                      :disabled="loading"
                    />
                  </UFormField>
                </div>
              </template>
            </UPageCard>

            <div class="flex flex-wrap gap-3">
              <UButton label="Concluir registo" :loading="loading" @click="submit" />
              <UButton to="/company/login" color="neutral" variant="ghost" label="Voltar ao acesso" />
            </div>
          </div>
        </div>
      </template>
    </UPageCard>
  </div>
</template>
