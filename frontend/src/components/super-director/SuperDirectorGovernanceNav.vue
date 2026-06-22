<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

const items = computed(() => [
 {
 label: 'Áreas de responsabilidade',
 icon: 'i-lucide-workflow',
 value: 'groups',
 to: '/super-director/groups',
 active: route.path.startsWith('/super-director/groups')
 },
 {
 label: 'Diretores',
 icon: 'i-lucide-users',
 value: 'directors',
 to: '/super-director/director-assignments',
 active: route.path.startsWith('/super-director/director-assignments') || route.path.startsWith('/super-director/directors')
 },
 {
 label: 'Cursos',
 icon: 'i-lucide-book-open-text',
 value: 'courses',
 to: '/super-director/courses',
 active: route.path.startsWith('/super-director/courses')
 },
 {
 label: 'Turmas base',
 icon: 'i-lucide-list',
 value: 'class-groups',
 to: '/super-director/class-groups',
 active: route.path.startsWith('/super-director/class-groups')
 },
 {
 label: 'Turmas do ano letivo',
 icon: 'i-lucide-calendar-range',
 value: 'annual-class-groups',
 to: '/super-director/annual-class-groups',
 active: route.path.startsWith('/super-director/annual-class-groups')
 },
 {
 label: 'Documentos',
 icon: 'i-lucide-file-text',
 value: 'documents',
 to: '/super-director/document-templates',
 active: route.path.startsWith('/super-director/document-templates')
 },
 {
 label: 'Histórico',
 icon: 'i-lucide-history',
 value: 'history',
 to: '/super-director/student-history',
 active: route.path.startsWith('/super-director/student-history')
 }
])

const activeTab = computed({
 get() {
 return items.value.find(item => item.active)?.value || items.value[0]?.value || 'groups'
 },
 set(value: string) {
 const item = items.value.find(entry => entry.value === value)
 if (item && item.to !== route.path) {
 void router.push(item.to)
 }
 }
})

const tabsUi = {
 trigger: 'hover:data-[state=inactive]:not-disabled:bg-primary/10 hover:data-[state=inactive]:not-disabled:text-primary'
}
</script>

<template>
 <UTabs
 v-model="activeTab"
 :items="items"
 :content="false"
 :ui="tabsUi"
 class="w-full"
 />
</template>
