import { describe, expect, it } from 'vitest'

import { resolveCompanyAreaNavigation } from '../src/utils/companyAccess'

describe('company area navigation', () => {
  it('forces onboarding when profile is incomplete', () => {
    expect(resolveCompanyAreaNavigation('/company/internships', {
      status: 'pending_review',
      profile_completed: false
    })).toBe('/company/onboarding')
  })

  it('keeps dashboard behind onboarding while profile is incomplete', () => {
    expect(resolveCompanyAreaNavigation('/company/dashboard', {
      status: 'pending_review',
      profile_completed: false
    })).toBe('/company/onboarding')
  })

  it('allows onboarding when profile is incomplete', () => {
    expect(resolveCompanyAreaNavigation('/company/onboarding', {
      status: 'pending_review',
      profile_completed: false
    })).toBe(true)
  })

  it('routes operational pages to dashboard while submitted company waits for activation', () => {
    expect(resolveCompanyAreaNavigation('/company/internships', {
      status: 'pending_review',
      profile_completed: true
    })).toBe('/company/dashboard')
  })

  it('allows dashboard while submitted company waits for activation', () => {
    expect(resolveCompanyAreaNavigation('/company/dashboard', {
      status: 'pending_review',
      profile_completed: true
    })).toBe(true)
  })

  it('hides the editable onboarding form after setup is complete', () => {
    expect(resolveCompanyAreaNavigation('/company/onboarding', {
      status: 'pending_review',
      profile_completed: true
    })).toBe('/company/dashboard')
  })

  it('allows normal company area when company is operational', () => {
    expect(resolveCompanyAreaNavigation('/company/internships', {
      status: 'approved',
      activation_status: 'active',
      active_in_active_school_year: true,
      authorized_course_count: 1,
      has_authorized_courses_in_active_school_year: true,
      profile_completed: true
    })).toBe(true)
  })

  it('blocks operational pages when the annual activation is inactive even if legacy activation remains active', () => {
    expect(resolveCompanyAreaNavigation('/company/internships', {
      status: 'approved',
      activation_status: 'active',
      active_in_active_school_year: false,
      authorized_course_count: 1,
      has_authorized_courses_in_active_school_year: true,
      profile_completed: true
    })).toBe('/company/dashboard')
  })
})
