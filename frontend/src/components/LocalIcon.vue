<script setup lang="ts">
import { computed, useAttrs } from 'vue'
import { resolveLocalIcon } from '../utils/icons'

defineOptions({
  inheritAttrs: false
})

const props = defineProps<{
  name: unknown
}>()

const attrs = useAttrs()
const iconComponent = computed(() => resolveLocalIcon(props.name))
</script>

<template>
  <component :is="iconComponent" v-if="iconComponent" v-bind="attrs" />
</template>
