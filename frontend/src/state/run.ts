/**
 * The run state machine. One reducer folds the typed event stream (live or
 * replayed) into everything the workspace renders; no component re-derives
 * run state from raw events.
 */
import {
  assertNever,
  type ClaimAudit,
  type ClaimStatus,
  type Depth,
  type EventOf,
  type FinalReport,
  type Phase,
  type RegisteredSource,
  type RemediationTarget,
  type ResearchEvent,
  type Revision,
  type SubQuestionView,
  type Verdict,
} from '../types/events'

export type RunSource =
  | { readonly kind: 'live' }
  | { readonly kind: 'replay'; readonly slug: string; readonly recordedAt: string }

export type RunStatus = 'idle' | 'running' | 'done' | 'error' | 'cancelled'

export interface Stage {
  readonly index: number
  readonly phase: Phase
  readonly loop: number
  readonly message: string
  readonly startMs: number
  readonly endMs: number | null
}

export interface SourceHit {
  readonly url: string
  readonly title: string
  readonly preview: string
  readonly query: string
}

export interface WorkerView {
  readonly id: string
  readonly stageIndex: number
  readonly kind: 'initial' | 'remediation'
  readonly loop: number
  readonly subQuestionId: string
  readonly question: string
  readonly queries: readonly string[]
  readonly targetClaimIds: readonly string[]
  readonly status: 'running' | 'ok' | 'failed'
  readonly hits: readonly SourceHit[]
  readonly findings: number | null
  readonly notes: string
  readonly error: string | null
  readonly startMs: number
  readonly endMs: number | null
}

export interface RegistryEntry extends RegisteredSource {
  readonly stageIndex: number
  readonly loop: number
  readonly registeredMs: number
}

/** One audited claim, the same shape whether it came from a live verdict or the final report. */
export interface ClaimMark {
  readonly claimId: string
  readonly text: string
  readonly anchor: string
  readonly citedSourceIds: readonly string[]
  readonly verdict: Verdict
  readonly status: ClaimStatus
  readonly reasoning: string
  readonly supportingQuote: string
  readonly supportingSourceId: string | null
  readonly suggestedSourceId: string | null
  readonly loop: number
  readonly reused: boolean
  readonly revised: boolean
}

export interface AuditPass {
  readonly loop: number
  readonly stageIndex: number
  readonly total: number
  readonly reused: number
  readonly summary: EventOf<'audit_summary'> | null
}

export interface RemediationPlan {
  readonly loop: number
  readonly stageIndex: number
  readonly targets: readonly RemediationTarget[]
}

export interface DraftView {
  readonly revision: number
  readonly markdown: string
  readonly wordCount: number
  readonly stageIndex: number
}

export interface NoticeView {
  readonly seq: number
  readonly stageIndex: number
  readonly level: 'info' | 'warning'
  readonly code: EventOf<'notice'>['code']
  readonly message: string
}

export interface Meter {
  readonly spentUsd: number
  readonly budgetUsd: number
  readonly totalTokens: number
  readonly inputTokens: number
  readonly outputTokens: number
  readonly lastModel: string | null
  /** Spend per graph node, in first-charged order. */
  readonly byNode: readonly { readonly node: string; readonly usd: number; readonly calls: number }[]
}

export interface RunState {
  readonly status: RunStatus
  readonly source: RunSource
  readonly runId: string | null
  readonly query: string
  readonly depth: Depth
  readonly maxAuditLoops: number
  readonly mockMode: boolean
  readonly models: Readonly<Record<string, string>>
  readonly stages: readonly Stage[]
  readonly subQuestions: readonly SubQuestionView[]
  readonly workers: readonly WorkerView[]
  readonly registry: readonly RegistryEntry[]
  readonly drafts: readonly DraftView[]
  readonly revisions: readonly Revision[]
  /** Verdicts for the draft currently under audit (reset at each audit pass). */
  readonly claims: readonly ClaimMark[]
  readonly audits: readonly AuditPass[]
  readonly remediations: readonly RemediationPlan[]
  readonly meter: Meter
  readonly notices: readonly NoticeView[]
  readonly report: FinalReport | null
  readonly error: string | null
  readonly elapsedMs: number
}

export type RunAction =
  | {
      readonly type: 'start'
      readonly source: RunSource
      readonly query: string
      readonly depth: Depth
      readonly budgetUsd: number
    }
  | { readonly type: 'event'; readonly event: ResearchEvent }
  | { readonly type: 'failed'; readonly message: string }
  | { readonly type: 'cancelled' }
  | { readonly type: 'reset' }

const emptyMeter = (budgetUsd: number): Meter => ({
  spentUsd: 0,
  budgetUsd,
  totalTokens: 0,
  inputTokens: 0,
  outputTokens: 0,
  lastModel: null,
  byNode: [],
})

export const initialRunState: RunState = {
  status: 'idle',
  source: { kind: 'live' },
  runId: null,
  query: '',
  depth: 'standard',
  maxAuditLoops: 2,
  mockMode: false,
  models: {},
  stages: [],
  subQuestions: [],
  workers: [],
  registry: [],
  drafts: [],
  revisions: [],
  claims: [],
  audits: [],
  remediations: [],
  meter: emptyMeter(0),
  notices: [],
  report: null,
  error: null,
  elapsedMs: 0,
}

export function claimFromVerdict(event: EventOf<'audit_verdict'>, revisions: readonly Revision[]): ClaimMark {
  return {
    claimId: event.claim_id,
    text: event.claim_text,
    anchor: event.anchor,
    citedSourceIds: event.cited_source_ids,
    verdict: event.verdict,
    status: event.status,
    reasoning: event.reasoning,
    supportingQuote: event.supporting_quote,
    supportingSourceId: event.supporting_source_id,
    suggestedSourceId: event.suggested_source_id,
    loop: event.loop,
    reused: event.reused,
    revised: revisions.some((r) => r.after !== '' && r.after.includes(event.anchor)),
  }
}

export function claimFromAudit(audit: ClaimAudit): ClaimMark {
  return {
    claimId: audit.claim_id,
    text: audit.text,
    anchor: audit.anchor,
    citedSourceIds: audit.cited_source_ids,
    verdict: audit.verdict,
    status: audit.status,
    reasoning: audit.reasoning,
    supportingQuote: audit.supporting_quote,
    supportingSourceId: audit.supporting_source_id,
    suggestedSourceId: audit.suggested_source_id,
    loop: audit.audit_loop,
    reused: false,
    revised: audit.revised,
  }
}

const lastIndex = (stages: readonly Stage[]): number => Math.max(0, stages.length - 1)

function closeStages(stages: readonly Stage[], atMs: number): Stage[] {
  return stages.map((s) => (s.endMs === null ? { ...s, endMs: atMs } : s))
}

function chargeNode(meter: Meter, event: EventOf<'budget_update'>): Meter {
  const existing = meter.byNode.find((n) => n.node === event.last_node)
  const byNode = existing
    ? meter.byNode.map((n) =>
        n.node === event.last_node ? { ...n, usd: n.usd + event.last_cost_usd, calls: n.calls + 1 } : n,
      )
    : [...meter.byNode, { node: event.last_node, usd: event.last_cost_usd, calls: 1 }]
  return {
    spentUsd: event.spent_usd,
    budgetUsd: event.budget_usd,
    totalTokens: event.total_tokens,
    inputTokens: event.input_tokens,
    outputTokens: event.output_tokens,
    lastModel: event.last_model || meter.lastModel,
    byNode,
  }
}

function applyEvent(state: RunState, event: ResearchEvent): RunState {
  const at = event.elapsed_ms
  const s: RunState = { ...state, elapsedMs: Math.max(state.elapsedMs, at) }
  const stageIndex = lastIndex(s.stages)

  switch (event.type) {
    case 'run_started':
      return {
        ...s,
        runId: event.run_id,
        query: event.query,
        depth: event.depth,
        maxAuditLoops: event.max_audit_loops,
        mockMode: event.mock_mode,
        models: event.models,
        meter: emptyMeter(event.budget_usd),
      }

    case 'phase_change': {
      const stages = closeStages(s.stages, at)
      return {
        ...s,
        stages: [
          ...stages,
          { index: stages.length, phase: event.phase, loop: event.loop, message: event.message, startMs: at, endMs: null },
        ],
      }
    }

    case 'scope_planned':
      return { ...s, subQuestions: event.sub_questions }

    case 'worker_started':
      return {
        ...s,
        workers: [
          ...s.workers.filter((w) => w.id !== event.worker_id),
          {
            id: event.worker_id,
            stageIndex,
            kind: event.kind,
            loop: event.loop,
            subQuestionId: event.sub_question_id,
            question: event.question,
            queries: event.queries,
            targetClaimIds: event.target_claim_ids,
            status: 'running',
            hits: [],
            findings: null,
            notes: '',
            error: null,
            startMs: at,
            endMs: null,
          },
        ],
      }

    case 'source_found':
      return {
        ...s,
        workers: s.workers.map((w) =>
          w.id === event.worker_id
            ? { ...w, hits: [...w.hits, { url: event.url, title: event.title, preview: event.preview, query: event.query }] }
            : w,
        ),
      }

    case 'worker_completed':
      return {
        ...s,
        workers: s.workers.map((w) =>
          w.id === event.worker_id
            ? { ...w, status: event.status, findings: event.findings, notes: event.notes, error: event.error, endMs: at }
            : w,
        ),
      }

    case 'evidence_registered': {
      const known = new Set(s.registry.map((r) => r.source_id))
      const loop = s.stages[stageIndex]?.loop ?? 0
      const added = event.added
        .filter((r) => !known.has(r.source_id))
        .map((r) => ({ ...r, stageIndex, loop, registeredMs: at }))
      return { ...s, registry: [...s.registry, ...added] }
    }

    case 'draft_ready':
      return {
        ...s,
        drafts: [
          ...s.drafts,
          { revision: event.revision, markdown: event.markdown, wordCount: event.word_count, stageIndex },
        ],
        revisions: [...s.revisions, ...event.revisions],
      }

    case 'claims_extracted':
      return {
        ...s,
        claims: [],
        audits: [...s.audits, { loop: event.loop, stageIndex, total: event.total, reused: event.reused, summary: null }],
      }

    case 'audit_verdict':
      return {
        ...s,
        claims: [...s.claims.filter((c) => c.claimId !== event.claim_id), claimFromVerdict(event, s.revisions)],
      }

    case 'audit_summary': {
      const audits = s.audits.some((a) => a.loop === event.loop)
        ? s.audits.map((a) => (a.loop === event.loop ? { ...a, summary: event } : a))
        : [...s.audits, { loop: event.loop, stageIndex, total: event.total, reused: 0, summary: event }]
      return { ...s, audits }
    }

    case 'remediation_planned':
      return { ...s, remediations: [...s.remediations, { loop: event.loop, stageIndex, targets: event.targets }] }

    case 'budget_update':
      return { ...s, meter: chargeNode(s.meter, event) }

    case 'notice':
      return {
        ...s,
        notices: [
          ...s.notices,
          { seq: event.seq, stageIndex, level: event.level, code: event.code, message: event.message },
        ],
      }

    case 'final_report':
      return {
        ...s,
        status: 'done',
        stages: closeStages(s.stages, at),
        report: event.report,
        claims: event.report.claims.map(claimFromAudit),
        revisions: event.report.revisions,
        elapsedMs: Math.max(s.elapsedMs, Math.round(event.report.metrics.elapsed_s * 1000)),
      }

    case 'error':
      return { ...s, status: 'error', stages: closeStages(s.stages, at), error: event.message }

    default:
      return assertNever(event)
  }
}

export function runReducer(state: RunState, action: RunAction): RunState {
  switch (action.type) {
    case 'start':
      return {
        ...initialRunState,
        status: 'running',
        source: action.source,
        query: action.query,
        depth: action.depth,
        meter: emptyMeter(action.budgetUsd),
      }
    case 'event':
      // Late events after a terminal state (e.g. a replay skipped to the end) are ignored.
      if (state.status !== 'running') return state
      return applyEvent(state, action.event)
    case 'failed':
      if (state.status !== 'running') return state
      return { ...state, status: 'error', error: action.message, stages: closeStages(state.stages, state.elapsedMs) }
    case 'cancelled':
      if (state.status !== 'running') return state
      return { ...state, status: 'cancelled', stages: closeStages(state.stages, state.elapsedMs) }
    case 'reset':
      return initialRunState
    default:
      return assertNever(action)
  }
}

// ---- selectors ----------------------------------------------------------

export const currentDraft = (state: RunState): DraftView | null => state.drafts.at(-1) ?? null

/** The markdown the report pane shows: the final report once it exists, else the latest draft. */
export function reportMarkdown(state: RunState): string | null {
  return state.report?.markdown ?? currentDraft(state)?.markdown ?? null
}

export interface ClaimTally {
  readonly total: number
  readonly verified: number
  readonly needsCheck: number
  readonly conflicting: number
}

/**
 * The newest draft when it is a rewrite the auditor has not started on yet.
 * Audit pass `loop` checks draft `loop + 1`, so a newer draft means the claim
 * marks on screen still describe the previous one.
 */
export function draftAwaitingAudit(state: RunState): { readonly revision: number; readonly rewritten: number } | null {
  const draft = state.drafts.at(-1)
  const audit = state.audits.at(-1)
  if (draft === undefined || audit === undefined || draft.revision <= audit.loop + 1) return null
  return {
    revision: draft.revision,
    rewritten: state.revisions.filter((r) => r.loop === draft.revision - 1).length,
  }
}

export function tallyClaims(claims: readonly ClaimMark[]): ClaimTally {
  let verified = 0
  let needsCheck = 0
  let conflicting = 0
  for (const c of claims) {
    if (c.status === 'verified') verified += 1
    else if (c.status === 'needs_check') needsCheck += 1
    else conflicting += 1
  }
  return { total: claims.length, verified, needsCheck, conflicting }
}

const STATUS_RANK: Readonly<Record<ClaimStatus, number>> = { verified: 0, needs_check: 1, conflicting: 2 }

/** The worst status among several claims (a sentence is as weak as its weakest claim). */
export function worstStatus(claims: readonly ClaimMark[]): ClaimStatus | null {
  let worst: ClaimStatus | null = null
  for (const c of claims) {
    if (worst === null || STATUS_RANK[c.status] > STATUS_RANK[worst]) worst = c.status
  }
  return worst
}
