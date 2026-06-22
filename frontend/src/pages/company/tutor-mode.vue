<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import {
  fetchCompanyLocationsList,
  fetchCompanySettings,
  fetchCompanyTutorInvites,
  fetchCompanyTutorsList,
  updateCompanySettings,
  type CompanyLocationSummary,
  type CompanyTutorInvite,
  type CompanyTutorSummary
} from '../../utils/companyArea'

const auth = useAuthStore()
const { confirmAction } = useSystemDialog()

const loading = ref(true)
const error = ref('')
const usesTutors = ref(false)
const tutorsCount = ref(0)
const activeTutorsCount = ref(0)
const locationsCount = ref(0)
const activeLocationsCount = ref(0)
const pendingInvitesCount = ref(0)
const modeChanging = ref(false)
const modeActionError = ref('')
const modeActionSuccess = ref('')

const operationalRows = computed(() => [
  {
    label: 'Tutores ativos',
    value: activeTutorsCount.value,
    description: `${tutorsCount.value} tutor(es) registado(s)`
  },
  {
    label: 'Unidades ativas',
    value: activeLocationsCount.value,
    description: `${locationsCount.value} unidade(s) registado(s)`
  },
  {
    label: 'Convites pendentes',
    value: pendingInvitesCount.value,
    description: 'Aguardam aceitação'
  }
])
const managementLinks = [
  {
    label: 'Tutores',
    description: 'Gerir contas e atribuições',
    icon: 'i-lucide-users',
    to: '/company/tutors'
  },
  {
    label: 'Unidades',
    description: 'Organizar locais de estágio',
    icon: 'i-lucide-building-2',
    to: '/company/locations'
  },
  {
    label: 'Convites',
    description: 'Acompanhar convites enviados',
    icon: 'i-lucide-mail-plus',
    to: '/company/tutor-invites'
  }
]

async function loadTutorMode() {
  loading.value = true
  error.value = ''
  modeActionError.value = ''

  try {
    if (!auth.state.accessToken) {
      error.value = 'Sessão inválida.'
      return
    }

    const settings = await fetchCompanySettings(auth.state.accessToken)
    usesTutors.value = settings.uses_tutors === true

    if (!usesTutors.value) {
      tutorsCount.value = 0
      activeTutorsCount.value = 0
      locationsCount.value = 0
      activeLocationsCount.value = 0
      pendingInvitesCount.value = 0
      return
    }

    const [tutors, locations, invites] = await Promise.all([
      fetchCompanyTutorsList(auth.state.accessToken),
      fetchCompanyLocationsList(auth.state.accessToken),
      fetchCompanyTutorInvites(auth.state.accessToken)
    ])

    tutorsCount.value = tutors.length
    activeTutorsCount.value = tutors.filter((t: CompanyTutorSummary) => t.is_active !== false).length
    locationsCount.value = locations.length
    activeLocationsCount.value = locations.filter((l: CompanyLocationSummary) => l.is_active !== false).length
    pendingInvitesCount.value = invites.filter((invite: CompanyTutorInvite) => (invite.status || '').toLowerCase() === 'pending').length
  } catch (caught) {
    error.value = extractApiErrorMessage(caught, 'Não foi possível carregar o modo tutor.')
  } finally {
    loading.value = false
  }
}

async function changeTutorMode(enabled: boolean) {
  if (!auth.state.accessToken || modeChanging.value) return

  const confirmed = await confirmAction({
    title: enabled ? 'Ativar modo tutor?' : 'Desativar modo tutor?',
    description: enabled
      ? 'A empresa passa a poder criar unidades, convidar tutores e atribuir estágios a tutores.'
      : 'A empresa deixa de usar tutores para novas operações. Se existirem estágios ativos com tutor atribuído, a plataforma pode impedir esta alteração.',
    confirmLabel: enabled ? 'Ativar modo tutor' : 'Desativar modo tutor',
    color: enabled ? 'primary' : 'warning',
    icon: enabled ? 'i-lucide-toggle-right' : 'i-lucide-toggle-left'
  })
  if (!confirmed) return

  modeChanging.value = true
  modeActionError.value = ''
  modeActionSuccess.value = ''

  try {
    const settings = await updateCompanySettings({ uses_tutors: enabled }, auth.state.accessToken)
    usesTutors.value = settings.uses_tutors === true
    modeActionSuccess.value = enabled
      ? 'Modo tutor ativado. Já pode gerir tutores, unidades e convites.'
      : 'Modo tutor desativado.'
    window.dispatchEvent(new Event('company-settings-updated'))
    await loadTutorMode()
  } catch (caught) {
    modeActionError.value = extractApiErrorMessage(
      caught,
      enabled ? 'Não foi possível ativar o modo tutor.' : 'Não foi possível desativar o modo tutor.'
    )
  } finally {
    modeChanging.value = false
  }
}

onMounted(loadTutorMode)
</script>

<template>
  <UDashboardPanel id="company-tutor-mode">
    <template #header>
      <UDashboardNavbar title="Modo tutor">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-4">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div class="space-y-1">
            <h1 class="text-2xl font-semibold text-highlighted">Modo tutor</h1>
            <p class="text-sm text-toned">
              Configure a delegação do acompanhamento diário dos estagiários para tutores da empresa.
            </p>
          </div>
          <UButton
            label="Atualizar"
            color="neutral"
            variant="outline"
            icon="i-lucide-rotate-ccw"
            :loading="loading"
            class="w-fit"
            @click="loadTutorMode"
          />
        </div>

        <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-sm text-toned">
          A carregar modo tutor...
        </div>

        <template v-else>
          <UAlert
            v-if="error"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="error"
          />

          <UAlert
            v-if="modeActionError"
            color="error"
            variant="soft"
            icon="i-lucide-circle-alert"
            :title="modeActionError"
          />

          <UAlert
            v-if="modeActionSuccess"
            color="success"
            variant="soft"
            icon="i-lucide-circle-check"
            :title="modeActionSuccess"
          />

          <section class="rounded-xl border border-default bg-white p-5 shadow-sm dark:bg-gray-950">
            <div class="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
              <div class="space-y-2">
                <div class="flex flex-wrap items-center gap-3">
                  <h2 class="text-base font-semibold text-highlighted">Tutoria</h2>
                  <UBadge :color="usesTutors ? 'success' : 'neutral'" variant="subtle">
                    {{ usesTutors ? 'Ativa' : 'Inativa' }}
                  </UBadge>
                </div>
                <p class="max-w-3xl text-sm leading-6 text-toned">
                  Quando ativo, a empresa pode criar unidades, convidar tutores e atribuir estágios a tutores.
                  Os tutores acompanham o dia a dia e validam sumários; a empresa mantém a supervisão institucional.
                </p>
              </div>

              <UButton
                v-if="!usesTutors"
                label="Ativar modo tutor"
                icon="i-lucide-toggle-right"
                :loading="modeChanging"
                class="w-fit"
                @click="changeTutorMode(true)"
              />
              <UButton
                v-else
                label="Desativar modo tutor"
                color="warning"
                variant="soft"
                icon="i-lucide-toggle-left"
                :loading="modeChanging"
                class="w-fit"
                @click="changeTutorMode(false)"
              />
            </div>

            <div v-if="usesTutors" class="mt-6 grid gap-3 md:grid-cols-3">
              <div
                v-for="item in operationalRows"
                :key="item.label"
                class="rounded-lg border border-default bg-elevated/30 px-4 py-3"
              >
                <p class="text-sm font-medium text-highlighted">{{ item.label }}</p>
                <p class="mt-2 text-3xl font-semibold text-highlighted">{{ item.value }}</p>
                <p class="mt-1 text-xs text-toned">{{ item.description }}</p>
              </div>
            </div>

            <div v-if="usesTutors" class="mt-6 rounded-lg bg-elevated/60 p-1">
              <div class="grid gap-1 md:grid-cols-3">
                <UButton
                  v-for="link in managementLinks"
                  :key="link.to"
                  :to="link.to"
                  color="neutral"
                  variant="ghost"
                  class="justify-center gap-3 px-4 py-3 text-toned hover:bg-primary hover:text-white"
                >
                  <UIcon :name="link.icon" class="size-5" />
                  <span class="text-left">
                    <span class="block text-sm font-medium">{{ link.label }}</span>
                    <span class="block text-xs opacity-80">{{ link.description }}</span>
                  </span>
                </UButton>
              </div>
            </div>
          </section>
        </template>
      </div>
    </template>
  </UDashboardPanel>
</template>
