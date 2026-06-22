import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  buildDocumentTemplateCourseFilterItems,
  buildDocumentTemplateCourseFormItems,
  buildDocumentTemplateSchoolYearFilterItems,
  buildDocumentTemplateSchoolYearFormItems,
  DOCUMENT_TEMPLATE_FILTER_ALL_COURSES,
  DOCUMENT_TEMPLATE_FILTER_ALL_YEARS,
  DOCUMENT_TEMPLATE_FORM_ALL_YEARS,
  DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE,
  hasEmptyDocumentTemplateItemValue,
  normalizeDocumentTemplateFilterValue,
  normalizeDocumentTemplateFormValue
} from '../src/utils/documentTemplateSelectors'

const pageSource = readFileSync(
  resolve(process.cwd(), 'src/pages/super-director/document-templates.vue'),
  'utf-8'
)

describe('Document template select policies', () => {
  it('never produces empty item values for course selectors', () => {
    const courses = [
      { id: 3, name: 'Informática', code: 'INF' },
      { id: '7', name: 'Marketing', code: 'MKT' }
    ]

    expect(hasEmptyDocumentTemplateItemValue(buildDocumentTemplateCourseFilterItems(courses))).toBe(false)
    expect(hasEmptyDocumentTemplateItemValue(buildDocumentTemplateCourseFormItems(courses))).toBe(false)
  })

  it('never produces empty item values for school year selectors', () => {
    const years = [
      { id: 5, code: '2025/2026' },
      { id: '6', code: '2026/2027' }
    ]

    expect(hasEmptyDocumentTemplateItemValue(buildDocumentTemplateSchoolYearFilterItems(years))).toBe(false)
    expect(hasEmptyDocumentTemplateItemValue(buildDocumentTemplateSchoolYearFormItems(years))).toBe(false)
  })

  it('normalizes filter sentinel values before API usage', () => {
    expect(normalizeDocumentTemplateFilterValue(DOCUMENT_TEMPLATE_FILTER_ALL_COURSES, DOCUMENT_TEMPLATE_FILTER_ALL_COURSES)).toBeUndefined()
    expect(normalizeDocumentTemplateFilterValue(DOCUMENT_TEMPLATE_FILTER_ALL_YEARS, DOCUMENT_TEMPLATE_FILTER_ALL_YEARS)).toBeUndefined()
    expect(normalizeDocumentTemplateFilterValue('12', DOCUMENT_TEMPLATE_FILTER_ALL_COURSES)).toBe('12')
  })

  it('normalizes form sentinel values before create/edit payloads', () => {
    expect(normalizeDocumentTemplateFormValue(DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE, DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE)).toBeNull()
    expect(normalizeDocumentTemplateFormValue(DOCUMENT_TEMPLATE_FORM_ALL_YEARS, DOCUMENT_TEMPLATE_FORM_ALL_YEARS)).toBeNull()
    expect(normalizeDocumentTemplateFormValue('22', DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE)).toBe('22')
  })

  it('does not define empty-string sentinel values in the page', () => {
    expect(pageSource).not.toContain("value: ''")
  })

  it('treats code as stable after creation in edit mode', () => {
    expect(pageSource).toContain(":model-value=\"form.code\"")
    expect(pageSource).toContain('readonly')
    const updateBlock = pageSource.match(/updateSuperDirectorDocumentTemplate\([\s\S]*?\{\n([\s\S]*?)\n\s*\}\)/)
    expect(updateBlock?.[1] || '').not.toContain('code: form.code')
  })
})
