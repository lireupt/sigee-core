<script setup lang="ts">
import GlobalLoadingOverlay from './components/common/GlobalLoadingOverlay.vue'
import SystemDialogHost from './components/common/SystemDialogHost.vue'
import ConsentRequiredModal from './components/consents/ConsentRequiredModal.vue'
import SessionWarningModal from './components/common/SessionWarningModal.vue'
import { ptPTLocale } from './utils/uiLocale'
import { useInactivityTimer } from './composables/useInactivityTimer'

useInactivityTimer()
</script>

<template>
  <Suspense>
    <UApp :locale="ptPTLocale">
      <RouterView />
      <ConsentRequiredModal />
      <SessionWarningModal />
      <SystemDialogHost />
      <GlobalLoadingOverlay />
    </UApp>
  </Suspense>
</template>
