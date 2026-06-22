<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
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

const router = useRouter()

const formRef = ref<InstanceType<typeof CompanyProfilePublicForm> | null>(null)
const profile = ref<CompanyPublicProfileForm>(createCompanyPublicProfileForm())
const password1 = ref('')
const password2 = ref('')
const loading = ref(false)
const optionsLoading = ref(false)
const error = ref('')
const fieldErrors = ref<Record<string, string>>({})
const activeSchoolYear = ref('')
const courseOptions = ref<CompanyOnboardingCourseOption[]>([])

onMounted(async () => {
  optionsLoading.value = true
  try {
    const options = await fetchCompanyOnboardingOptions()
    activeSchoolYear.value = options.active_school_year || ''
    courseOptions.value = options.courses || []
  } finally {
    optionsLoading.value = false
  }
})

async function submit() {
  error.value = ''
  fieldErrors.value = {}
  loading.value = true

  try {
    const isValid = formRef.value?.validate() ?? true
    if (!isValid) {
      return
    }

    if (password1.value !== password2.value) {
      fieldErrors.value = { password2: 'As palavras-passe não coincidem.' }
      return
    }

    await httpRequest('/api/companies/register/', {
      method: 'POST',
      body: {
        email: profile.value.company_email,
        password1: password1.value,
        password2: password2.value,
        nif: profile.value.vat_number,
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

    await router.replace('/company/login')
  } catch (caught) {
    if (caught instanceof HttpError) {
      fieldErrors.value = normalizeCompanyFieldErrors(caught.data)
      error.value = summarizeCompanyError(caught.data, 'Falha no registo da empresa.')
    } else {
      error.value = 'Falha no registo da empresa.'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="space-y-6">
    <UPageCard
      title="Registo da empresa"
      description="Crie a conta da empresa com os dados mínimos. O registo obrigatório é concluído depois do primeiro acesso."
      icon="i-lucide-building-2"
      variant="subtle"
    >
      <template #body>
        <div class="space-y-5">
          <UAlert
            v-if="error"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="error"
          />

          <CompanyProfilePublicForm
            ref="formRef"
            v-model="profile"
            :errors="fieldErrors"
            :course-options="courseOptions"
            :active-school-year="activeSchoolYear"
            :disabled="loading || optionsLoading"
          />
        </div>
      </template>
    </UPageCard>

    <UPageCard
      title="Segurança"
      description="Defina a palavra-passe para a nova conta da empresa."
      icon="i-lucide-shield-check"
      variant="subtle"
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
      <UButton label="Registar" :loading="loading" @click="submit" />
      <UButton to="/company/login" color="neutral" variant="ghost" label="Voltar ao acesso" />
    </div>
  </div>
</template>
