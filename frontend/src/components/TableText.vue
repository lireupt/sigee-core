<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  value?: string | number | null
  fallback?: string
  muted?: boolean
}>(), {
  fallback: '—',
  muted: false
})

const label = computed(() => {
  const value = props.value
  if (value === null || value === undefined || value === '') return props.fallback
  return String(value)
})

const title = computed(() => label.value === props.fallback ? undefined : label.value)
</script>

<template>
  <span
    class="block max-w-full truncate"
    :class="muted ? 'text-toned' : undefined"
    :title="title"
  >
    {{ label }}
  </span>
</template>
