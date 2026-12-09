import { describe, expect, it } from 'vitest'

import { recordedRuns } from '../testing/replayFixtures'
import { blockTexts, parseBlocks, parseInline, plainText, segmentByAnchors } from './markdown'

describe('parseBlocks', () => {
  it('reads headings, paragraphs, lists, tables and rules', () => {
    const md = [
      '# Title',
      '',
      'First line',
      'continues here [S1].',
      '',
      '## Section',
      '- one [S2]',
      '- two',
      '',
      '1. first',
      '2. second',
      '',
      '| Drug | Loss |',
      '|---|---:|',
      '| Sema | 15% [S3] |',
      '',
      '---',
    ].join('\n')
    expect(parseBlocks(md)).toEqual([
      { kind: 'heading', level: 1, text: 'Title' },
      { kind: 'paragraph', text: 'First line continues here [S1].' },
      { kind: 'heading', level: 2, text: 'Section' },
      { kind: 'list', ordered: false, items: ['one [S2]', 'two'] },
      { kind: 'list', ordered: true, items: ['first', 'second'] },
      { kind: 'table', header: ['Drug', 'Loss'], rows: [['Sema', '15% [S3]']] },
      { kind: 'rule' },
    ])
  })

  it('keeps fenced code verbatim', () => {
    expect(parseBlocks('```\n# not a heading\n```')).toEqual([{ kind: 'code', text: '# not a heading' }])
  })
})

describe('parseInline', () => {
  it('turns [S#] into citations and keeps emphasis', () => {
    expect(parseInline('A **bold** claim [S12][S3].')).toEqual([
      { kind: 'text', text: 'A ' },
      { kind: 'strong', children: [{ kind: 'text', text: 'bold' }] },
      { kind: 'text', text: ' claim ' },
      { kind: 'cite', sourceId: 'S12' },
      { kind: 'cite', sourceId: 'S3' },
      { kind: 'text', text: '.' },
    ])
  })

  it('leaves snake_case and lone asterisks alone', () => {
    expect(plainText(parseInline('a snake_case_name and 5 * 3'))).toBe('a snake_case_name and 5 * 3')
  })

  it('reads links and strips citations from plain text', () => {
    expect(plainText(parseInline('See [the trial](https://example.org) [S1].'))).toBe('See the trial.')
  })
})

describe('segmentByAnchors', () => {
  it('splits text into anchored sentences and the text between them', () => {
    const text = 'Intro. Claim one [S1]. Middle. Claim two [S2].'
    expect(segmentByAnchors(text, ['Claim two [S2].', 'Claim one [S1].'])).toEqual([
      { text: 'Intro. ', anchor: null },
      { text: 'Claim one [S1].', anchor: 'Claim one [S1].' },
      { text: ' Middle. ', anchor: null },
      { text: 'Claim two [S2].', anchor: 'Claim two [S2].' },
    ])
  })

  it('ignores anchors that are not present', () => {
    expect(segmentByAnchors('Nothing here.', ['Absent.'])).toEqual([{ text: 'Nothing here.', anchor: null }])
  })
})

// The contract between backend sentence segmentation and this renderer: every
// audited claim must land on a sentence the reader can see and click.
describe('claim anchors in recorded reports', () => {
  for (const run of recordedRuns()) {
    it(`${run.slug}: every claim anchor is found in a rendered block`, () => {
      const final = run.events.find((e) => e.type === 'final_report')
      if (final?.type !== 'final_report') throw new Error('no final report')
      const texts = parseBlocks(final.report.markdown).flatMap(blockTexts)
      const missing = final.report.claims.filter((c) => !texts.some((t) => t.includes(c.anchor)))
      expect(missing.map((c) => c.anchor)).toEqual([])
    })
  }
})
