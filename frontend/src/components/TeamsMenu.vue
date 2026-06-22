<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '../stores/auth'
import { getSchoolBranding, loadSchoolBranding } from '../utils/branding'
import { resolvePostLoginPath } from '../utils/identity'
import { DEFAULT_LOGO_SRC, resolveImageUrl } from '../utils/images'

defineProps<{
  collapsed?: boolean
}>()

const auth = useAuthStore()
const branding = getSchoolBranding()
const logoSrc = ref(DEFAULT_LOGO_SRC)
const homeTarget = computed(() =>
  resolvePostLoginPath({
    selectedContext: auth.state.selectedContext,
    role: auth.state.role,
    actualRole: auth.state.actualRole
  })
)

watch(
  () => branding.logoUrl,
  (value) => {
    logoSrc.value = resolveImageUrl(value, DEFAULT_LOGO_SRC)
  },
  { immediate: true }
)

function handleLogoError() {
  logoSrc.value = DEFAULT_LOGO_SRC
}

onMounted(() => {
  void loadSchoolBranding()
})
</script>

<template>
  <RouterLink
    :to="homeTarget"
    class="flex w-full items-center gap-3 rounded-xl px-2 py-2 transition-colors hover:bg-elevated/60"
    :class="collapsed ? 'justify-center' : ''"
  >
    <div class="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-2xl border border-default bg-default">
      <img
        v-if="logoSrc"
        :src="logoSrc"
        :alt="`Logótipo ${branding.platformName}`"
        class="size-7 object-contain"
        @error="handleLogoError"
      >
      <img
        v-else
        :src="DEFAULT_LOGO_SRC"
        alt="Logótipo da plataforma"
        class="size-7 object-contain opacity-90"
      >
    </div>

    <div v-if="!collapsed" class="min-w-0">
      <p class="truncate text-sm font-semibold text-highlighted">
        {{ branding.platformName }}
      </p>
      <p class="truncate text-xs text-muted">
        {{ branding.schoolName }}
      </p>
    </div>
  </RouterLink>
</template>
