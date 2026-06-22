<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { HttpError } from '../../lib/http'
import { useAuthStore } from '../../stores/auth'
import {
  fetchInstitutionProfile,
  summarizePlatformAdminError,
  updateInstitutionProfile,
  type InstitutionProfile
} from '../../utils/platformAdmin'
import { parseApiFormErrors } from '../../utils/apiForm'
import { loadSchoolBranding } from '../../utils/branding'
import { DEFAULT_LOGO_SRC, isDisplayableImageUrl, resolveImageUrl } from '../../utils/images'
import { getInstitutionConfig } from '../../composables/useInstitutionConfig'

const auth = useAuthStore()
const institutionState = getInstitutionConfig()

const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const fieldErrors = ref<Record<string, string>>({})

const form = reactive<InstitutionProfile>({
  institution_name: '',
  phone: '',
  institutional_email: '',
  address: '',
  logo_url: '',
  website: ''
})

const updatedAtLabel = computed(() => {
  if (!success.value) return ''
  return success.value
})

const logoPreviewUrl = computed(() => {
  const value = form.logo_url.trim()
  if (!value) return ''

  if (isDisplayableImageUrl(value)) {
    return resolveImageUrl(value, '')
  }

  return ''
})

const previewImageSrc = ref(DEFAULT_LOGO_SRC)

function syncPreviewImage() {
  previewImageSrc.value = logoPreviewUrl.value || DEFAULT_LOGO_SRC
}

function handlePreviewError() {
  previewImageSrc.value = DEFAULT_LOGO_SRC
}

watch(logoPreviewUrl, () => {
  syncPreviewImage()
}, { immediate: true })

function fieldError(name: keyof InstitutionProfile) {
  return fieldErrors.value[name] || ''
}

async function loadProfile() {
  if (!auth.state.accessToken) return

  loading.value = true
  error.value = ''
  success.value = ''
  fieldErrors.value = {}

  try {
    const profile = await fetchInstitutionProfile(auth.state.accessToken)
    form.institution_name = profile.institution_name || ''
    form.phone = profile.phone || ''
    form.institutional_email = profile.institutional_email || ''
    form.address = profile.address || ''
    form.logo_url = profile.logo_url || ''
    form.website = profile.website || ''
  } catch (caught) {
    error.value = summarizePlatformAdminError(caught, 'Não foi possível carregar o perfil institucional.')
  } finally {
    loading.value = false
  }
}

async function saveProfile() {
  if (!auth.state.accessToken) return

  saving.value = true
  error.value = ''
  success.value = ''
  fieldErrors.value = {}

  try {
    await updateInstitutionProfile(auth.state.accessToken, { ...form })
    await loadSchoolBranding(true)
    success.value = 'Perfil institucional atualizado com sucesso.'
  } catch (caught) {
    if (caught instanceof HttpError) {
      const parsed = parseApiFormErrors(caught.data, 'Não foi possível guardar o perfil institucional.')
      fieldErrors.value = parsed.fieldErrors
      error.value = parsed.formError
    } else {
      error.value = summarizePlatformAdminError(caught, 'Não foi possível guardar o perfil institucional.')
    }
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  await loadProfile()
})
</script>

<template>
  <UDashboardPanel id="admin-institution-profile">
    <template #header>
      <UDashboardNavbar title="Administração da plataforma">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-6">
        <UPageCard
          title="Perfil institucional"
          description="Dados base da escola ou agrupamento usados no sistema e no branding principal."
          icon="i-lucide-building-2"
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
                v-if="updatedAtLabel"
                color="success"
                variant="soft"
                icon="i-lucide-circle-check"
                :title="updatedAtLabel"
              />

              <div v-if="loading" class="text-sm text-toned">
                A carregar perfil institucional...
              </div>

              <div v-else class="grid gap-4 md:grid-cols-2">
                <UFormField
                  label="Nome da escola / agrupamento"
                  name="institution_name"
                  :error="fieldError('institution_name')"
                >
                  <UInput v-model="form.institution_name" placeholder="Agrupamento de Escolas ..." />
                </UFormField>

                <UFormField label="Telefone" name="phone" :error="fieldError('phone')">
                  <UInput v-model="form.phone" placeholder="+351 000 000 000" />
                </UFormField>

                <UFormField
                  label="Correio eletrónico institucional"
                  name="institutional_email"
                  :error="fieldError('institutional_email')"
                >
                  <UInput v-model="form.institutional_email" type="email" placeholder="geral@escola.pt" />
                </UFormField>

                <UFormField
                  label="Site"
                  name="website"
                  help="Campo opcional, útil para contactos institucionais."
                  :error="fieldError('website')"
                >
                  <UInput v-model="form.website" type="url" placeholder="https://www.escola.pt" />
                </UFormField>

                <UFormField
                  label="Morada"
                  name="address"
                  class="md:col-span-2"
                  :error="fieldError('address')"
                >
                  <UTextarea v-model="form.address" :rows="3" placeholder="Morada institucional" />
                </UFormField>

                <UFormField
                  label="URL do logótipo"
                  name="logo_url"
                  :error="fieldError('logo_url')"
                  help="Nesta fase o logótipo é configurado por URL. O campo já fica preparado para evoluir depois para upload."
                  class="md:col-span-2"
                >
                  <div class="space-y-3">
                    <UInput v-model="form.logo_url" type="url" placeholder="https://..." />

                    <div class="rounded-lg border border-default bg-muted/30 p-3">
                      <p class="text-xs text-toned">
                        Pré-visualização do logótipo
                      </p>

                      <div class="mt-2 flex min-h-20 items-center gap-3">
                        <img
                          :src="previewImageSrc"
                          :alt="`Logótipo ${institutionState.config.platform_name}`"
                          class="h-12 w-12 rounded-md border border-default bg-default object-contain p-1"
                          @error="handlePreviewError"
                        >

                        <div class="min-w-0 text-sm text-toned">
                          <p v-if="logoPreviewUrl" class="truncate">
                            O logótipo configurado será usado na navegação principal.
                          </p>
                          <p v-else>
                            Sem logótipo configurado. O sistema continuará a mostrar o logótipo atual por defeito.
                          </p>
                        </div>
                      </div>
                    </div>
                  </div>
                </UFormField>

                <div class="md:col-span-2 flex justify-end">
                  <UButton
                    label="Guardar perfil institucional"
                    icon="i-lucide-save"
                    :loading="saving"
                    @click="saveProfile"
                  />
                </div>
              </div>
            </div>
          </template>
        </UPageCard>
      </div>
    </template>
  </UDashboardPanel>
</template>
