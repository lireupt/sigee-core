<script setup lang="ts">
import { computed, useAttrs } from 'vue'

defineOptions({
  inheritAttrs: false
})

const props = withDefaults(defineProps<{
  label: string
  icon: string
  color?: 'primary' | 'secondary' | 'success' | 'info' | 'warning' | 'error' | 'neutral'
  variant?: 'solid' | 'outline' | 'soft' | 'subtle' | 'ghost' | 'link'
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl'
  disabled?: boolean
  loading?: boolean
  to?: string
}>(), {
  color: 'neutral',
  variant: 'ghost',
  size: 'sm',
  disabled: false,
  loading: false
})

defineEmits<{
  click: [event: MouseEvent]
}>()

const attrs = useAttrs()

const isDestructive = computed(() => {
  const normalizedLabel = props.label.toLowerCase()

  return props.icon.includes('trash')
    || normalizedLabel.includes('apagar')
    || normalizedLabel.includes('eliminar')
    || normalizedLabel.includes('remover')
})

const effectiveColor = computed(() => {
  if (props.color === 'neutral' && isDestructive.value) {
    return 'error'
  }

  return props.color === 'neutral' ? 'primary' : props.color
})

const colorClasses: Record<NonNullable<typeof props.color>, string> = {
  primary: 'text-primary hover:bg-primary/10 hover:text-primary focus-visible:ring-primary/40',
  secondary: 'text-secondary hover:bg-secondary/10 hover:text-secondary focus-visible:ring-secondary/40',
  success: 'text-success hover:bg-success/10 hover:text-success focus-visible:ring-success/40',
  info: 'text-info hover:bg-info/10 hover:text-info focus-visible:ring-info/40',
  warning: 'text-warning hover:bg-warning/10 hover:text-warning focus-visible:ring-warning/40',
  error: 'text-error hover:bg-error/10 hover:text-error focus-visible:ring-error/40',
  neutral: 'text-primary hover:bg-primary/10 hover:text-primary focus-visible:ring-primary/40'
}

const buttonClass = computed(() => [
  'size-9 rounded-md border border-default bg-default shadow-xs transition-colors focus-visible:ring-2',
  colorClasses[effectiveColor.value]
])

const buttonUi = {
  leadingIcon: 'size-5'
}
</script>

<template>
  <UTooltip :text="label">
    <UButton
      :icon="icon"
      :color="color"
      :variant="variant"
      :size="size"
      :class="buttonClass"
      :ui="buttonUi"
      :disabled="disabled"
      :loading="loading"
      :to="to"
      :aria-label="label"
      v-bind="attrs"
      @click="$emit('click', $event)"
    />
  </UTooltip>
</template>
