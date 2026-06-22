<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { httpRequest, HttpError } from '../lib/http'
import { extractApiErrorMessage } from '../lib/apiError'
import { useAuthStore } from '../stores/auth'
import { resolvePostLoginPath } from '../utils/identity'

type InviteValidateResponse = {
  email?: string
  target_role?: string
  meta?: {
    course_name?: string
  }
}

type LegacyInviteResponse = {
  email?: string
  role?: string
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const error = ref('')
const errorKind = ref<'unavailable' | 'expired' | 'used' | 'invalid'>('invalid')
const inviteEmail = ref('')
const courseName = ref('')
const isLegacy = ref(false)
const targetRole = ref('')
const sessionConflict = ref('')
const accepting = ref(false)

const routeParams = computed(() => route.params as Record<string, string | string[] | undefined>)
const token = computed(() => String(routeParams.value.token || ''))

function normalizeTargetRole(role: string) {
  if (role === 'director') {
    return 'course_director'
  }

  return role
}

function continueToLogin() {
  if (!token.value) {
    return
  }

  if (error.value || isLegacy.value) {
    void router.push('/login')
    return
  }

  sessionStorage.setItem('v2InviteToken', token.value)

  if (inviteEmail.value) {
    sessionStorage.setItem('v2InviteEmail', inviteEmail.value)
  }

  void router.push('/login')
}

function normalizeEmail(value?: string | null) {
  return String(value || '').trim().toLowerCase()
}

function isCompatibleAuthenticatedInvite() {
  if (!auth.isAuthenticated.value) return false
  const appRole = auth.appRole.value || ''
  const sessionEmail = normalizeEmail(auth.state.userEmail)
  const invitedEmail = normalizeEmail(inviteEmail.value)

  if (targetRole.value === 'student') {
    return appRole === 'student' && (!sessionEmail || !invitedEmail || sessionEmail === invitedEmail)
  }

  if (targetRole.value === 'course_director') {
    return ['director', 'course_director'].includes(appRole) && (!sessionEmail || !invitedEmail || sessionEmail === invitedEmail)
  }

  if (targetRole.value === 'staff_technician') {
    return appRole === 'staff_technician' && (!sessionEmail || !invitedEmail || sessionEmail === invitedEmail)
  }

  return false
}

function resolveSessionConflictMessage() {
  if (!auth.isAuthenticated.value) return ''
  if (isLegacy.value && targetRole.value === 'company') return ''

  const appRole = auth.appRole.value || ''
  const sessionEmail = normalizeEmail(auth.state.userEmail)
  const invitedEmail = normalizeEmail(inviteEmail.value)

  if (targetRole.value === 'company') {
    if (appRole && appRole !== 'company') {
      return 'Já existe uma sessão iniciada com outra conta. Para continuar com este convite, termine sessão e volte a abrir a ligação enviada por correio eletrónico.'
    }
    if (sessionEmail && invitedEmail && sessionEmail !== invitedEmail) {
      return 'Já existe uma sessão iniciada com outra empresa. Para continuar com este convite, termine sessão e volte a abrir a ligação enviada por correio eletrónico.'
    }
    return ''
  }

  if (!isCompatibleAuthenticatedInvite()) {
    return 'Já existe uma sessão iniciada com outra conta. Para continuar com este convite, termine sessão e volte a abrir a ligação enviada por correio eletrónico.'
  }

  return ''
}

async function continueWithCurrentSession() {
  if (!token.value || !isCompatibleAuthenticatedInvite() || accepting.value) return

  accepting.value = true
  error.value = ''
  try {
    await httpRequest('/api/invites/accept/', {
      method: 'POST',
      token: auth.state.accessToken,
      body: { token: token.value }
    })
    await router.replace(resolvePostLoginPath({
      selectedContext: auth.state.selectedContext,
      role: auth.state.role,
      actualRole: auth.state.actualRole
    }))
  } catch (caught) {
    const mapped = mapInviteError(caught, 'invalid')
    errorKind.value = mapped.kind
    error.value = mapped.message
  } finally {
    accepting.value = false
  }
}

async function signOutAndReloadInvite() {
  await auth.logout()
  await router.replace(`/invite/${token.value}`)
}

function goBack() {
  router.back()
}

function mapInviteError(caught: unknown, fallbackKind: 'unavailable' | 'expired' | 'used' | 'invalid' = 'invalid') {
  const status = caught instanceof HttpError ? caught.status : null
  const payload = caught instanceof HttpError ? caught.data : null
  const detail = extractApiErrorMessage(caught, '')
  const normalizedDetail = detail.trim().toLowerCase()

  if (status === 404) {
    return {
      kind: 'unavailable' as const,
      message: 'Este convite já não está disponível. Pode ter sido removido, expirado ou já ter sido utilizado.'
    }
  }

  if (normalizedDetail.includes('já utilizado') || normalizedDetail.includes('já aceite')) {
    return {
      kind: 'used' as const,
      message: 'Este convite já foi utilizado e não pode ser aberto novamente.'
    }
  }

  if (normalizedDetail.includes('expirado') || normalizedDetail.includes('expired')) {
    return {
      kind: 'expired' as const,
      message: 'Este convite expirou e já não pode ser utilizado.'
    }
  }

  if (normalizedDetail.includes('token inválido') || normalizedDetail.includes('invalid token') || normalizedDetail.includes('inválido')) {
    return {
      kind: status === 404 ? 'unavailable' as const : 'invalid' as const,
      message: status === 404
        ? 'Este convite já não está disponível. Pode ter sido removido, expirado ou já ter sido utilizado.'
        : 'A ligação do convite não é válida ou já não pode ser utilizada.'
    }
  }

  if (import.meta.env.DEV && detail) {
    console.debug('Invite validation error:', { status, detail, payload })
  }

  if (fallbackKind === 'unavailable') {
    return {
      kind: 'unavailable' as const,
      message: 'Este convite já não está disponível. Pode ter sido removido, expirado ou já ter sido utilizado.'
    }
  }

  return {
    kind: fallbackKind,
    message: fallbackKind === 'expired'
      ? 'Este convite expirou e já não pode ser utilizado.'
      : 'A ligação do convite não é válida ou já não pode ser utilizada.'
  }
}

onMounted(async () => {
  if (!auth.state.bootstrapped) {
    await auth.bootstrapAuth()
  }

  if (!token.value) {
    error.value = 'Convite inválido.'
    errorKind.value = 'invalid'
    return
  }

  try {
    const data = await httpRequest<InviteValidateResponse>(`/api/invites/validate/${token.value}/`)

    inviteEmail.value = data.email || ''
    courseName.value = data.meta?.course_name || ''
    targetRole.value = normalizeTargetRole(data.target_role || '')

    if (!targetRole.value) {
      error.value = 'Convite inválido.'
      errorKind.value = 'invalid'
    }

    sessionConflict.value = resolveSessionConflictMessage()

    return
  } catch (primaryError) {
    try {
      const legacy = await httpRequest<LegacyInviteResponse>(`/api/invitations/${token.value}/`)
      const legacyRole = normalizeTargetRole(legacy.role || '')

      inviteEmail.value = legacy.email || ''
      targetRole.value = legacyRole
      isLegacy.value = true

      sessionStorage.setItem('invitedEmail', inviteEmail.value)
      sessionStorage.setItem('invitationToken', token.value)

      try {
        await httpRequest(`/api/invitations/${token.value}/store/`, {
          method: 'POST',
          xsrf: true
        })
      } catch {
        // Se falhar, mantemos o fluxo de login e o backend validará o token mais à frente.
      }

      if (legacyRole === 'company') {
        sessionConflict.value = resolveSessionConflictMessage()
        await router.replace(`/company/invite/${token.value}`)
      }

      return
    } catch (legacyError) {
      const mappedPrimary = mapInviteError(primaryError, 'unavailable')
      const mappedLegacy = mapInviteError(legacyError, 'invalid')
      const mapped = primaryError instanceof HttpError ? mappedPrimary : mappedLegacy

      errorKind.value = mapped.kind
      error.value = mapped.message
    }
  }
})

const title = computed(() => {
  if (error.value) {
    if (errorKind.value === 'expired') return 'Convite expirado'
    if (errorKind.value === 'used') return 'Convite já utilizado'
    if (errorKind.value === 'unavailable') return 'Convite indisponível'
    return 'Ligação inválida'
  }

  if (targetRole.value === 'student') {
    return 'Convite de aluno'
  }

  if (targetRole.value === 'course_director') {
    return 'Convite de diretor de curso'
  }

  if (targetRole.value === 'staff_technician') {
    return 'Convite de técnico'
  }

  return 'Convite'
})

const errorDescription = computed(() => {
  if (!error.value) return inviteEmail.value ? `Convite para ${inviteEmail}` : 'Validação do convite.'

  if (targetRole.value === 'student') {
    return 'Contacte o seu Diretor de Curso para solicitar um novo convite.'
  }

  if (targetRole.value === 'company') {
    return 'Contacte a escola para solicitar um novo convite.'
  }

  if (targetRole.value === 'course_director' || targetRole.value === 'staff_technician') {
    return 'Contacte a escola para solicitar um novo convite.'
  }

  return 'Se precisar de acesso, contacte a escola para solicitar um novo convite.'
})
</script>

<template>
  <UPageCard
    :title="title"
    :description="errorDescription"
    :icon="error ? 'i-lucide-mail-warning' : 'i-lucide-mail-check'"
    variant="subtle"
  >
    <template #body>
      <div class="space-y-5">
        <UAlert
          v-if="error"
          color="warning"
          variant="soft"
          icon="i-lucide-circle-alert"
          :title="error"
        />

        <UAlert
          v-else-if="sessionConflict"
          color="warning"
          variant="soft"
          icon="i-lucide-user-round-x"
          :title="sessionConflict"
        />

        <div v-else class="space-y-3 text-sm leading-6 text-toned">
          <p v-if="isCompatibleAuthenticatedInvite()">Já existe uma sessão iniciada compatível com este convite.</p>
          <p v-else>Para continuar, inicie sessão com a conta académica correspondente.</p>
          <p v-if="courseName">
            Curso: <span class="font-medium text-highlighted">{{ courseName }}</span>
          </p>
        </div>

        <div class="flex flex-wrap gap-3">
          <UButton
            v-if="isCompatibleAuthenticatedInvite()"
            label="Continuar com esta sessão"
            :loading="accepting"
            @click="continueWithCurrentSession"
          />
          <UButton
            v-else-if="!sessionConflict"
            label="Continuar para acesso"
            @click="continueToLogin"
          />
          <UButton
            v-if="sessionConflict"
            label="Terminar sessão"
            @click="signOutAndReloadInvite"
          />
          <UButton color="neutral" variant="ghost" label="Voltar" @click="goBack" />
        </div>
      </div>
    </template>
  </UPageCard>
</template>
