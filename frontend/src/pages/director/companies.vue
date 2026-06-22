<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { HttpError } from '../../lib/http'
import { fetchPlatformContext } from '../../utils/platformAdmin'
import { lookupAndFillCompanyDataByNif, summarizeCompanyLookupWarning } from '../../utils/companyPublic'
import {
 companyAccessStatusLabel,
 companyParticipationLabel,
 companyStatusLabel,
 createDirectorManagedCompany,
 fetchDirectorCourses,
 fetchDirectorCompanies,
 lookupDirectorCompanyByNifInternal,
 requestDirectorCompanyCourseAssociation,
 summarizeSuperDirectorError,
 type DirectorCompany,
 type DirectorCompanyInternalLookupResponse,
 type DirectorCourse
} from '../../utils/director'

const auth = useAuthStore()
const router = useRouter()
const ALL_STATUS = 'all'
const ALL_PARTICIPATION = 'all'

const loading = ref(false)
const error = ref('')
const success = ref('')
const activeYearCode = ref('')
const items = ref<DirectorCompany[]>([])
const courses = ref<DirectorCourse[]>([])
const createOpen = ref(false)
const saving = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const filters = reactive({
 search: '',
 status: ALL_STATUS,
 active_in_active_school_year: ALL_PARTICIPATION
})
const form = reactive({
 legal_name: '',
 vat_number: '',
 company_email: '',
 phone: '',
 address_line: '',
 contact_name: '',
 contact_email: '',
 contact_mobile: '',
 course_ids: [] as number[],
 data_origin: {} as Record<string, string>,
 lookup_meta: {} as Record<string, string>
})
const lookupLoading = ref(false)
const lookupNotice = ref('')
const lookupNoticeColor = ref<'primary' | 'warning'>('primary')

const internalLookupLoading = ref(false)
const duplicateOpen = ref(false)
const duplicateInfo = ref<DirectorCompanyInternalLookupResponse | null>(null)
const associationSubmitting = ref(false)
const associationNotice = ref('')

const statusOptions = [
 { label: 'Todas as contas', value: ALL_STATUS },
 { label: 'Contas aprovadas', value: 'APPROVED' },
 { label: 'Contas pendentes', value: 'PENDING' },
 { label: 'Contas rejeitadas', value: 'REJECTED' }
]

const participationOptions = [
 { label: 'Todas', value: ALL_PARTICIPATION },
 { label: 'Ativas no ano letivo ativo', value: 'true' },
 { label: 'Inativas no ano letivo ativo', value: 'false' }
]

const pageSizeOptions = [
 { label: '20', value: 20 },
 { label: '50', value: 50 },
 { label: '100', value: 100 }
]
const courseOptions = computed(() =>
 courses.value.map(course => ({
 id: Number(course.id),
 label: course.code ? `${course.name} (${course.code})` : course.name
 }))
)
const selectedCoursesSummary = computed(() => {
 const count = form.course_ids.length
 return count ? `${count} curso(s) selecionado(s)` : 'Selecionar cursos'
})
const normalizedVatNumber = computed(() => String(form.vat_number || '').replace(/\D/g, '').slice(0, 9))
const canLookupVatNumber = computed(() => /^\d{9}$/.test(normalizedVatNumber.value))

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

async function loadSupportData() {
 if (!auth.state.accessToken) return

 try {
 const context = await fetchPlatformContext(auth.state.accessToken)
 activeYearCode.value = context.active_school_year?.code || ''
 courses.value = await fetchDirectorCourses(auth.state.accessToken, activeYearCode.value || undefined)
 } catch {
 activeYearCode.value = ''
 }
}

function resetForm() {
 form.legal_name = ''
 form.vat_number = ''
 form.company_email = ''
 form.phone = ''
 form.address_line = ''
 form.contact_name = ''
 form.contact_email = ''
 form.contact_mobile = ''
 form.course_ids = []
 form.data_origin = {}
 form.lookup_meta = {}
 lookupNotice.value = ''
 lookupNoticeColor.value = 'primary'
}

function setLookupWarning(message: string) {
 lookupNoticeColor.value = 'warning'
 lookupNotice.value = message
}

async function lookupCompanyByVatNumber() {
 if (!auth.state.accessToken) return

 form.vat_number = normalizedVatNumber.value
 lookupNotice.value = ''
 associationNotice.value = ''

 if (!canLookupVatNumber.value) {
 setLookupWarning('Introduza um NIF português válido com 9 dígitos.')
 return
 }

 lookupLoading.value = true
 internalLookupLoading.value = true

 try {
 // STEP 1: internal lookup first. If the company already exists,
 // never fall through to external — open the duplicate modal instead.
 let internalResult: DirectorCompanyInternalLookupResponse
 try {
 internalResult = await lookupDirectorCompanyByNifInternal(auth.state.accessToken, form.vat_number)
 } catch (caught) {
 setLookupWarning(
 caught instanceof HttpError
 ? caught.message || 'Não foi possível verificar o NIF na plataforma.'
 : 'Não foi possível verificar o NIF na plataforma.'
 )
 return
 }

 if (internalResult.exists) {
 duplicateInfo.value = internalResult
 duplicateOpen.value = true
 if (courseOptions.value.length === 1 && form.course_ids.length !== 1) {
 form.course_ids = [courseOptions.value[0].id]
 }
 if (internalResult.already_active_for_my_course) {
 lookupNoticeColor.value = 'warning'
 lookupNotice.value = 'Esta empresa já está ativa para o seu curso.'
 } else if (internalResult.has_pending_request_for_my_course) {
 lookupNoticeColor.value = 'warning'
 lookupNotice.value = 'Esta empresa já se encontra registada na plataforma e tem um pedido pendente para o seu curso.'
 } else {
 lookupNoticeColor.value = 'warning'
 lookupNotice.value = 'Esta empresa já se encontra registada na plataforma. Pode solicitar associação ao seu curso.'
 }
 return
 }

 // STEP 2: only if internal didn't find it, try external NIF.pt lookup
 // as an optional autofill helper. Failure here never blocks creation.
 try {
 const result = await lookupAndFillCompanyDataByNif(form, form.vat_number, auth.state.accessToken, 'director')
 Object.assign(form, result.form)
 lookupNoticeColor.value = 'primary'
 lookupNotice.value = `Esta empresa ainda não existe na plataforma. ${result.notice}`
 } catch (caught) {
 form.lookup_meta = {}
 lookupNoticeColor.value = 'primary'
 lookupNotice.value = `Esta empresa ainda não existe na plataforma. ${summarizeCompanyLookupWarning(caught)}`
 }
 } finally {
 lookupLoading.value = false
 internalLookupLoading.value = false
 }
}

async function checkDuplicateNifBeforeSave() {
 if (!auth.state.accessToken) return false
 form.vat_number = normalizedVatNumber.value
 if (!canLookupVatNumber.value) return false

 const result = await lookupDirectorCompanyByNifInternal(auth.state.accessToken, form.vat_number)
 if (!result.exists) return false

 duplicateInfo.value = result
 duplicateOpen.value = true
 lookupNoticeColor.value = 'warning'
 lookupNotice.value = result.already_active_for_my_course
 ? 'Esta empresa já está ativa para o seu curso.'
 : 'Esta empresa já se encontra registada na plataforma. Pode solicitar associação ao seu curso.'
 return true
}

async function requestAssociationFromDuplicate() {
 if (!auth.state.accessToken) return
 if (!duplicateInfo.value || !duplicateInfo.value.exists) return
 if (form.course_ids.length !== 1) {
 associationNotice.value = 'Selecione exatamente um dos seus cursos antes de pedir associação.'
 return
 }
 associationSubmitting.value = true
 associationNotice.value = ''
 try {
 const result = await requestDirectorCompanyCourseAssociation(
 auth.state.accessToken,
 duplicateInfo.value.company.uuid,
 { course_id: form.course_ids[0] }
 )
 if (result.status === 'already_active') {
 success.value = 'Esta empresa já está ativa para o seu curso.'
 } else if (result.status === 'already_pending') {
 success.value = 'Já existe um pedido pendente para associar esta empresa ao seu curso.'
 } else {
 success.value =
 'Pedido criado. Aguarda aprovação do Super Diretor. Quando for aprovado receberá uma notificação.'
 }
 duplicateOpen.value = false
 duplicateInfo.value = null
 createOpen.value = false
 resetForm()
 await loadCompanies()
 } catch (caught) {
 associationNotice.value = summarizeSuperDirectorError(
 caught,
 'Não foi possível solicitar a associação.'
 )
 } finally {
 associationSubmitting.value = false
 }
}

async function saveCompany() {
 if (!auth.state.accessToken) return
 if (form.course_ids.length !== 1) {
 error.value = 'Selecione exatamente um dos seus cursos antes de adicionar a empresa.'
 return
 }
 saving.value = true
 error.value = ''
 success.value = ''
 try {
 form.vat_number = normalizedVatNumber.value
 if (await checkDuplicateNifBeforeSave()) {
 return
 }
 const created = await createDirectorManagedCompany(auth.state.accessToken, {
...form,
 school_year: activeYearCode.value || undefined
 })
 success.value =
 'Empresa adicionada. Aguarda validação/ativação pelo Super Diretor. Após aprovação, poderá criar propostas e gerir estágios com esta empresa.'
 createOpen.value = false
 resetForm()
 await loadCompanies()
 if (created.id) {
 void router.push(`/director/companies/${created.id}`)
 }
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível adicionar a empresa.')
 } finally {
 saving.value = false
 }
}

async function loadCompanies() {
 if (!auth.state.accessToken) return

 loading.value = true
 error.value = ''

 try {
 const response = await fetchDirectorCompanies(auth.state.accessToken, {
 page: page.value,
 page_size: pageSize.value,
 search: filters.search || undefined,
 status: filters.status !== ALL_STATUS ? filters.status : undefined,
 active_in_active_school_year:
 filters.active_in_active_school_year !== ALL_PARTICIPATION
 ? filters.active_in_active_school_year
 : undefined
 })

 items.value = response.items
 total.value = response.count
 } catch (caught) {
 error.value = summarizeSuperDirectorError(caught, 'Não foi possível carregar as empresas.')
 } finally {
 loading.value = false
 }
}

function resetFilters() {
 filters.search = ''
 filters.status = ALL_STATUS
 filters.active_in_active_school_year = ALL_PARTICIPATION
 page.value = 1
}

function openDetail(id?: number | string) {
 if (!id) return
 void router.push(`/director/companies/${id}`)
}

watch(
 () => [page.value, pageSize.value, filters.search, filters.status, filters.active_in_active_school_year],
 async () => {
 await loadCompanies()
 }
)

watch(
 () => [filters.search, filters.status, filters.active_in_active_school_year],
 () => {
 page.value = 1
 }
)

onMounted(async () => {
 await loadSupportData()
 await loadCompanies()
})
</script>

<template>
 <UDashboardPanel id="director-companies">
 <template #header>
 <UDashboardNavbar title="Direção de curso">
 <template #leading>
 <UDashboardSidebarCollapse />
 </template>
 </UDashboardNavbar>
 </template>

 <template #body>
 <div class="max-h-[80dvh] space-y-6 overflow-y-auto">
 <UPageCard
 title="Empresas"
description="Consulte o estado global da empresa e gere apenas os cursos autorizados na sua área atribuída."
 icon="i-lucide-building-2"
 variant="subtle"
 class="w-full"
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <UAlert
 v-if="activeYearCode"
 color="info"
 variant="soft"
 icon="i-lucide-calendar-check-2"
 :title="`Ano letivo em contexto: ${activeYearCode}`"
 />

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

 <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
 <UFormField label="Pesquisar">
 <UInput v-model="filters.search" icon="i-lucide-search" placeholder="Nome ou email" />
 </UFormField>

 <UFormField label="Estado">
 <USelect v-model="filters.status" :items="statusOptions" />
 </UFormField>

 <UFormField label="Participação anual">
 <USelect v-model="filters.active_in_active_school_year" :items="participationOptions" />
 </UFormField>

 <UFormField label="Linhas por página">
 <USelect v-model="pageSize" :items="pageSizeOptions" />
 </UFormField>
 </div>

 <div class="flex flex-wrap justify-end gap-2">
 <UButton
 label="Limpar filtros"
 color="neutral"
 variant="outline"
 icon="i-lucide-rotate-ccw"
 @click="resetFilters"
 />
 <UButton
 label="Adicionar empresa"
 icon="i-lucide-plus"
 @click="createOpen = true"
 />
 </div>

 <div class="w-full overflow-x-auto rounded-xl border border-default">
 <table class="w-full min-w-[600px] table-fixed divide-y divide-default text-sm">
 <thead class="bg-elevated/50">
 <tr>
 <th class="w-[32%] px-4 py-3 text-left font-medium text-toned">Empresa</th>
 <th class="w-[28%] px-4 py-3 text-left font-medium text-toned">Correio eletrónico</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Conta</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Acesso</th>
 <th class="w-[16%] px-4 py-3 text-left font-medium text-toned">Participação</th>
 <th class="w-[96px] px-4 py-3 text-left font-medium text-toned">Ação</th>
 </tr>
 </thead>

 <tbody class="divide-y divide-default">
 <tr v-if="loading">
 <td colspan="6" class="px-4 py-6 text-center text-toned">
 A carregar empresas...
 </td>
 </tr>

 <tr v-else-if="items.length === 0">
 <td colspan="6" class="px-4 py-6 text-center text-toned">
 Não existem empresas para apresentar.
 </td>
 </tr>

 <tr v-for="item in items" :key="item.id">
 <td class="min-w-0 px-4 py-3">
 <div class="grid gap-1">
 <strong class="min-w-0 text-highlighted">
 <TableText :value="item.trade_name || item.legal_name" />
 </strong>
 <TableText :value="item.legal_name" class="text-xs" muted />
 </div>
 </td>
 <td class="px-4 py-3 text-toned">
 <TableText :value="item.company_email || item.contact_email" />
 </td>
 <td class="px-4 py-3 text-toned">
 {{ companyStatusLabel(item.status) }}
 </td>
 <td class="px-4 py-3 text-toned">
 {{ companyAccessStatusLabel(item.access_status) }}
 </td>
 <td class="px-4 py-3 text-toned">
 {{ companyParticipationLabel(item) }}
 </td>
 <td class="px-4 py-3 whitespace-nowrap">
 <TableActionButton label="Ver detalhe" icon="i-lucide-eye" @click="openDetail(item.id)" />
 </td>
 </tr>
 </tbody>
 </table>
 </div>

 <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
 <p class="text-sm text-toned">
 {{ total }} empresa(s) encontrada(s).
 </p>

 <UPagination
 :page="page"
 :items-per-page="pageSize"
 :total="total"
 :sibling-count="1"
 show-edges
 @update:page="page = Math.min($event, totalPages)"
 />
 </div>
 </div>
 </template>
 </UPageCard>
 </div>
 </template>
 </UDashboardPanel>

 <UModal
 v-model:open="createOpen"
 title="Adicionar empresa"
 description="Crie uma empresa sem criar conta de utilizador. O correio eletrónico de ativação é opcional."
 >
 <template #body>
 <div class="max-h-[80dvh] space-y-4 overflow-y-auto">
 <div class="grid gap-3 md:grid-cols-2">
 <UFormField label="Nome" required>
 <UInput v-model="form.legal_name" placeholder="Nome da empresa" />
 </UFormField>
 <UFormField label="NIF" required help="Verifica primeiro a plataforma; só depois consulta dados públicos.">
 <div class="flex gap-2">
 <UInput v-model="form.vat_number" maxlength="9" placeholder="123456789" class="min-w-0 flex-1" />
 <UButton
 icon="i-lucide-search"
 color="neutral"
 variant="outline"
 aria-label="Verificar NIF na plataforma e preencher dados"
 :loading="lookupLoading || internalLookupLoading"
 :disabled="!canLookupVatNumber || saving"
 @click="lookupCompanyByVatNumber"
 />
 </div>
 </UFormField>
 <UFormField label="Correio eletrónico" required>
 <UInput v-model="form.company_email" type="email" placeholder="empresa@exemplo.pt" />
 </UFormField>
 <UFormField label="Telefone">
 <UInput v-model="form.phone" placeholder="Telefone geral" />
 </UFormField>
 <UFormField label="Pessoa de contacto" required>
 <UInput v-model="form.contact_name" placeholder="Nome do contacto" />
 </UFormField>
 <UFormField label="Correio eletrónico do contacto">
 <UInput v-model="form.contact_email" type="email" placeholder="contacto@exemplo.pt" />
 </UFormField>
 <UFormField label="Telefone do contacto">
 <UInput v-model="form.contact_mobile" placeholder="Contacto direto" />
 </UFormField>
 <UFormField label="Morada">
 <UInput v-model="form.address_line" placeholder="Morada" />
 </UFormField>
 </div>

 <UAlert
 v-if="lookupNotice"
 :color="lookupNoticeColor"
 variant="soft"
 icon="i-lucide-search-check"
 :title="lookupNotice"
 />

<UFormField label="Curso" required help="Indique o curso da sua área atribuída para o qual está a adicionar esta empresa.">
 <USelectMenu
 v-model="form.course_ids"
 :items="courseOptions"
 value-key="id"
 label-key="label"
 multiple
 class="w-full"
 >
 <template #default>
 <span class="block truncate text-left">{{ selectedCoursesSummary }}</span>
 </template>
 </USelectMenu>
 </UFormField>

 <UAlert
 color="info"
 variant="soft"
 icon="i-lucide-clock"
 title="Esta empresa entrará em estado pendente e aguardará validação do Super Diretor antes de poder ser usada no processo."
 />

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="createOpen = false" />
 <UButton label="Adicionar empresa" icon="i-lucide-plus" :loading="saving" @click="saveCompany" />
 </div>
 </div>
 </template>
 </UModal>

 <UModal
 v-model:open="duplicateOpen"
 title="Esta empresa já existe na plataforma"
 description="Não é possível duplicar o registo. Pode solicitar a sua associação ao seu curso."
 >
 <template #body>
 <div v-if="duplicateInfo && duplicateInfo.exists" class="space-y-4">
 <div class="rounded-lg border border-default bg-elevated/30 p-4 space-y-1">
 <p class="font-medium text-highlighted">{{ duplicateInfo.company.legal_name }}</p>
 <p class="text-sm text-toned">NIF: {{ duplicateInfo.company.nif }}</p>
 <p class="text-sm text-toned">Estado: {{ companyStatusLabel(duplicateInfo.company.status) }}</p>
 <p v-if="duplicateInfo.active_courses_in_active_school_year.length" class="text-sm text-toned">
 Cursos autorizados no ano letivo
 <span v-if="duplicateInfo.active_school_year_code">{{ duplicateInfo.active_school_year_code }}</span
 >:
 <span class="font-medium">
 {{ duplicateInfo.active_courses_in_active_school_year.map(c => c.name).join(', ') }}
 </span>
 </p>
 <p v-else class="text-sm text-toned">Sem cursos autorizados no ano letivo atual visíveis.</p>
 </div>

 <UFormField label="Curso a associar" required>
 <USelectMenu
 v-model="form.course_ids"
 :items="courseOptions"
 value-key="id"
 label-key="label"
 multiple
 class="w-full"
 >
 <template #default>
 <span class="block truncate text-left">{{ selectedCoursesSummary }}</span>
 </template>
 </USelectMenu>
 </UFormField>

 <UAlert
 v-if="associationNotice"
 color="warning"
 variant="soft"
 icon="i-lucide-circle-alert"
 :title="associationNotice"
 />

 <div class="flex justify-end gap-2">
 <UButton label="Cancelar" color="neutral" variant="subtle" @click="duplicateOpen = false" />
 <UButton
 label="Solicitar associação ao meu curso"
 icon="i-lucide-link"
 :loading="associationSubmitting"
 @click="requestAssociationFromDuplicate"
 />
 </div>
 </div>
 </template>
 </UModal>
</template>
