import { HttpError, httpDownload } from '../lib/http'
import { extractApiErrorMessage } from '../lib/apiError'

export const FINAL_DAILY_LOG_MAP_TITLE = 'Mapa Final dos Sumários'
export const FINAL_DAILY_LOG_MAP_DESCRIPTION = 'Documento final gerado pelo sistema com base nos registos validados do estágio.'
export const FINAL_DAILY_LOG_MAP_ACTION_LABEL = 'Abrir PDF'
export const FINAL_DAILY_LOG_MAP_UNAVAILABLE_MESSAGE = 'Disponível após conclusão do estágio.'

export async function downloadFinalDailyLogMapPdf(token: string, assignmentId: number | string) {
  return httpDownload(`/api/assignments/${assignmentId}/final-daily-log-map.pdf`, { token })
}

export function summarizeFinalDailyLogMapError(caught: unknown, fallback = 'Não foi possível abrir o PDF.') {
  if (caught instanceof HttpError) {
    if (caught.status === 403) {
      return 'Este documento não está disponível na área atual.'
    }
    if (caught.status === 404) {
      return 'O estágio já não está disponível.'
    }
    if (caught.status === 409) {
      return 'O mapa final dos sumários só está disponível após a conclusão formal do estágio.'
    }
  }

  return extractApiErrorMessage(caught, fallback)
}

export function triggerFinalDailyLogMapDownload(file: { blob: Blob, filename: string | null }, assignmentId: number | string) {
  const objectUrl = window.URL.createObjectURL(file.blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = file.filename || `mapa_final_sumarios_${assignmentId}.pdf`
  link.target = '_blank'
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 1000)
}
