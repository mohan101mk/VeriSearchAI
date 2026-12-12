import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ClaimMark } from '../../state/run'
import { ReportBody } from './ReportBody'

afterEach(cleanup)

const markdown = [
  '# Heat pumps in the cold',
  '',
  'Modern units keep working at -25 °C [S1]. Efficiency halves below -15 °C [S2]. Installers are happy.',
].join('\n')

const claim = (overrides: Partial<ClaimMark>): ClaimMark => ({
  claimId: 'C1',
  text: '',
  anchor: '',
  citedSourceIds: [],
  verdict: 'supported',
  status: 'verified',
  reasoning: '',
  supportingQuote: '',
  supportingSourceId: null,
  suggestedSourceId: null,
  loop: 0,
  reused: false,
  revised: false,
  ...overrides,
})

const claims = [
  claim({ claimId: 'C1', anchor: 'Modern units keep working at -25 °C [S1].', citedSourceIds: ['S1'] }),
  claim({
    claimId: 'C2',
    anchor: 'Efficiency halves below -15 °C [S2].',
    citedSourceIds: ['S2'],
    verdict: 'contradicted',
    status: 'conflicting',
  }),
]

describe('ReportBody', () => {
  it('marks audited sentences by status and leaves unaudited text plain', () => {
    const { container } = render(
      <ReportBody
        markdown={markdown}
        claims={claims}
        knownSources={new Set(['S1', 'S2'])}
        selection={null}
        onSelect={() => {}}
      />,
    )
    const marked = [...container.querySelectorAll('.claim')].map((el) => {
      const sentence = el.cloneNode(true) as HTMLElement
      for (const badge of sentence.querySelectorAll('.claim-badge')) badge.remove()
      return [el.getAttribute('data-status'), sentence.textContent]
    })
    expect(marked).toEqual([
      ['verified', 'Modern units keep working at -25 °C S1.'],
      ['conflicting', 'Efficiency halves below -15 °C S2.'],
    ])
    expect(screen.getByRole('heading', { level: 1, name: 'Heat pumps in the cold' })).toBeTruthy()
    // Status is never colour alone: flagged sentences carry a text badge.
    expect(screen.getByRole('button', { name: 'Conflicting' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Verified' })).toBeNull()
  })

  it('opens the drawer on a citation, scoped to its sentence', () => {
    const onSelect = vi.fn()
    render(
      <ReportBody markdown={markdown} claims={claims} knownSources={new Set(['S1', 'S2'])} selection={null} onSelect={onSelect} />,
    )
    fireEvent.click(screen.getByRole('button', { name: /^Source S2/ }))
    expect(onSelect).toHaveBeenCalledWith({ sourceId: 'S2', anchor: 'Efficiency halves below -15 °C [S2].' })
  })

  it('flags a citation to a source that was never filed', () => {
    render(
      <ReportBody markdown={markdown} claims={claims} knownSources={new Set(['S1'])} selection={null} onSelect={() => {}} />,
    )
    expect(screen.getByRole('button', { name: 'S2 is not in the evidence register' })).toBeTruthy()
  })

  it('keeps a citation group on one line with the word before it, its full stop and its badge', () => {
    render(
      <ReportBody markdown={markdown} claims={claims} knownSources={new Set(['S1', 'S2'])} selection={null} onSelect={() => {}} />,
    )
    const group = (name: RegExp | string): string | null | undefined =>
      screen.getByRole('button', { name }).closest('.whitespace-nowrap')?.textContent
    expect(group(/^Source S1/)).toBe('°C S1.')
    expect(group('Conflicting')).toBe('°C S2.Conflicting')
  })

  it('never breaks a product code at its hyphen', () => {
    render(<ReportBody markdown={'# GLP-1 drugs over time'} claims={[]} knownSources={new Set()} selection={null} onSelect={() => {}} />)
    expect(screen.getByText('GLP-1').className).toContain('whitespace-nowrap')
  })
})
