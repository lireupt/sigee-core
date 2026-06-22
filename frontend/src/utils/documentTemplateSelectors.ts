export const DOCUMENT_TEMPLATE_FILTER_ALL_COURSES = '__all_courses__'
export const DOCUMENT_TEMPLATE_FILTER_ALL_YEARS = '__all_years__'
export const DOCUMENT_TEMPLATE_FILTER_ALL_STATES = '__all_states__'
export const DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE = '__global_course__'
export const DOCUMENT_TEMPLATE_FORM_ALL_YEARS = '__all_school_years__'

export type DocumentTemplateCourseOptionSource = {
  id?: number | string | null
  name?: string
  code?: string | null
}

export type DocumentTemplateSchoolYearOptionSource = {
  id?: number | string | null
  code?: string | null
}

export type DocumentTemplateSelectItem = {
  value: string
  label: string
  code: string
  search: string
}

function stringifyId(value: number | string | null | undefined) {
  if (value === null || value === undefined) return null
  const normalized = String(value).trim()
  return normalized ? normalized : null
}

export function buildDocumentTemplateCourseFilterItems(courses: DocumentTemplateCourseOptionSource[]) {
  return [
    {
      value: DOCUMENT_TEMPLATE_FILTER_ALL_COURSES,
      label: 'Todos',
      code: '',
      search: 'todos'
    },
    ...courses
      .map((course): DocumentTemplateSelectItem | null => {
        const id = stringifyId(course.id)
        if (!id) return null
        const label = String(course.name || '').trim() || `Curso ${id}`
        const code = String(course.code || '').trim()
        return {
          value: id,
          label,
          code,
          search: `${label} ${code}`.trim()
        }
      })
      .filter((item): item is DocumentTemplateSelectItem => item !== null)
  ]
}

export function buildDocumentTemplateCourseFormItems(courses: DocumentTemplateCourseOptionSource[]) {
  return [
    {
      value: DOCUMENT_TEMPLATE_FORM_GLOBAL_COURSE,
      label: 'Global',
      code: '',
      search: 'global'
    },
    ...buildDocumentTemplateCourseFilterItems(courses).filter(item => item.value !== DOCUMENT_TEMPLATE_FILTER_ALL_COURSES)
  ]
}

export function buildDocumentTemplateSchoolYearFilterItems(years: DocumentTemplateSchoolYearOptionSource[]) {
  return [
    { label: 'Todos', value: DOCUMENT_TEMPLATE_FILTER_ALL_YEARS },
    ...years
      .map((year) => {
        const id = stringifyId(year.id)
        if (!id) return null
        return {
          label: String(year.code || '').trim() || `Ano ${id}`,
          value: id
        }
      })
      .filter((item): item is { label: string, value: string } => item !== null)
  ]
}

export function buildDocumentTemplateSchoolYearFormItems(years: DocumentTemplateSchoolYearOptionSource[]) {
  return [
    { label: 'Todos', value: DOCUMENT_TEMPLATE_FORM_ALL_YEARS },
    ...buildDocumentTemplateSchoolYearFilterItems(years).filter(item => item.value !== DOCUMENT_TEMPLATE_FILTER_ALL_YEARS)
  ]
}

export function normalizeDocumentTemplateFilterValue(value: string, sentinel: string) {
  return value === sentinel ? undefined : value
}

export function normalizeDocumentTemplateFormValue(value: string, sentinel: string) {
  return value === sentinel ? null : value
}

export function hasEmptyDocumentTemplateItemValue(items: Array<{ value: string }>) {
  return items.some(item => String(item.value) === '')
}
