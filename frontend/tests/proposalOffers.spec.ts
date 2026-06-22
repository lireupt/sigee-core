import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  buildProposalVacancyLabel,
  isProposalOfferCompatible,
  offerAvailableSlots,
  offerTotalSlots,
  type ProposalOfferLike
} from '../src/utils/proposalOffers'

const studentDetailSource = readFileSync(
  resolve(process.cwd(), 'src/pages/director/student-detail.vue'),
  'utf-8'
)

// Proposta do caso reportado: 4 vagas totais, 2 atribuições, já passada a `active`.
const fourSlotsTwoTaken: ProposalOfferLike = {
  status: 'active',
  course_name: 'Técnico de Suporte e Manutenção Informática',
  school_year_code: '2025/2026',
  archived_at: null,
  total_vagas: 4,
  vagas_ocupadas: 2,
  vagas_disponiveis: 2
}

describe('Disponibilidade de vagas das propostas (modal "Propor estágio")', () => {
  it('mostra a proposta de 4 vagas com 2 ocupadas como "2 vagas disponíveis de 4"', () => {
    expect(isProposalOfferCompatible(fourSlotsTwoTaken, {
      courseName: 'Técnico de Suporte e Manutenção Informática',
      schoolYear: '2025/2026'
    })).toBe(true)

    const available = offerAvailableSlots(fourSlotsTwoTaken)
    const total = offerTotalSlots(fourSlotsTwoTaken)
    expect(available).toBe(2)
    expect(total).toBe(4)
    expect(buildProposalVacancyLabel(available, total)).toBe('2 vagas disponíveis de 4')
  })

  it('singulariza o texto quando resta apenas 1 vaga', () => {
    expect(buildProposalVacancyLabel(1, 4)).toBe('1 vaga disponível de 4')
  })

  it('mantém visível uma proposta ainda no estado approved com vagas livres', () => {
    expect(isProposalOfferCompatible(
      { ...fourSlotsTwoTaken, status: 'approved' },
      { courseName: fourSlotsTwoTaken.course_name, schoolYear: '2025/2026' }
    )).toBe(true)
  })

  it('esconde a proposta quando todas as vagas estão ocupadas', () => {
    expect(isProposalOfferCompatible(
      { ...fourSlotsTwoTaken, vagas_ocupadas: 4, vagas_disponiveis: 0 },
      { courseName: fourSlotsTwoTaken.course_name, schoolYear: '2025/2026' }
    )).toBe(false)
  })

  it('esconde propostas de outro curso ou de outro ano letivo', () => {
    expect(isProposalOfferCompatible(fourSlotsTwoTaken, {
      courseName: 'Outro Curso',
      schoolYear: '2025/2026'
    })).toBe(false)
    expect(isProposalOfferCompatible(fourSlotsTwoTaken, {
      courseName: fourSlotsTwoTaken.course_name,
      schoolYear: '2024/2025'
    })).toBe(false)
  })

  it('esconde propostas arquivadas ou em estados não atribuíveis', () => {
    const opts = { courseName: fourSlotsTwoTaken.course_name, schoolYear: '2025/2026' }
    expect(isProposalOfferCompatible({ ...fourSlotsTwoTaken, archived_at: '2026-01-01' }, opts)).toBe(false)
    expect(isProposalOfferCompatible({ ...fourSlotsTwoTaken, status: 'draft' }, opts)).toBe(false)
    expect(isProposalOfferCompatible({ ...fourSlotsTwoTaken, status: 'completed' }, opts)).toBe(false)
  })

  it('calcula vagas disponíveis localmente quando o backend não as fornece', () => {
    expect(offerAvailableSlots({ slots: 4, vagas_ocupadas: 1 })).toBe(3)
    expect(offerAvailableSlots({ total_vagas: 4, vagas_ocupadas: 5 })).toBe(0)
  })

  it('volta a ficar disponível quando uma vaga é libertada (desistência/cancelamento)', () => {
    const opts = { courseName: fourSlotsTwoTaken.course_name, schoolYear: '2025/2026' }
    // Estava cheia (4/4) → indisponível.
    const full = { ...fourSlotsTwoTaken, vagas_ocupadas: 4, vagas_disponiveis: 0 }
    expect(isProposalOfferCompatible(full, opts)).toBe(false)
    // Um aluno desiste → 1 vaga livre → volta a ser atribuível.
    const freed = { ...full, vagas_ocupadas: 3, vagas_disponiveis: 1 }
    expect(isProposalOfferCompatible(freed, opts)).toBe(true)
    expect(buildProposalVacancyLabel(offerAvailableSlots(freed), offerTotalSlots(freed))).toBe('1 vaga disponível de 4')
  })

  it('a página de detalhe do aluno usa a label de vagas e pede ao backend só as disponíveis', () => {
    expect(studentDetailSource).toContain('item.vacancyLabel')
    expect(studentDetailSource).toContain('available: 1')
  })
})
