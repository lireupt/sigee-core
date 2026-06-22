const FALLBACK_TEMPLATE = 'a{process_number}@escola.example'

function applyTemplate(template: string, processNumber: string): string {
  return template.replace('{process_number}', processNumber)
}

export function formatStudentEmailFromTemplate(
  template: string | null | undefined,
  processNumber: string | number | null | undefined
): string {
  const num = String(processNumber ?? '').trim()
  if (!num || !/^\d+$/.test(num)) return ''
  return applyTemplate(template || FALLBACK_TEMPLATE, num)
}

export function studentEmailPlaceholder(template: string | null | undefined): string {
  return applyTemplate(template || FALLBACK_TEMPLATE, '<processo>')
}
