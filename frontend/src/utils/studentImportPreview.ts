export function createEditablePreviewRows(previewResult: Record<string, any> | null | undefined) {
  if (!previewResult) return []

  return [
    ...(Array.isArray(previewResult.valid_rows) ? previewResult.valid_rows : []),
    ...(Array.isArray(previewResult.invalid_rows) ? previewResult.invalid_rows : []),
    ...(Array.isArray(previewResult.duplicate_rows) ? previewResult.duplicate_rows : [])
  ].map(row => ({ ...row }))
}

export function computePreviewCounts(rows: Array<Record<string, any>> | null | undefined) {
  const list = Array.isArray(rows) ? rows : []

  return {
    total: list.length,
    valid: list.filter(row => row.status === 'valid').length,
    invalid: list.filter(row => row.status === 'invalid' || row.status === 'out_of_scope').length,
    duplicates: list.filter(row =>
      ['duplicate_in_file', 'already_exists', 'conflicting_invite'].includes(row.status)
    ).length
  }
}

export function removePreviewRow(rows: Array<Record<string, any>> | null | undefined, rowNumber: number) {
  return (Array.isArray(rows) ? rows : []).filter(row => row.row_number !== rowNumber)
}

export function getValidPreviewRows(rows: Array<Record<string, any>> | null | undefined) {
  return (Array.isArray(rows) ? rows : []).filter(row => row.status === 'valid')
}
