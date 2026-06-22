<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import type { CompanyProfileForm as CompanyProfileFormState } from '../../utils/companyArea'

const props = withDefaults(defineProps<{
  modelValue: CompanyProfileFormState
  errors?: Record<string, string>
  disabled?: boolean
  courseOptions?: Array<{ id: number, name: string, code?: string }>
  activeSchoolYear?: string
  lockIdentityFields?: boolean
}>(), {
  errors: () => ({}),
  disabled: false,
  courseOptions: () => [],
  activeSchoolYear: '',
  lockIdentityFields: false
})

const emit = defineEmits<{
  'update:modelValue': [value: CompanyProfileFormState]
}>()

const clientErrors = reactive<Record<string, string>>({})
const touchedFields = reactive<Record<string, boolean>>({})
const form = reactive<CompanyProfileFormState>({ ...props.modelValue })
const coursePickerOpen = ref(false)
const submitAttempted = ref(false)
const requiredFields: Array<keyof CompanyProfileFormState> = [
  'vat_number',
  'legal_name',
  'company_email',
  'address_line',
  'postal_code',
  'city',
  'contact_name',
  'contact_email',
  'contact_mobile'
]
const requestedCourseItems = computed(() =>
  props.courseOptions.map(course => ({
    id: course.id,
    label: course.code ? `${course.name} (${course.code})` : course.name
  }))
)

watch(() => props.modelValue, (next) => {
  Object.assign(form, next)
}, { deep: true })

watch(form, (next) => {
  emit('update:modelValue', { ...next })
  if (submitAttempted.value) {
    for (const field of requiredFields) {
      validateField(field)
    }
    validateField('vat_number')
    validateField('company_email')
    validateField('contact_email')
    return
  }

  for (const field of Object.keys(touchedFields)) {
    validateField(field as keyof CompanyProfileFormState)
  }
}, { deep: true })

function fieldError(field: string) {
  if (!touchedFields[field] && !submitAttempted.value && !props.errors[field]) {
    return undefined
  }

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

function validateField(field: keyof CompanyProfileFormState) {
  setError(field, '')

  const value = String(form[field] ?? '').trim()

  if (requiredFields.includes(field) && !value) {
    setError(field, 'Campo obrigatório.')
    return false
  }

  if (field === 'vat_number' && value && !/^\d{9}$/.test(value)) {
    setError('vat_number', 'O NIF deve conter exatamente 9 dígitos.')
    return false
  }

  if (field === 'company_email' && value && !isEmail(value)) {
    setError('company_email', 'Email inválido.')
    return false
  }

  if (field === 'contact_email' && value && !isEmail(value)) {
    setError('contact_email', 'Email inválido.')
    return false
  }

  return true
}

function touchField(field: keyof CompanyProfileFormState) {
  touchedFields[field] = true
  validateField(field)
}

function validate() {
  submitAttempted.value = true

  for (const field of Object.keys(clientErrors)) {
    delete clientErrors[field]
  }

  const fieldsToValidate: Array<keyof CompanyProfileFormState> = [
    ...requiredFields,
    'contact_email',
    'company_email',
    'vat_number'
  ]

  fieldsToValidate.forEach((field) => {
    validateField(field)
  })

  return Object.keys(clientErrors).length === 0
}

function toggleRequestedCourse(courseId: number) {
  if (form.requested_course_ids.includes(courseId)) {
    form.requested_course_ids = form.requested_course_ids.filter(item => item !== courseId)
    return
  }

  form.requested_course_ids = [...form.requested_course_ids, courseId]
}

defineExpose({ validate })
</script>

<template>
  <div class="space-y-6">
    <UPageCard
      title="Informação da empresa"
      description="Campos obrigatórios para concluir o registo e preparar a validação."
      icon="i-lucide-building-2"
      variant="subtle"
    >
      <template #body>
        <div class="grid gap-4 sm:grid-cols-2">
          <UFormField
            label="NIF"
            name="vat_number"
            required
            :help="lockIdentityFields ? 'Identificador registado da empresa. Para correção, contacte a escola.' : undefined"
            :error="fieldError('vat_number')"
          >
            <UInput v-model="form.vat_number" class="w-full" maxlength="9" placeholder="509999999" :disabled="disabled || lockIdentityFields" @blur="touchField('vat_number')" />
          </UFormField>
          <UFormField
            label="Nome legal da empresa"
            name="legal_name"
            required
            :help="lockIdentityFields ? 'Nome legal validado. Alterações exigem revisão da escola.' : undefined"
            :error="fieldError('legal_name')"
          >
            <UInput v-model="form.legal_name" class="w-full" placeholder="Empresa Exemplo, Lda." :disabled="disabled || lockIdentityFields" @blur="touchField('legal_name')" />
          </UFormField>
          <UFormField label="Nome comercial" name="trade_name" :error="fieldError('trade_name')">
            <UInput v-model="form.trade_name" class="w-full" placeholder="Marca Exemplo" :disabled="disabled" @blur="touchField('trade_name')" />
          </UFormField>
          <UFormField label="Correio eletrónico institucional" name="company_email" required :error="fieldError('company_email')">
            <UInput v-model="form.company_email" type="email" class="w-full" placeholder="geral@empresa.pt" :disabled="disabled" @blur="touchField('company_email')" />
          </UFormField>
          <UFormField label="Telefone" name="phone" :error="fieldError('phone')">
            <UInput v-model="form.phone" class="w-full" placeholder="220 000 000" :disabled="disabled" @blur="touchField('phone')" />
          </UFormField>
          <UFormField label="Telemóvel" name="mobile" :error="fieldError('mobile')">
            <UInput v-model="form.mobile" class="w-full" placeholder="910 000 000" :disabled="disabled" @blur="touchField('mobile')" />
          </UFormField>
          <UFormField label="Site" name="website" :error="fieldError('website')">
            <UInput v-model="form.website" class="w-full" placeholder="https://www.empresa.pt" :disabled="disabled" @blur="touchField('website')" />
          </UFormField>
        </div>
      </template>
    </UPageCard>

    <UPageCard
      title="Informação do responsável"
      description="Contacto principal da empresa para o processo de estágio."
      icon="i-lucide-user-round"
      variant="subtle"
    >
      <template #body>
        <div class="grid gap-4 sm:grid-cols-2">
          <UFormField label="Nome" name="contact_name" required :error="fieldError('contact_name')">
            <UInput v-model="form.contact_name" class="w-full" placeholder="Ana Silva" :disabled="disabled" @blur="touchField('contact_name')" />
          </UFormField>
          <UFormField label="Cargo/Função" name="contact_role" :error="fieldError('contact_role')">
            <UInput v-model="form.contact_role" class="w-full" placeholder="Responsável de RH" :disabled="disabled" @blur="touchField('contact_role')" />
          </UFormField>
          <UFormField label="Correio eletrónico do responsável" name="contact_email" required :error="fieldError('contact_email')">
            <UInput v-model="form.contact_email" type="email" class="w-full" placeholder="ana.silva@empresa.pt" :disabled="disabled" @blur="touchField('contact_email')" />
          </UFormField>
          <UFormField label="Telemóvel do responsável" name="contact_mobile" required :error="fieldError('contact_mobile')">
            <UInput v-model="form.contact_mobile" class="w-full" placeholder="930 000 000" :disabled="disabled" @blur="touchField('contact_mobile')" />
          </UFormField>
        </div>
      </template>
    </UPageCard>

    <UPageCard
      title="Localização"
      description="Morada e localização principal da empresa."
      icon="i-lucide-map-pinned"
      variant="subtle"
    >
      <template #body>
        <div class="grid gap-4 sm:grid-cols-2">
          <UFormField label="Morada" name="address_line" required :error="fieldError('address_line')">
            <UInput v-model="form.address_line" class="w-full" placeholder="Rua Exemplo, 123" :disabled="disabled" @blur="touchField('address_line')" />
          </UFormField>
          <UFormField label="Código postal" name="postal_code" required :error="fieldError('postal_code')">
            <UInput v-model="form.postal_code" class="w-full" placeholder="1000-000" :disabled="disabled" @blur="touchField('postal_code')" />
          </UFormField>
          <UFormField label="Localidade" name="city" required :error="fieldError('city')">
            <UInput v-model="form.city" class="w-full" placeholder="Lisboa" :disabled="disabled" @blur="touchField('city')" />
          </UFormField>
        </div>
      </template>
    </UPageCard>

    <UPageCard
      title="Informação adicional"
      description="Preferências da empresa e contexto complementar."
      icon="i-lucide-file-text"
      variant="subtle"
    >
      <template #body>
        <div class="space-y-4">
          <UFormField
            label="Cursos preferidos"
            name="requested_course_ids"
            :help="form.requested_course_ids.length ? 'Estas escolhas são apenas preferências da empresa. Não correspondem a cursos autorizados.' : 'Opcional. Pode indicar um ou vários cursos preferidos para análise da escola.'"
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
                  <span class="truncate text-left">
                    {{ form.requested_course_ids.length ? `${form.requested_course_ids.length} cursos selecionados` : 'Selecionar cursos preferidos' }}
                  </span>
                </UButton>

                <template #content>
                  <div class="w-[min(32rem,calc(100vw-3rem))] p-3">
                    <div class="max-h-72 space-y-1 overflow-y-auto pr-1">
                      <button
                        v-for="item in requestedCourseItems"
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
                    </div>
                  </div>
                </template>
              </UPopover>

              <div v-if="form.requested_course_ids.length" class="flex flex-wrap gap-2">
                <UBadge
                  v-for="item in requestedCourseItems.filter(course => form.requested_course_ids.includes(course.id))"
                  :key="item.id"
                  color="neutral"
                  variant="soft"
                  :label="item.label"
                />
              </div>
              <p v-if="activeSchoolYear" class="text-xs text-toned">
                Contexto atual: {{ activeSchoolYear }}
              </p>
            </div>
          </UFormField>

          <UFormField label="Áreas de interesse" name="requested_areas" :error="fieldError('requested_areas')">
            <UTextarea
              v-model="form.requested_areas"
              class="w-full"
              :rows="3"
              autoresize
              placeholder="Ex.: informática, multimédia, apoio técnico."
              :disabled="disabled"
              @blur="touchField('requested_areas')"
            />
          </UFormField>

          <UFormField label="Descrição" name="description" :error="fieldError('description')">
            <UTextarea
              v-model="form.description"
              class="w-full"
              :rows="4"
              autoresize
              placeholder="Breve descrição da empresa e do contexto de estágio."
              :disabled="disabled"
              @blur="touchField('description')"
            />
          </UFormField>
        </div>
      </template>
    </UPageCard>
  </div>
</template>
