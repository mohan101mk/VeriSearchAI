import { describe, expect, it } from 'vitest'

import { readDeepLink, replaySearch } from './deepLink'

const KNOWN = new Set(['glp1-long-term', 'four-day-week'])

describe('readDeepLink', () => {
  it('opens a known recorded run, finished, with a source selected', () => {
    expect(readDeepLink('?replay=glp1-long-term&view=report&source=S14', KNOWN)).toEqual({
      slug: 'glp1-long-term',
      atEnd: true,
      sourceId: 'S14',
    })
  })

  it('plays from the start by default and ignores malformed sources', () => {
    expect(readDeepLink('?replay=four-day-week&source=<script>', KNOWN)).toEqual({
      slug: 'four-day-week',
      atEnd: false,
      sourceId: null,
    })
  })

  it('ignores unknown runs and pages without a link', () => {
    expect(readDeepLink('?replay=../../etc/passwd', KNOWN)).toBeNull()
    expect(readDeepLink('', KNOWN)).toBeNull()
  })

  it('round-trips through the search string it writes', () => {
    expect(readDeepLink(replaySearch('four-day-week'), KNOWN)?.slug).toBe('four-day-week')
    expect(replaySearch(null)).toBe('')
  })
})
