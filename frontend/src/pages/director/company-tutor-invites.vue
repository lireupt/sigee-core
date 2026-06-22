<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useLoading } from '../../composables/useLoading'
import { useSystemDialog } from '../../composables/useSystemDialog'
import { useAuthStore } from '../../stores/auth'
import { extractApiErrorMessage } from '../../lib/apiError'
import { parseApiFormErrors } from '../../utils/apiForm'
import {
 createDirectorCompanyTutorInvite,
 fetchDirectorCompanyLocations,
 fetchDirectorCompanyTutorInvites,
 fetchDirectorTutorInviteCompanies,
 resendDirectorCompanyTutorInvite,
 revokeDirectorCompanyTutorInvite,
 type DirectorCompanyLocation,
 type DirectorCompanyTutorInvite,
 type DirectorCompanyTutorInvitePayload,
 type DirectorTutorInviteCompany
} from '../../utils/director'
import {
 tutorInviteStatusColor,
 tutorInviteStatusLabel
} from '../../utils/companyArea'

const auth = useAuthStore()
const { withLoading } = useLoading()
const { confirmAction } = useSystemDialog()

const loading = ref(true)
const error = ref('')
const success = ref('')
const invites = ref<DirectorCompanyTutorInvite[]>([])
const companies = ref<DirectorTutorInviteCompany[]>([])
const locations = ref<DirectorCompanyLocation[]>([])

const formOpen = ref(false)
const formError = ref('')
const formErrors = ref<Record<string, string>>({})
const formSaving = ref(false)
const confirmEnableModalOpen = ref(false)
const pendingPayload = ref<DirectorCompanyTutorInvitePayload | null>(null)

const form = reactive<DirectorCompanyTutorInvitePayload>({
 company_id: 0,
 email: '',
 first_name: '',
 last_name: '',
 phone: '',
 position: '',
 default_location: null,
 confirm_enable_tutors: false
})

const actionId = ref('')

const companyOptions = computed(() =>
 companies.value.map(c => ({
 label: c.legal_name || c.trade_name || c.company_email || `Empresa ${c.id}`,
 value: c.id
 }))
)

const selectedCompany = computed(() =>
 companies.value.find(c => c.id === form.company_id) || null
)

const showUsesTutorsWarning = computed(() => {
 const company = selectedCompany.value
 return Boolean(company && !company.uses_tutors)
})

const locationOptions = computed(() => {
 const options: Array<{ label: string, value: number | null }> = [
 { label: '— Sem unidade —', value: null }
 ]
 for (const loc of locations.value) {
 if (loc.is_active === false) continue
 options.push({ label: loc.name, value: loc.id })
 }
 return options
})

const hasActiveLocations = computed(() =>
 locations.value.some(loc => loc.is_active !== false)
)

const pendingInvites = computed(() => invites.value.filter(i => (i.status || '').toLowerCase() === 'pending'))
const otherInvites = computed(() => invites.value.filter(i => (i.status || '').toLowerCase() !== 'pending'))

function formatDate(value?: string | null) {
 if (!value) return '—'
 const date = new Date(value)
 return Number.isNaN(date.getTime()) ? value : date.toLocaleString('pt-PT')
}

function resetForm() {
 form.company_id = 0
 form.email = ''
 form.first_name = ''
 form.last_name = ''
 form.phone = ''
 form.position = ''
 form.default_location = null
 form.confirm_enable_tutors = false
 formError.value = ''
 formErrors.value = {}
 locations.value = []
}

async function loadCompanies() {
 if (!auth.state.accessToken) return
 try {
 companies.value = await fetchDirectorTutorInviteCompanies(auth.state.accessToken)
 } catch (caught) {
 error.value = extractApiErrorMessage(caught, 'Não foi possível carregar empresas.')
 }
}

async function loadInvites() {
 if (!auth.state.accessToken) return
 loading.value = true
 error.value = ''
 try {
 const res = await fetchDirectorCompanyTutorInvites(auth.state.accessToken)
 invites.value = res.items
 } catch (caught) {
 error.value = extractApiErrorMessage(caught, 'Não foi possível carregar os convites.')
 } finally {
 loading.value = false
 }
}

async function loadLocations(companyId: number) {
 if (!auth.state.accessToken || !companyId) {
 locations.value = []
 return
 }
 try {
 locations.value = await fetchDirectorCompanyLocations(auth.state.accessToken, companyId)
 } catch {
 locations.value = []
 }
}

watch(() => form.company_id, async newId => {
 form.default_location = null
 if (newId) {
 await loadLocations(newId)
 } else {
 locations.value = []
 }
})

function openForm() {
 resetForm()
 formOpen.value = true
}

function closeForm() {
 if (formSaving.value) return
 formOpen.value = false
}

async function submitInvite() {
 if (!auth.state.accessToken || formSaving.value) return
 formError.value = ''
 formErrors.value = {}

 const clientErrors: Record<string, string> = {}
 if (!form.company_id) clientErrors.company_id = 'Empresa obrigatória.'
 if (!form.email.trim()) clientErrors.email = 'Email obrigatório.'
 if (!form.first_name.trim()) clientErrors.first_name = 'Primeiro nome obrigatório.'
 if (!form.last_name.trim()) clientErrors.last_name = 'Apelido obrigatório.'
 if (!form.phone.trim()) clientErrors.phone = 'Telefone obrigatório.'
 if (!form.position.trim()) clientErrors.position = 'Cargo/função obrigatório.'
 if (hasActiveLocations.value && !form.default_location) {
 clientErrors.default_location = 'Selecione a unidade do tutor.'
 }
 if (Object.keys(clientErrors).length) {
 formErrors.value = clientErrors
 formError.value = 'Existem campos obrigatórios por preencher.'
 return
 }

 const payload: DirectorCompanyTutorInvitePayload = {
 company_id: form.company_id,
 email: form.email.trim(),
 first_name: form.first_name.trim(),
 last_name: form.last_name.trim(),
 phone: form.phone.trim(),
 position: form.position.trim(),
 default_location: form.default_location || null,
 confirm_enable_tutors: form.confirm_enable_tutors
 }

 if (showUsesTutorsWarning.value && !payload.confirm_enable_tutors) {
 pendingPayload.value = payload
 confirmEnableModalOpen.value = true
 return
 }

 await performCreate(payload)
}

async function performCreate(payload: DirectorCompanyTutorInvitePayload) {
 if (!auth.state.accessToken) return
 formSaving.value = true
 try {
 await withLoading('A enviar convite de tutor...', async () => {
 const created = await createDirectorCompanyTutorInvite(auth.state.accessToken as string, payload)
 invites.value = [created,...invites.value]
 success.value = 'Convite enviado ao tutor.'
 formOpen.value = false
 pendingPayload.value = null
 confirmEnableModalOpen.value = false
 await loadCompanies()
 })
 } catch (caught) {
 const parsed = parseApiFormErrors(
 typeof caught === 'object' && caught !== null && 'data' in caught ? (caught as { data?: unknown }).data : undefined,
 'Não foi possível enviar o convite.'
 )
 formError.value = parsed.formError
 formErrors.value = parsed.fieldErrors
 confirmEnableModalOpen.value = false
 } finally {
 formSaving.value = false
 }
}

function confirmEnableTutors() {
 if (!pendingPayload.value) return
 void performCreate({...pendingPayload.value, confirm_enable_tutors: true })
}

function cancelEnableTutors() {
 if (formSaving.value) return
 confirmEnableModalOpen.value = false
 pendingPayload.value = null
}

async function handleResend(invite: DirectorCompanyTutorInvite) {
 if (!auth.state.accessToken || actionId.value) return
 actionId.value = invite.id
 try {
 await withLoading('A reenviar convite de tutor...', async () => {
 const updated = await resendDirectorCompanyTutorInvite(auth.state.accessToken as string, invite.id)
 invites.value = invites.value.map(item => (item.id === updated.id ? updated : item))
 success.value = 'Convite reenviado.'
 })
 } catch (caught) {
 error.value = extractApiErrorMessage(caught, 'Não foi possível reenviar o convite.')
 } finally {
 actionId.value = ''
 }
}

async function handleRevoke(invite: DirectorCompanyTutorInvite) {
 if (!auth.state.accessToken || actionId.value) return
 const confirmed = await confirmAction({
 title: 'Revogar este convite?',
 description: 'A ligação enviada deixa de funcionar.',
 confirmLabel: 'Revogar convite',
 color: 'warning'
 })
 if (!confirmed) return
 actionId.value = invite.id
 try {
 const updated = await revokeDirectorCompanyTutorInvite(auth.state.accessToken, invite.id)
 invites.value = invites.value.map(item => (item.id === updated.id ? updated : item))
 success.value = 'Convite revogado.'
 } catch (caught) {
 error.value = extractApiErrorMessage(caught, 'Não foi possível revogar o convite.')
 } finally {
 actionId.value = ''
 }
}

onMounted(async () => {
 await Promise.all([loadInvites(), loadCompanies()])
})
</script>

<template>
 <UDashboardPanel id="director-company-tutor-invites">
 <template #header>
 <UDashboardNavbar title="Convites a tutores da empresa">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="space-y-6">
 <div class="flex flex-wrap items-center justify-between gap-3">
 <div>
 <h1 class="text-xl font-semibold text-highlighted">Convites a tutores da empresa</h1>
 <p class="text-sm text-toned">
Convide tutores associados a uma empresa institucional da sua área atribuída. O tutor pertence sempre a uma empresa e segue o fluxo de aceitação habitual.
 </p>
 </div>
 <div class="flex flex-wrap gap-2">
 <UButton icon="i-lucide-mail-plus" label="Convidar tutor" @click="openForm" />
 <UButton
 color="neutral"
 variant="outline"
 icon="i-lucide-rotate-ccw"
 :loading="loading"
 label="Atualizar"
 @click="loadInvites"
 />
 </div>
 </div>

 <UAlert
 v-if="error"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="error"
 />
 <UAlert
 v-if="success"
 color="success"
 variant="soft"
 icon="i-lucide-circle-check"
 :title="success"
 />

 <div v-if="loading" class="rounded-xl border border-default px-4 py-6 text-center text-sm text-toned">
 A carregar convites...
 </div>

 <template v-else>
 <UPageCard title="Pendentes" icon="i-lucide-mail" variant="subtle">
 <template #body>
 <p v-if="!pendingInvites.length" class="text-sm text-toned">
 Não existem convites pendentes.
 </p>

 <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[720px] divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Empresa</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Cargo</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Unidade</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Origem</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Criado</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Expira</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Ações</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="invite in pendingInvites" :key="invite.id">
 <td class="px-4 py-3 text-toned">{{ invite.company_name || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ invite.email }}</td>
 <td class="px-4 py-3 text-toned">{{ invite.position || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ invite.default_location_name || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ invite.invited_by_name || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ formatDate(invite.created_at) }}</td>
 <td class="px-4 py-3 text-toned">{{ formatDate(invite.expires_at) }}</td>
 <td class="px-4 py-3">
 <div class="flex flex-wrap gap-1">
 <TableActionButton
 label="Reenviar convite"
 icon="i-lucide-send"
 size="xs"
 :loading="actionId === invite.id"
 @click="handleResend(invite)"
 />
 <TableActionButton
 label="Revogar convite"
 icon="i-lucide-circle-x"
 color="error"
 size="xs"
 :loading="actionId === invite.id"
 @click="handleRevoke(invite)"
 />
 </div>
 </td>
 </tr>
 </tbody>
 </table>
 </div>
 </template>
 </UPageCard>

 <UPageCard title="Histórico" icon="i-lucide-history" variant="subtle">
 <template #body>
 <p v-if="!otherInvites.length" class="text-sm text-toned">
 Sem registos para apresentar.
 </p>

 <div v-else class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[720px] divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="px-4 py-3 text-left font-medium text-toned">Empresa</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Estado</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Origem</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Criado</th>
 <th class="px-4 py-3 text-left font-medium text-toned">Aceite em</th>
 </tr>
 </thead>
 <tbody class="divide-y divide-default">
 <tr v-for="invite in otherInvites" :key="invite.id">
 <td class="px-4 py-3 text-toned">{{ invite.company_name || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ invite.email }}</td>
 <td class="px-4 py-3">
 <UBadge :color="tutorInviteStatusColor(invite.status)" variant="subtle">
 {{ tutorInviteStatusLabel(invite.status) }}
 </UBadge>
 </td>
 <td class="px-4 py-3 text-toned">{{ invite.invited_by_name || '—' }}</td>
 <td class="px-4 py-3 text-toned">{{ formatDate(invite.created_at) }}</td>
 <td class="px-4 py-3 text-toned">{{ formatDate(invite.accepted_at) }}</td>
 </tr>
 </tbody>
 </table>
 </div>
 </template>
 </UPageCard>
 </template>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-model:open="formOpen"
 title="Convidar tutor para uma empresa"
 description="Selecione a empresa institucional, preencha os dados do tutor e envie o convite."
 >
 <template #body>
 <div class="space-y-4">
 <UAlert
 v-if="formError"
 color="error"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="formError"
 />

 <UFormField label="Empresa" required :error="formErrors.company_id">
 <USelect
 v-model="form.company_id"
 :items="companyOptions"
 placeholder="Selecionar empresa"
 />
 </UFormField>

 <UAlert
 v-if="showUsesTutorsWarning"
 color="warning"
 variant="soft"
 icon="i-lucide-triangle-alert"
 title="Esta empresa ainda não tem tutoria ativa."
 description="Ao enviar o convite confirmará a ativação da tutoria para esta empresa. A empresa será notificada."
 />

 <UFormField label="Email do tutor" required :error="formErrors.email">
 <UInput v-model="form.email" type="email" placeholder="tutor@empresa.pt" />
 </UFormField>

 <div class="grid gap-3 md:grid-cols-2">
 <UFormField label="Primeiro nome" required :error="formErrors.first_name">
 <UInput v-model="form.first_name" />
 </UFormField>
 <UFormField label="Apelido" required :error="formErrors.last_name">
 <UInput v-model="form.last_name" />
 </UFormField>
 <UFormField label="Telefone" required :error="formErrors.phone">
 <UInput v-model="form.phone" />
 </UFormField>
 <UFormField label="Cargo/Função" required :error="formErrors.position">
 <UInput v-model="form.position" placeholder="Por exemplo, Chefe de turno" />
 </UFormField>
 </div>

 <UFormField
 v-if="hasActiveLocations || form.company_id"
 label="Unidade da empresa"
 :required="hasActiveLocations"
 :error="formErrors.default_location"
 >
 <USelect v-model="form.default_location" :items="locationOptions" />
 </UFormField>

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="formSaving" @click="closeForm" />
 <UButton label="Enviar convite" icon="i-lucide-send" :loading="formSaving" @click="submitInvite" />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="confirmEnableModalOpen"
 title="Ativar tutoria?"
 description="Esta empresa ainda não tem tutoria ativa."
 >
 <template #body>
 <div class="space-y-4">
 <p class="text-sm text-toned">
 Ao enviar este convite, a tutoria será ativada para a empresa selecionada. A empresa será notificada e o tutor convidado receberá a ligação por correio eletrónico.
 </p>
 <p class="text-sm text-toned">
 Deseja confirmar?
 </p>
 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="outline" :disabled="formSaving" @click="cancelEnableTutors" />
 <UButton label="Ativar e enviar" :loading="formSaving" @click="confirmEnableTutors" />
 </div>
 </div>
 </template>
 </UModal>
</template>
