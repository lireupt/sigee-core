<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { HttpError } from '../../lib/http'
import {
  applyCompanyLookupToForm,
  createCompanyPublicProfileForm,
  lookupCompanyDataByNif,
  updateCompanyPublicRequestedCourses,
  updateCompanyPublicScalarField,
  type CompanyOnboardingCourseOption,
  type CompanyPublicProfileForm
} from '../../utils/companyPublic'

const props = withDefaults(defineProps<{
  modelValue: CompanyPublicProfileForm
  errors?: Record<string, string>
  courseOptions?: CompanyOnboardingCourseOption[]
  activeSchoolYear?: string
  disabled?: boolean
}>(), {
  errors: () => ({}),
  courseOptions: () => [],
  activeSchoolYear: '',
  disabled: false
})

const emit = defineEmits<{
  'update:modelValue': [value: CompanyPublicProfileForm]
}>()

const clientErrors = reactive<Record<string, string>>({})
const lookupLoading = ref(false)
const lookupNotice = ref('')
const lookupNoticeColor = ref<'primary' | 'warning'>('primary')
const autofilledSnapshot = ref<Partial<Record<'legal_name' | 'address_line' | 'postal_code' | 'city', string>>>({})
const coursePickerOpen = ref(false)
const courseSearch = ref('')

const form = computed(() => createCompanyPublicProfileForm(props.modelValue))
const canLookup = computed(() => /^\d{9}$/.test(String(form.value.vat_number || '').trim()))
const requestedCourseItems = computed(() =>
  props.courseOptions.map(course => ({
    id: course.id,
    label: course.code ? `${course.name} (${course.code})` : course.name,
    search: `${course.name} ${course.code || ''}`.trim()
  }))
)
const selectedRequestedCourses = computed(() =>
  requestedCourseItems.value.filter(item => form.value.requested_course_ids.includes(item.id))
)
const filteredRequestedCourseItems = computed(() => {
  const query = courseSearch.value.trim().toLowerCase()
  if (!query) return requestedCourseItems.value
  return requestedCourseItems.value.filter(item => item.search.toLowerCase().includes(query))
})
const selectedCoursesSummary = computed(() => {
  if (!form.value.requested_course_ids.length) {
    return 'Selecionar cursos preferidos'
  }
  if (form.value.requested_course_ids.length === 1) {
    return selectedRequestedCourses.value[0]?.label || '1 curso selecionado'
  }
  return `${form.value.requested_course_ids.length} cursos selecionados`
})

function updateForm(next: CompanyPublicProfileForm) {
  emit('update:modelValue', createCompanyPublicProfileForm(next))
}

function fieldError(field: string) {
  return clientErrors[field] || props.errors[field] || undefined
}

function setError(field: string, message = '') {
  if (!message) {
    delete clientErrors[field]
    return
  }

  clientErrors[field] = message
}

function isEmail(value: string) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value || '').trim())
}

function updateTextField(
  field: keyof Pick<
    CompanyPublicProfileForm,
    'vat_number' | 'legal_name' | 'address_line' | 'postal_code' | 'city' | 'company_email' | 'contact_name' | 'contact_email' | 'requested_areas'
  >,
  value: string | number
) {
  updateForm(
    updateCompanyPublicScalarField(
      form.value,
      field,
      String(value ?? ''),
      autofilledSnapshot.value
    )
  )
}

function toggleRequestedCourse(courseId: number) {
  const current = form.value.requested_course_ids
  const next = current.includes(courseId)
    ? current.filter(id => id !== courseId)
    : [...current, courseId]

  updateForm(updateCompanyPublicRequestedCourses(form.value, next))
}

function removeRequestedCourse(courseId: number) {
  updateForm(updateCompanyPublicRequestedCourses(form.value, form.value.requested_course_ids.filter(id => id !== courseId)))
}

function validate() {
  const requiredFields = ['vat_number', 'legal_name', 'address_line', 'postal_code', 'city', 'company_email', 'contact_name', 'contact_email'] as const

  for (const field of Object.keys(clientErrors)) {
    delete clientErrors[field]
  }

  for (const field of requiredFields) {
    if (!String(form.value[field] || '').trim()) {
      setError(field, 'Campo obrigatório.')
    }
  }

  if (form.value.vat_number && !/^\d{9}$/.test(form.value.vat_number)) {
    setError('vat_number', 'O NIF deve conter exatamente 9 dígitos.')
  }

  if (form.value.company_email && !isEmail(form.value.company_email)) {
    setError('company_email', 'Email inválido.')
  }

  if (form.value.contact_email && !isEmail(form.value.contact_email)) {
    setError('contact_email', 'Email inválido.')
  }

  return Object.keys(clientErrors).length === 0
}

async function lookupCompanyData() {
  lookupNotice.value = ''
  setError('vat_number', '')

  const nif = String(form.value.vat_number || '').trim()
  if (!/^\d{9}$/.test(nif)) {
    setError('vat_number', 'O NIF deve conter exatamente 9 dígitos.')
    return
  }

  lookupLoading.value = true

  try {
    const lookup = await lookupCompanyDataByNif(nif)
    const result = applyCompanyLookupToForm(form.value, lookup)
    autofilledSnapshot.value = result.autofilledSnapshot
    updateForm(result.form)
    lookupNoticeColor.value = 'primary'
    lookupNotice.value = result.notice
  } catch (caught) {
    updateForm(createCompanyPublicProfileForm({
      ...form.value,
      lookup_meta: {}
    }))

    lookupNoticeColor.value = 'warning'
    lookupNotice.value = caught instanceof HttpError
      ? caught.message || 'Não foi possível obter dados automáticos.'
      : 'Não foi possível obter dados automáticos.'
  } finally {
    lookupLoading.value = false
  }
}

defineExpose({ validate })
</script>

<template>
  <div class="space-y-5">
    <div class="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto]">
      <UFormField label="NIF" name="vat_number" required :error="fieldError('vat_number')">
        <UInput
          :model-value="form.vat_number"
          class="w-full"
          maxlength="9"
          placeholder="509999999"
          :disabled="disabled"
          @update:model-value="updateTextField('vat_number', $event)"
        />
      </UFormField>

      <div class="flex items-end">
        <UButton
          label="Preencher por NIF"
          color="neutral"
          variant="outline"
          :loading="lookupLoading"
          :disabled="disabled || !canLookup"
          @click="lookupCompanyData"
        />
      </div>
    </div>

    <UAlert
      v-if="lookupNotice"
      :color="lookupNoticeColor"
      variant="soft"
      icon="i-lucide-search-check"
      :title="lookupNotice"
    />

    <div class="grid gap-4 sm:grid-cols-2">
      <UFormField label="Nome legal da empresa" name="legal_name" required :error="fieldError('legal_name')">
        <UInput
          :model-value="form.legal_name"
          class="w-full"
          placeholder="Empresa Exemplo, Lda."
          :disabled="disabled"
          @update:model-value="updateTextField('legal_name', $event)"
        />
      </UFormField>

      <UFormField label="Email institucional" name="company_email" required :error="fieldError('company_email')">
        <UInput
          :model-value="form.company_email"
          type="email"
          class="w-full"
          placeholder="geral@empresa.pt"
          :disabled="disabled"
          @update:model-value="updateTextField('company_email', $event)"
        />
      </UFormField>

      <UFormField label="Morada" name="address_line" required :error="fieldError('address_line')">
        <UInput
          :model-value="form.address_line"
          class="w-full"
          placeholder="Rua Exemplo 10"
          :disabled="disabled"
          @update:model-value="updateTextField('address_line', $event)"
        />
      </UFormField>

      <UFormField label="Código postal" name="postal_code" required :error="fieldError('postal_code')">
        <UInput
          :model-value="form.postal_code"
          class="w-full"
          placeholder="1000-100"
          :disabled="disabled"
          @update:model-value="updateTextField('postal_code', $event)"
        />
      </UFormField>

      <UFormField label="Localidade" name="city" required :error="fieldError('city')">
        <UInput
          :model-value="form.city"
          class="w-full"
          placeholder="Lisboa"
          :disabled="disabled"
          @update:model-value="updateTextField('city', $event)"
        />
      </UFormField>

      <UFormField label="Nome do responsável" name="contact_name" required :error="fieldError('contact_name')">
        <UInput
          :model-value="form.contact_name"
          class="w-full"
          placeholder="Ana Silva"
          :disabled="disabled"
          @update:model-value="updateTextField('contact_name', $event)"
        />
      </UFormField>

      <UFormField label="Email do responsável" name="contact_email" required :error="fieldError('contact_email')">
        <UInput
          :model-value="form.contact_email"
          type="email"
          class="w-full"
          placeholder="ana.silva@empresa.pt"
          :disabled="disabled"
          @update:model-value="updateTextField('contact_email', $event)"
        />
      </UFormField>
    </div>

    <div class="space-y-4 rounded-2xl border border-default bg-elevated/20 p-4">
      <div class="space-y-1">
        <p class="text-sm font-medium text-highlighted">Preferências da empresa</p>
        <p class="text-sm text-toned">
          Pode indicar cursos e áreas de interesse. Estas escolhas são apenas preferências e serão revistas pela escola.
        </p>
        <p v-if="activeSchoolYear" class="text-xs text-toned">
          Contexto atual: {{ activeSchoolYear }}
        </p>
      </div>

      <UFormField
        label="Cursos preferidos"
        name="requested_course_ids"
        :help="form.requested_course_ids.length ? 'Pode escolher vários cursos. Estes cursos ficam apenas como preferência para análise da escola.' : 'Opcional. Pode escolher um ou vários cursos para os quais gostaria de receber oportunidades.'"
        :error="fieldError('requested_course_ids')"
      >
        <div class="space-y-3">
          <UPopover v-model:open="coursePickerOpen" :content="{ align: 'start', side: 'bottom' }">
            <UButton
              color="neutral"
              variant="outline"
              class="w-full justify-between"
              :disabled="disabled || !requestedCourseItems.length"
            >
              <span class="truncate text-left">{{ selectedCoursesSummary }}</span>

              <template #trailing>
                <UIcon
                  name="i-lucide-chevron-down"
                  class="size-4 shrink-0 text-dimmed transition-transform duration-200"
                  :class="{ 'rotate-180': coursePickerOpen }"
                />
              </template>
            </UButton>

            <template #content>
              <div class="w-[min(32rem,calc(100vw-3rem))] space-y-3 p-3">
                <UInput
                  v-model="courseSearch"
                  placeholder="Pesquisar curso ou sigla"
                  icon="i-lucide-search"
                  class="w-full"
                />

                <div class="max-h-72 space-y-1 overflow-y-auto">
                  <button
                    v-for="item in filteredRequestedCourseItems"
                    :key="item.id"
                    type="button"
                    class="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-elevated"
                    @click="toggleRequestedCourse(item.id)"
                  >
                    <input
                      type="checkbox"
                      class="h-4 w-4"
                      :checked="form.requested_course_ids.includes(item.id)"
                      tabindex="-1"
                      readonly
                    >
                    <span class="min-w-0 truncate">{{ item.label }}</span>
                  </button>

                  <div v-if="!filteredRequestedCourseItems.length" class="px-3 py-4 text-sm text-toned">
                    Nenhum curso corresponde à pesquisa.
                  </div>
                </div>

                <div class="flex justify-end">
                  <UButton label="Fechar" color="neutral" variant="ghost" @click="coursePickerOpen = false" />
                </div>
              </div>
            </template>
          </UPopover>
        </div>
      </UFormField>

      <div v-if="selectedRequestedCourses.length" class="space-y-2">
        <p class="text-xs font-medium uppercase tracking-wide text-toned">Selecionados</p>
        <div class="flex flex-wrap gap-2">
          <div
            v-for="course in selectedRequestedCourses"
            :key="course.id"
            class="inline-flex items-center gap-2 rounded-full bg-primary/10 px-3 py-1 text-sm text-primary"
          >
            <span>{{ course.label }}</span>
            <button
              type="button"
              class="rounded-full p-0.5 hover:bg-primary/15"
              :disabled="disabled"
              @click="removeRequestedCourse(course.id)"
            >
              <UIcon name="i-lucide-x" class="size-3.5" />
            </button>
          </div>
        </div>
      </div>

      <UFormField
        label="Áreas de interesse"
        name="requested_areas"
        help="Opcional. Indique áreas de atividade ou perfis profissionais relevantes."
        :error="fieldError('requested_areas')"
      >
        <UTextarea
          :model-value="form.requested_areas"
          :rows="3"
          placeholder="Ex.: Desenvolvimento web, suporte técnico, marketing digital"
          :disabled="disabled"
          @update:model-value="updateTextField('requested_areas', $event)"
        />
      </UFormField>
    </div>
  </div>
</template>
