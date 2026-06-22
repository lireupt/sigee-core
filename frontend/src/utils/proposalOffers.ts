// Lógica pura de disponibilidade/compatibilidade de propostas de estágio usada
// no modal "Propor estágio". Extraída do SFC para ser testável de forma isolada.
//
// Conceitos:
// - total_vagas: vagas oferecidas pela proposta (campo interno `slots`).
// - vagas_ocupadas: atribuições que ainda reservam vaga (proposta pendente ou
//   aceite); recusas/cancelamentos libertam a vaga.
// - vagas_disponiveis: total - ocupadas (nunca negativo).

export type ProposalOfferLike = {
  status?: string
  course_name?: string
  school_year_code?: string
  archived_at?: string | null
  slots?: number | null
  total_vagas?: number | null
  vagas_ocupadas?: number | null
  vagas_disponiveis?: number | null
}

// Estados de proposta que continuam abertos a novas atribuições. Uma proposta
// com várias vagas passa a "active" após a 1.ª aceitação mas mantém-se aberta
// enquanto houver vagas livres.
const ASSIGNABLE_OFFER_STATUSES = new Set(['approved', 'active'])

export function offerAvailableSlots(item: ProposalOfferLike): number {
  // Prefere o valor calculado no backend; recai no cálculo local se ausente.
  if (typeof item.vagas_disponiveis === 'number') return Math.max(item.vagas_disponiveis, 0)
  const total = Number(item.total_vagas ?? item.slots ?? 0)
  const occupied = Number(item.vagas_ocupadas ?? 0)
  return Math.max(total - occupied, 0)
}

export function offerTotalSlots(item: ProposalOfferLike): number {
  return Number(item.total_vagas ?? item.slots ?? 0)
}

function normalize(value?: string | null): string {
  return String(value || '').trim().toLowerCase()
}

export function isProposalOfferCompatible(
  item: ProposalOfferLike,
  opts: { courseName?: string | null, schoolYear?: string | null }
): boolean {
  const offerCourseName = normalize(item.course_name)
  const targetCourseName = normalize(opts.courseName)
  if (!offerCourseName || !targetCourseName) return false
  if (offerCourseName !== targetCourseName) return false

  const offerYear = String(item.school_year_code || '').trim()
  const enrollmentYear = String(opts.schoolYear || '').trim()
  if (enrollmentYear && offerYear && offerYear !== enrollmentYear) return false

  if (!ASSIGNABLE_OFFER_STATUSES.has(normalize(item.status))) return false
  if (item.archived_at) return false

  return offerAvailableSlots(item) > 0
}

export function buildProposalVacancyLabel(available: number, total: number): string {
  const noun = available === 1 ? 'vaga disponível' : 'vagas disponíveis'
  return `${available} ${noun} de ${total}`
}
