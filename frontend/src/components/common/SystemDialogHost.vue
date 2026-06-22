<script setup lang="ts">
import { useSystemDialog } from '../../composables/useSystemDialog'

const { dialog, confirmDisabled, cancelDialog, submitDialog } = useSystemDialog()
</script>

<template>
  <UModal
    v-model:open="dialog.open"
    :title="dialog.title"
    :description="dialog.description"
    :ui="{ content: 'sm:max-w-lg' }"
    @update:open="value => { if (!value) cancelDialog() }"
  >
    <template #body>
      <div class="space-y-4">
        <UAlert
          :color="dialog.color"
          variant="soft"
          :icon="dialog.icon"
          :title="dialog.title"
          :description="dialog.description"
        />

        <UFormField
          v-if="dialog.requireInput"
          :label="dialog.inputLabel || 'Motivo'"
          :error="dialog.inputError"
          required
        >
          <UTextarea
            v-model="dialog.inputValue"
            :rows="3"
            :placeholder="dialog.inputPlaceholder"
            class="w-full"
            autofocus
            @keydown.ctrl.enter.prevent="submitDialog"
            @keydown.meta.enter.prevent="submitDialog"
          />
        </UFormField>
      </div>
    </template>

    <template #footer>
      <div class="flex w-full justify-end gap-2">
        <UButton
          :label="dialog.cancelLabel"
          color="neutral"
          variant="outline"
          @click="cancelDialog"
        />
        <UButton
          :label="dialog.confirmLabel"
          :color="dialog.color"
          :icon="dialog.icon"
          :disabled="confirmDisabled"
          @click="submitDialog"
        />
      </div>
    </template>
  </UModal>
</template>
