import { describe, expect, it } from 'vitest'

import { playbackDelays } from '../data/replays'
import { recordedRuns } from '../testing/replayFixtures'
import { formatCap, formatDuration, formatUsd, MODEL_ID_PATTERN, modelLabel } from './format'
import { locateQuote } from './sources'

describe('locateQuote', () => {
  const snippet = 'The SELECT trial found that weight loss remained steady for up to four years — in adults.'

  it('finds an exact quote', () => {
    const range = locateQuote(snippet, 'weight loss remained steady')
    expect(range && snippet.slice(range[0], range[1])).toBe('weight loss remained steady')
  })

  it('tolerates case, quote marks, dashes and whitespace differences', () => {
    const range = locateQuote(snippet, '“Weight  loss remained steady for up to four years - in adults”')
    expect(range && snippet.slice(range[0], range[1])).toBe('weight loss remained steady for up to four years — in adults')
  })

  it('returns null for paraphrases and fragments too short to be evidence', () => {
    expect(locateQuote(snippet, 'weight stayed off for four years')).toBeNull()
    expect(locateQuote(snippet, 'trial')).toBeNull()
  })
})

describe('format', () => {
  it('formats money, durations and model names', () => {
    expect(formatUsd(0.0012)).toBe('$0.0012')
    expect(formatUsd(0.2038)).toBe('$0.204')
    expect(formatCap(0.3)).toBe('$0.30')
    expect(formatDuration(468_180)).toBe('7m 48s')
    expect(formatDuration(9_400)).toBe('9s')
    expect(modelLabel('gemini-3.1-pro-preview')).toBe('Gemini 3.1 Pro')
    expect(modelLabel('groq:openai/gpt-oss-120b')).toBe('GPT-OSS 120B on Groq')
    expect(modelLabel('groq:qwen/qwen3.8-27b')).toBe('Qwen3.8 27B on Groq')
    const notice = 'Judge answered by groq:qwen/qwen3.8-27b (gemini-3.6-flash unavailable), then groq:openai/gpt-oss-20b.'
    expect(notice.replace(MODEL_ID_PATTERN, (m) => modelLabel(m))).toBe(
      'Judge answered by Qwen3.8 27B on Groq (Gemini 3.6 Flash unavailable), then GPT-OSS 20B on Groq.',
    )
  })
})

describe('playbackDelays', () => {
  for (const run of recordedRuns()) {
    it(`${run.slug}: compresses a multi-minute run to well under a minute`, () => {
      const delays = playbackDelays(run.events)
      expect(delays).toHaveLength(run.events.length)
      expect(delays.every((d) => d >= 0 && d <= 1600)).toBe(true)
      const total = delays.reduce((a, b) => a + b, 0)
      expect(total).toBeLessThan(60_000)
      expect(total).toBeGreaterThan(5_000)
    })
  }
})
