import { describe, expect, it } from 'vitest'

import { recordedRuns } from '../testing/replayFixtures'
import type { EventOf, ResearchEvent } from '../types/events'
import { draftAwaitingAudit, initialRunState, type RunState, runReducer, tallyClaims, worstStatus } from './run'

const runs = recordedRuns()

function fold(events: readonly ResearchEvent[]): RunState {
  const started = runReducer(initialRunState, {
    type: 'start',
    source: { kind: 'replay', slug: 'test', recordedAt: '' },
    query: 'q',
    depth: 'quick',
    budgetUsd: 0,
  })
  return events.reduce((state, event) => runReducer(state, { type: 'event', event }), started)
}

describe('run reducer over recorded runs', () => {
  it('ships at least one recorded run', () => {
    expect(runs.length).toBeGreaterThan(0)
  })

  for (const run of runs) {
    describe(run.slug, () => {
      const state = fold(run.events)
      const final = run.events.find((e): e is EventOf<'final_report'> => e.type === 'final_report')

      it('ends done with the final report', () => {
        expect(state.status).toBe('done')
        expect(state.error).toBeNull()
        expect(state.report).not.toBeNull()
        expect(final).toBeDefined()
      })

      it('shows exactly the claims the final report audited', () => {
        expect(state.claims).toHaveLength(final?.report.claims.length ?? -1)
        const tally = tallyClaims(state.claims)
        expect(tally.verified).toBe(final?.report.metrics.verified)
        expect(tally.needsCheck).toBe(final?.report.metrics.needs_check)
        expect(tally.conflicting).toBe(final?.report.metrics.conflicting)
      })

      it('files every registered source once, in S# order', () => {
        const ids = state.registry.map((r) => r.source_id)
        expect(new Set(ids).size).toBe(ids.length)
        expect(ids).toEqual(ids.map((_, i) => `S${i + 1}`))
        expect(ids.length).toBe(final?.report.metrics.sources_found)
      })

      it('meters the same spend the report states, split across nodes', () => {
        expect(state.meter.spentUsd).toBeCloseTo(final?.report.metrics.spent_usd ?? -1, 6)
        const byNode = state.meter.byNode.reduce((sum, n) => sum + n.usd, 0)
        // Per-charge costs are rounded to 6 dp on the wire, so the split carries rounding noise.
        expect(byNode).toBeCloseTo(state.meter.spentUsd, 4)
      })

      it('closes every stage, in order, with one audit pass per audited loop', () => {
        expect(state.stages.length).toBeGreaterThan(0)
        expect(state.stages.every((s) => s.endMs !== null && s.endMs >= s.startMs)).toBe(true)
        expect(state.stages.at(0)?.phase).toBe('scope')
        expect(state.stages.at(-1)?.phase).toBe('finalize')
        expect(state.audits.map((a) => a.loop)).toEqual(final?.report.audit_rounds.map((r) => r.loop))
      })

      it('keeps every rewrite, before and after', () => {
        expect(state.revisions).toEqual(final?.report.revisions)
      })
    })
  }
})

describe('draftAwaitingAudit', () => {
  const remediated = runs.filter((r) => r.events.filter((e) => e.type === 'draft_ready').length > 1)

  it('has a recorded run with a rewrite to check against', () => {
    expect(remediated.length).toBeGreaterThan(0)
  })

  for (const run of remediated) {
    it(`${run.slug}: flags a rewrite between its arrival and its re-audit, and nothing else`, () => {
      const drafts = run.events.flatMap((e, i) => (e.type === 'draft_ready' ? [i] : []))
      const second = drafts[1] ?? -1
      const nextExtraction = run.events.findIndex((e, i) => i > second && e.type === 'claims_extracted')

      const justRewritten = fold(run.events.slice(0, second + 1))
      const awaiting = draftAwaitingAudit(justRewritten)
      expect(awaiting?.revision).toBe(2)
      expect(awaiting?.rewritten).toBeGreaterThan(0)

      expect(draftAwaitingAudit(fold(run.events.slice(0, nextExtraction + 1)))).toBeNull()
      expect(draftAwaitingAudit(fold(run.events.slice(0, second)))).toBeNull()
    })
  }
})

describe('run reducer transitions', () => {
  const running = runReducer(initialRunState, {
    type: 'start',
    source: { kind: 'live' },
    query: 'q',
    depth: 'quick',
    budgetUsd: 0.3,
  })

  it('records a transport failure as an error', () => {
    const failed = runReducer(running, { type: 'failed', message: 'boom' })
    expect(failed.status).toBe('error')
    expect(failed.error).toBe('boom')
  })

  it('ignores events once a run has stopped', () => {
    const cancelled = runReducer(running, { type: 'cancelled' })
    const event: ResearchEvent = {
      type: 'phase_change',
      seq: 1,
      elapsed_ms: 5,
      phase: 'scope',
      loop: 0,
      message: 'late',
    }
    expect(runReducer(cancelled, { type: 'event', event })).toBe(cancelled)
  })

  it('turns an error event into a terminal state', () => {
    const errored = runReducer(running, {
      type: 'event',
      event: { type: 'error', seq: 2, elapsed_ms: 9, message: 'node failed', recoverable: false },
    })
    expect(errored.status).toBe('error')
    expect(errored.error).toBe('node failed')
  })

  it('ranks a sentence by its weakest claim', () => {
    const claim = (status: 'verified' | 'needs_check' | 'conflicting') => ({
      claimId: status,
      text: '',
      anchor: '',
      citedSourceIds: [],
      verdict: 'supported' as const,
      status,
      reasoning: '',
      supportingQuote: '',
      supportingSourceId: null,
      suggestedSourceId: null,
      loop: 0,
      reused: false,
      revised: false,
    })
    expect(worstStatus([claim('verified'), claim('needs_check')])).toBe('needs_check')
    expect(worstStatus([claim('needs_check'), claim('conflicting'), claim('verified')])).toBe('conflicting')
    expect(worstStatus([])).toBeNull()
  })
})
