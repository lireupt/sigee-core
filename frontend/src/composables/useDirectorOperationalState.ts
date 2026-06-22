import { computed } from 'vue'
import { useAuthStore } from '../stores/auth'
import type { DirectorWaitingReason } from '../utils/identity'

const WAITING_MESSAGES: Record<NonNullable<DirectorWaitingReason>, string> = {
 no_course_scope: 'Aguarda estágio a um curso pelo Super Diretor.',
 no_class_scope:
 'Já tem curso atribuído, mas ainda aguarda estágio a uma turma para poder gerir alunos e estágios.',
 director_inactive:
 'O seu perfil de Diretor de Curso está atualmente inativo. Contacte o Super Diretor.'
}

const DEFAULT_WAITING_MESSAGE = 'Aguarda configuração do seu área de responsabilidade.'

export function useDirectorOperationalState() {
 const auth = useAuthStore()

 const state = computed(() => auth.state.directorOperationalState)

 const hasDirectorIdentity = computed(() => state.value?.hasDirectorIdentity === true)
 const hasCourseScope = computed(() => state.value?.hasCourseScope === true)
 const hasClassScope = computed(() => state.value?.hasClassScope === true)

 const canManageStudents = computed(() => state.value?.canManageStudents === true)
 const canManageAssignments = computed(() => state.value?.canManageAssignments === true)
 const canManageDailyLogs = computed(() => state.value?.canManageDailyLogs === true)
 const canManageCompanies = computed(() => state.value?.canManageCompanies !== false && hasDirectorIdentity.value)

 const waitingReason = computed<DirectorWaitingReason>(() => state.value?.waitingReason ?? null)

 const waitingMessage = computed(() => {
 const reason = waitingReason.value
 if (!reason) return ''
 return WAITING_MESSAGES[reason] ?? DEFAULT_WAITING_MESSAGE
 })

 const isOperational = computed(() => hasCourseScope.value && hasClassScope.value)

 const assignedCourses = computed(() => state.value?.assignedCourses ?? [])
 const assignedClassGroups = computed(() => state.value?.assignedClassGroups ?? [])

 return {
 state,
 hasDirectorIdentity,
 hasCourseScope,
 hasClassScope,
 canManageStudents,
 canManageAssignments,
 canManageDailyLogs,
 canManageCompanies,
 waitingReason,
 waitingMessage,
 isOperational,
 assignedCourses,
 assignedClassGroups
 }
}
