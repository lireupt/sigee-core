<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  loading?: boolean
  loadingText?: string
  disabled?: boolean
  label?: string
  type?: 'button' | 'submit' | 'reset'
}>(), {
  loading: false,
  loadingText: undefined,
  disabled: false,
  label: undefined,
  type: 'button'
})

const displayLabel = computed(() => props.loading ? (props.loadingText || props.label) : props.label)
</script>

<template>
  <UButton
    v-bind="$attrs"
    :type="type"
    :label="displayLabel"
    :loading="loading"
    :disabled="disabled || loading"
  >
    <slot />
  </UButton>
</template>
