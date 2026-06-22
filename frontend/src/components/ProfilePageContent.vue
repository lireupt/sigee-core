<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { resolvePostLoginPath } from '../utils/identity'
import AdultConsentsSection from './consents/AdultConsentsSection.vue'
import StudentGuardianStatusCard from './consents/StudentGuardianStatusCard.vue'

const auth = useAuthStore()
const router = useRouter()
const syncingContextDetails = ref(false)
const contextSyncError = ref('')
const contextActionError = ref('')
const switchingContextCode = ref('')

const identityTypeLabelMap: Record<string, string> = {
 school_staff: 'Equipa escolar',
 company: 'Empresa',
 student: 'Aluno',
 platform_admin: 'Administração da plataforma'
}

const accountOrigin = computed(() => {
 if (auth.appRole.value === 'company') {
 return 'Conta empresa'
 }

 if (auth.state.picture) {
 return 'Google'
 }

 return 'Sessão autenticada'
})

const organizationLabel = computed(() => auth.state.companyName || 'Não definida')
const identityTypeLabel = computed(() => {
 const code = auth.state.identityType || ''
 return identityTypeLabelMap[code] || code || 'Não disponível'
})
const activeContextLabel = computed(() => {
 const entry = auth.selectedContextEntry.value

 if (!entry) {
 return 'Sem contexto selecionável'
 }

 return contextOptionLabel(entry.code, entry.label || entry.code)
})
const activeScopeYear = computed(() => auth.state.contextScopeSummary?.school_year || 'Sem ano ativo')
const activeScopeRows = computed(() => {
 const summary = auth.state.contextScopeSummary

 if (!summary) {
 return []
 }

 const rows: Array<{ label: string, value: string }> = []

 if (Array.isArray(summary.course_ids) && summary.course_ids.length) {
 rows.push({
 label: 'Cursos associados',
 value: String(summary.course_ids.length)
 })
 }

 if (Array.isArray(summary.group_ids) && summary.group_ids.length) {
 rows.push({
 label: 'Turmas associadas',
 value: String(summary.group_ids.length)
 })
 }

 if (summary.has_scope === true && !rows.length) {
 rows.push({
 label: 'Área associada',
 value: 'Definida'
 })
 }

 return rows
})
const contextOptions = computed(() => {
 const items = auth.state.allowedContexts || []

 if (!items.length) {
 return []
 }

 return items.map(item => ({
 code: item.code,
 label: contextOptionLabel(item.code, item.label || item.code),
 defaultRoute: item.defaultRoute,
 active: item.code === auth.state.selectedContext
 }))
})
const isStudent = computed(() => auth.appRole.value === 'student')

const studentProfileRows = computed(() => [
 { label: 'Nome', value: auth.displayName.value },
 { label: 'Email', value: auth.state.userEmail ?? 'Não disponível' },
 { label: 'Perfil ativo', value: auth.roleLabel.value },
 { label: 'Origem da conta', value: accountOrigin.value }
])

const identityRows = computed(() => [
 { label: 'Tipo de identidade', value: identityTypeLabel.value },
 { label: 'Organização', value: organizationLabel.value }
])

function contextOptionLabel(code: string | null | undefined, fallback: string) {
 const normalized = String(code || '').trim().toLowerCase()

 if (normalized === 'director' || normalized === 'course_director') {
 return 'Diretor de Curso'
 }

 if (normalized === 'super_director') {
 return 'Super Diretor'
 }

 return fallback
}

async function applySelectedContext(value: string | null) {
 const nextValue = String(value || '').trim().toLowerCase()

 if (!nextValue || nextValue === auth.state.selectedContext || switchingContextCode.value) {
 return
 }

 switchingContextCode.value = nextValue
 contextActionError.value = ''

 try {
 const changed = await auth.setSelectedContext(nextValue)

 if (!changed) {
 contextActionError.value = 'Não foi possível selecionar este contexto.'
 return
 }

 const selected = contextOptions.value.find(entry => entry.code === nextValue)
 const fallbackRoute = resolvePostLoginPath({
 selectedContext: nextValue,
 role: auth.state.role,
 actualRole: auth.state.actualRole
 })

 await router.replace(selected?.defaultRoute || fallbackRoute)
 } catch (error) {
 contextActionError.value = error instanceof Error
 ? error.message
 : 'Não foi possível alternar o contexto.'
 } finally {
 switchingContextCode.value = ''
 }
}

async function refreshProfileIdentity() {
 if (!auth.isAuthenticated.value || !auth.state.accessToken || syncingContextDetails.value) {
 return
 }

 syncingContextDetails.value = true
 contextSyncError.value = ''

 try {
 await auth.syncIdentity({ force: true })
 } catch (error) {
 contextSyncError.value = error instanceof Error
 ? error.message
 : 'Não foi possível atualizar o contexto atual.'
 } finally {
 syncingContextDetails.value = false
 }
}

onMounted(() => {
 void refreshProfileIdentity()
})

watch(
 () => auth.state.selectedContext,
 (nextValue, previousValue) => {
 if (!nextValue || nextValue === previousValue) {
 return
 }

 void refreshProfileIdentity()
 }
)
</script>

<template>
  <UDashboardPanel id="profile">
    <template #header>
      <UDashboardNavbar title="Perfil">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div v-if="isStudent" class="space-y-6">
        <UPageCard
          title="Perfil do aluno"
          description="Informação principal da conta autenticada."
          variant="subtle"
        >
          <template #body>
            <div class="flex flex-col gap-6">
              <div class="flex items-center gap-4">
                <UAvatar
                  :src="auth.state.picture ?? undefined"
                  :alt="auth.displayName.value"
                  icon="i-lucide-user-round"
                  size="3xl"
                />

                <div class="min-w-0">
                  <p class="truncate text-lg font-semibold text-highlighted">
                    {{ auth.displayName.value }}
                  </p>
                  <p class="truncate text-sm text-muted">
                    {{ auth.state.userEmail ?? 'Sem email disponível' }}
                  </p>
                </div>
              </div>

              <div class="grid gap-4 sm:grid-cols-2">
                <div
                  v-for="row in studentProfileRows"
                  :key="row.label"
                  class="rounded-2xl border border-default bg-default px-4 py-3"
                >
                  <p class="text-xs uppercase tracking-wide text-muted">
                    {{ row.label }}
                  </p>
                  <p class="mt-1 text-sm font-medium text-highlighted">
                    {{ row.value }}
                  </p>
                </div>
              </div>
            </div>
          </template>
        </UPageCard>

        <UPageCard
          title="Ações rápidas"
          description="Aceda rapidamente às áreas principais do estágio."
          variant="outline"
        >
          <template #footer>
            <div class="flex flex-wrap gap-3">
              <UButton to="/student/dashboard" label="Abrir painel" />
              <UButton
                to="/student/daily-log"
                label="Abrir diário"
                color="neutral"
                variant="outline"
              />
              <UButton
                to="/student/daily-summary-report"
                label="Abrir mapa final"
                color="neutral"
                variant="outline"
              />
              <UButton
                to="/student/assignments"
                label="Abrir propostas"
                color="neutral"
                variant="outline"
              />
            </div>
          </template>
        </UPageCard>

        <StudentGuardianStatusCard />
      </div>

      <div v-else class="space-y-6">
        <div>
          <h1 class="text-2xl font-semibold text-highlighted">
            Perfil
          </h1>
          <p class="mt-1 text-sm text-muted">
            Consulte os seus dados e o contexto de acesso ativo.
          </p>
        </div>

        <div class="grid gap-6 xl:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
          <UPageCard variant="subtle">
            <template #body>
              <div class="flex flex-col items-center gap-5 text-center sm:flex-row sm:items-start sm:text-left">
                <UAvatar
                  :src="auth.state.picture ?? undefined"
                  :alt="auth.displayName.value"
                  icon="i-lucide-user-round"
                  size="3xl"
                />

                <div class="min-w-0 flex-1 space-y-4">
                  <div class="min-w-0">
                    <p class="truncate text-xl font-semibold text-highlighted">
                      {{ auth.displayName.value }}
                    </p>
                    <p class="truncate text-sm text-muted">
                      {{ auth.state.userEmail ?? 'Sem email disponível' }}
                    </p>
                  </div>

                  <div class="flex flex-wrap justify-center gap-2 sm:justify-start">
                    <UBadge color="primary" variant="soft">
                      {{ auth.roleLabel.value }}
                    </UBadge>
                    <UBadge color="neutral" variant="subtle">
                      {{ accountOrigin }}
                    </UBadge>
                  </div>

                  <div class="grid gap-3 sm:grid-cols-2">
                    <div
                      v-for="row in identityRows"
                      :key="row.label"
                      class="rounded-xl border border-default bg-default/70 px-4 py-3"
                    >
                      <p class="text-xs uppercase text-muted">
                        {{ row.label }}
                      </p>
                      <p
                        class="mt-1 text-sm font-medium"
                        :class="row.value === 'Não definida' ? 'text-muted' : 'text-highlighted'"
                      >
                        {{ row.value }}
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            </template>
          </UPageCard>

          <div class="space-y-6">
            <UPageCard
              title="Contexto ativo"
              variant="subtle"
            >
              <template #body>
                <div class="space-y-4">
                  <div class="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p class="text-xs uppercase text-muted">
                        Perfil ativo
                      </p>
                      <p class="mt-1 text-lg font-semibold text-highlighted">
                        {{ activeContextLabel }}
                      </p>
                    </div>

                    <UBadge color="success" variant="soft" icon="i-lucide-check">
                      Ativo
                    </UBadge>
                  </div>

                  <div class="grid gap-3 sm:grid-cols-2">
                    <div class="rounded-xl border border-default bg-default/70 px-4 py-3">
                      <p class="text-xs uppercase text-muted">
                        Ano letivo ativo
                      </p>
                      <p class="mt-1 text-sm font-medium text-highlighted">
                        {{ activeScopeYear }}
                      </p>
                    </div>

                    <div
                      v-for="row in activeScopeRows"
                      :key="row.label"
                      class="rounded-xl border border-default bg-default/70 px-4 py-3"
                    >
                      <p class="text-xs uppercase text-muted">
                        {{ row.label }}
                      </p>
                      <p class="mt-1 text-sm font-medium text-highlighted">
                        {{ row.value }}
                      </p>
                    </div>
                  </div>

                  <UAlert
                    v-if="contextSyncError"
                    color="error"
                    variant="soft"
                    icon="i-lucide-circle-alert"
                    :title="contextSyncError"
                  />
                  <p v-else-if="syncingContextDetails" class="text-xs text-muted">
                    A atualizar dados do contexto atual...
                  </p>
                </div>
              </template>
            </UPageCard>

            <UPageCard
              v-if="contextOptions.length"
              title="Alternar contexto"
              variant="subtle"
            >
              <template #body>
                <div class="space-y-3">
                  <div
                    v-for="item in contextOptions"
                    :key="item.code"
                    role="button"
                    :tabindex="item.active || Boolean(switchingContextCode) ? -1 : 0"
                    class="flex w-full items-center justify-between gap-4 rounded-xl border px-4 py-3 text-left transition"
                    :class="item.active ? 'border-primary bg-primary/5' : 'border-default bg-default/70'"
                    :aria-disabled="item.active || Boolean(switchingContextCode)"
                    :aria-current="item.active ? 'true' : undefined"
                    @click="applySelectedContext(item.code)"
                    @keydown.enter.prevent="applySelectedContext(item.code)"
                    @keydown.space.prevent="applySelectedContext(item.code)"
                  >
                    <span class="flex min-w-0 items-center gap-3">
                      <span
                        class="flex size-9 shrink-0 items-center justify-center rounded-full border"
                        :class="item.active ? 'border-primary text-primary' : 'border-default text-muted'"
                      >
                        <UIcon :name="item.active ? 'i-lucide-check' : 'i-lucide-arrow-right-left'" class="size-4" />
                      </span>
                      <span class="min-w-0">
                        <span class="block truncate text-sm font-medium text-highlighted">
                          {{ item.label }}
                        </span>
                        <span class="block text-xs text-muted">
                          {{ item.active ? 'Contexto ativo' : 'Disponível para seleção' }}
                        </span>
                      </span>
                    </span>

                    <UBadge v-if="item.active" color="success" variant="soft">
                      Ativo
                    </UBadge>
                    <UButton
                      v-else
                      label="Selecionar"
                      size="sm"
                      color="neutral"
                      variant="outline"
                      :loading="switchingContextCode === item.code"
                      :disabled="Boolean(switchingContextCode)"
                      @click.stop="applySelectedContext(item.code)"
                    />
                  </div>

                  <UAlert
                    v-if="contextActionError"
                    color="error"
                    variant="soft"
                    icon="i-lucide-circle-alert"
                    :title="contextActionError"
                  />
                </div>
              </template>
            </UPageCard>
          </div>
        </div>

        <AdultConsentsSection />
      </div>
    </template>
  </UDashboardPanel>
</template>
