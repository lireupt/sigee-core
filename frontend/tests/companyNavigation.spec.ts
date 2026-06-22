import { describe, expect, it } from 'vitest'

import { shouldShowCompanyOnboardingNav } from '../src/utils/companyNavigation'

describe('company navigation visibility', () => {
  it('does not show onboarding while status is still unknown', () => {
    expect(shouldShowCompanyOnboardingNav(null)).toBe(false)
  })

  it('shows onboarding in navigation while setup is incomplete', () => {
    expect(shouldShowCompanyOnboardingNav({
      status: 'pending_review',
      profile_completed: false
    })).toBe(true)
  })

  it('hides onboarding in navigation after setup is complete', () => {
    expect(shouldShowCompanyOnboardingNav({
      status: 'pending_review',
      profile_completed: true
    })).toBe(false)
  })
})
