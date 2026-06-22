<script setup lang="ts">
export type CompanyLocationFormState = {
  name: string
  address_line: string
  postal_code: string
  city: string
  phone: string
  email: string
  notes: string
}

const props = withDefaults(defineProps<{
  modelValue: CompanyLocationFormState
  disabled?: boolean
  errors?: Partial<Record<keyof CompanyLocationFormState, string>>
  submitLabel: string
  submitIcon?: string
  submitLoading?: boolean
  warning?: string
}>(), {
  disabled: false,
  errors: () => ({}),
  submitIcon: 'i-lucide-building-2',
  submitLoading: false,
  warning: ''
})

const emit = defineEmits<{
  'update:modelValue': [value: CompanyLocationFormState]
  submit: []
  cancel: []
}>()

function updateField(field: keyof CompanyLocationFormState, value: string) {
  emit('update:modelValue', {
    ...props.modelValue,
    [field]: value
  })
}
</script>

<template>
  <form class="space-y-4" @submit.prevent="emit('submit')">
    <UAlert
      v-if="warning"
      color="warning"
      variant="soft"
      icon="i-lucide-triangle-alert"
      :title="warning"
    />

    <UFormField label="Nome" required :error="errors.name">
      <UInput
        :model-value="modelValue.name"
        placeholder="Por exemplo, Empresa Exemplo"
        :disabled="disabled"
        @update:model-value="updateField('name', String($event || ''))"
      />
    </UFormField>

    <UFormField label="Morada" :error="errors.address_line">
      <UInput
        :model-value="modelValue.address_line"
        placeholder="Rua e número"
        :disabled="disabled"
        @update:model-value="updateField('address_line', String($event || ''))"
      />
    </UFormField>

    <div class="grid gap-3 md:grid-cols-2">
      <UFormField label="Código postal" :error="errors.postal_code">
        <UInput
          :model-value="modelValue.postal_code"
          placeholder="0000-000"
          :disabled="disabled"
          @update:model-value="updateField('postal_code', String($event || ''))"
        />
      </UFormField>
      <UFormField label="Localidade" :error="errors.city">
        <UInput
          :model-value="modelValue.city"
          placeholder="Cidade"
          :disabled="disabled"
          @update:model-value="updateField('city', String($event || ''))"
        />
      </UFormField>
      <UFormField label="Telefone" :error="errors.phone">
        <UInput
          :model-value="modelValue.phone"
          placeholder="Opcional"
          :disabled="disabled"
          @update:model-value="updateField('phone', String($event || ''))"
        />
      </UFormField>
      <UFormField label="Email" :error="errors.email">
        <UInput
          :model-value="modelValue.email"
          type="email"
          placeholder="Opcional"
          :disabled="disabled"
          @update:model-value="updateField('email', String($event || ''))"
        />
      </UFormField>
    </div>

    <UFormField label="Notas" :error="errors.notes">
      <UTextarea
        :model-value="modelValue.notes"
        :rows="3"
        placeholder="Notas internas sobre acesso, contacto ou funcionamento da unidade"
        :disabled="disabled"
        @update:model-value="updateField('notes', String($event || ''))"
      />
    </UFormField>

    <div class="flex justify-end gap-2">
      <UButton
        label="Cancelar"
        color="neutral"
        variant="outline"
        :disabled="disabled"
        @click="emit('cancel')"
      />
      <UButton
        type="submit"
        :label="submitLabel"
        :icon="submitIcon"
        :loading="submitLoading"
        :disabled="disabled"
      />
    </div>
  </form>
</template>
