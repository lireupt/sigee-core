<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const items = computed(() => [
  {
    label: 'Diretores',
    icon: 'i-lucide-users',
    to: '/super-director/invites',
    active: route.path === '/super-director/invites'
  },
  {
    label: 'Empresas',
    icon: 'i-lucide-building-2',
    to: '/super-director/company-invites',
    active: route.path.startsWith('/super-director/company-invites')
  },
  {
    label: 'Estudantes',
    icon: 'i-lucide-graduation-cap',
    to: '/super-director/students/invites',
    active: route.path.startsWith('/super-director/students/invites') || route.path.startsWith('/super-director/invites/students')
  }
])
</script>

<template>
  <nav class="flex flex-wrap gap-2">
    <UButton
      v-for="item in items"
      :key="item.to"
      :label="item.label"
      :icon="item.icon"
      :to="item.to"
      :color="item.active ? 'primary' : 'neutral'"
      :variant="item.active ? 'soft' : 'outline'"
      size="sm"
    />
  </nav>
</template>
