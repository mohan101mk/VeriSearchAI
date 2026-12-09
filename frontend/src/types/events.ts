/**
 * The SSE contract, mirrored from backend/app/schemas/events.py.
 *
 * Every event is validated at the boundary (stream or replay file) with zod, so
 * the rest of the app works with a closed discriminated union on `type`.
 */
import { z } from 'zod'

export const DEPTHS = ['quick', 'standard', 'deep'] as const
export const depthSchema = z.enum(DEPTHS)
export type Depth = z.infer<typeof depthSchema>

export const phaseSchema = z.enum(['scope', 'research', 'synthesis', 'audit', 'remediation', 'finalize'])
export type Phase = z.infer<typeof phaseSchema>

export const verdictSchema = z.enum([
  'supported',
  'partially_supported',
  'unsupported',
  'contradicted',
  'misattributed',
  'uncited',
  'fabricated_citation',
  'not_checked',
])
export type Verdict = z.infer<typeof verdictSchema>

export const claimStatusSchema = z.enum(['verified', 'needs_check', 'conflicting'])
export type ClaimStatus = z.infer<typeof claimStatusSchema>

const auditDecisionSchema = z.enum(['remediate', 'finalize'])
export const haltReasonSchema = z.enum([
  'passed',
  'loop_cap',
  'budget',
  'auditor_disabled',
  'no_claims',
  'models_unavailable',
])
export type HaltReason = z.infer<typeof haltReasonSchema>

const base = { seq: z.number().int(), elapsed_ms: z.number().int() }

// ---- domain objects carried inside events -------------------------------

export const revisionSchema = z.object({
  loop: z.number().int(),
  edit_id: z.string(),
  before: z.string(),
  after: z.string(),
  claim_ids: z.array(z.string()),
})
export type Revision = z.infer<typeof revisionSchema>

export const claimAuditSchema = z.object({
  claim_id: z.string(),
  text: z.string(),
  anchor: z.string(),
  cited_source_ids: z.array(z.string()),
  verdict: verdictSchema,
  status: claimStatusSchema,
  reasoning: z.string(),
  supporting_quote: z.string(),
  supporting_source_id: z.string().nullable(),
  suggested_source_id: z.string().nullable(),
  audit_loop: z.number().int(),
  revised: z.boolean(),
})
export type ClaimAudit = z.infer<typeof claimAuditSchema>

export const sourceEntrySchema = z.object({
  source_id: z.string(),
  url: z.string(),
  title: z.string(),
  verbatim_snippet: z.string(),
  sub_question: z.string(),
  published_date: z.string().nullable(),
  quote_verified: z.boolean(),
  cited: z.boolean(),
  citation_count: z.number().int(),
})
export type SourceEntry = z.infer<typeof sourceEntrySchema>

const auditRoundSchema = z.object({
  loop: z.number().int(),
  total: z.number().int(),
  verified: z.number().int(),
  needs_check: z.number().int(),
  conflicting: z.number().int(),
  failed_claim_ids: z.array(z.string()),
  decision: auditDecisionSchema,
  reason: z.string(),
})
export type AuditRound = z.infer<typeof auditRoundSchema>

export const reportMetricsSchema = z.object({
  faithfulness_score: z.number(),
  total_claims: z.number().int(),
  verified: z.number().int(),
  needs_check: z.number().int(),
  conflicting: z.number().int(),
  revised_claims: z.number().int(),
  audit_loops: z.number().int(),
  sources_found: z.number().int(),
  sources_cited: z.number().int(),
  spent_usd: z.number(),
  budget_usd: z.number(),
  total_tokens: z.number().int(),
  elapsed_s: z.number(),
  budget_exceeded: z.boolean(),
  audited: z.boolean(),
  halt_reason: haltReasonSchema,
})
export type ReportMetrics = z.infer<typeof reportMetricsSchema>

export const finalReportSchema = z.object({
  run_id: z.string(),
  query: z.string(),
  depth: depthSchema,
  title: z.string(),
  markdown: z.string(),
  annotated_markdown: z.string(),
  claims: z.array(claimAuditSchema),
  sources: z.array(sourceEntrySchema),
  audit_rounds: z.array(auditRoundSchema),
  revisions: z.array(revisionSchema),
  metrics: reportMetricsSchema,
  models_used: z.record(z.string(), z.string()),
  notice: z.string().nullable(),
})
export type FinalReport = z.infer<typeof finalReportSchema>

const subQuestionViewSchema = z.object({
  id: z.string(),
  question: z.string(),
  rationale: z.string(),
  search_queries: z.array(z.string()),
})
export type SubQuestionView = z.infer<typeof subQuestionViewSchema>

export const registeredSourceSchema = z.object({
  source_id: z.string(),
  url: z.string(),
  title: z.string(),
  worker_id: z.string(),
  sub_question_id: z.string(),
  snippet: z.string(),
  published_date: z.string().nullable(),
  quote_verified: z.boolean(),
})
export type RegisteredSource = z.infer<typeof registeredSourceSchema>

const remediationTargetSchema = z.object({
  claim_id: z.string(),
  claim_text: z.string(),
  verdict: verdictSchema,
  search_query: z.string(),
})
export type RemediationTarget = z.infer<typeof remediationTargetSchema>

// ---- the events ---------------------------------------------------------

const runStarted = z.object({
  ...base,
  type: z.literal('run_started'),
  run_id: z.string(),
  query: z.string(),
  depth: depthSchema,
  budget_usd: z.number(),
  max_audit_loops: z.number().int(),
  mock_mode: z.boolean(),
  models: z.record(z.string(), z.string()),
})

const phaseChange = z.object({
  ...base,
  type: z.literal('phase_change'),
  phase: phaseSchema,
  loop: z.number().int(),
  message: z.string(),
})

const scopePlanned = z.object({
  ...base,
  type: z.literal('scope_planned'),
  sub_questions: z.array(subQuestionViewSchema),
})

const workerStarted = z.object({
  ...base,
  type: z.literal('worker_started'),
  worker_id: z.string(),
  kind: z.enum(['initial', 'remediation']),
  loop: z.number().int(),
  sub_question_id: z.string(),
  question: z.string(),
  queries: z.array(z.string()),
  target_claim_ids: z.array(z.string()),
})

const sourceFound = z.object({
  ...base,
  type: z.literal('source_found'),
  worker_id: z.string(),
  query: z.string(),
  url: z.string(),
  title: z.string(),
  preview: z.string(),
})

const workerCompleted = z.object({
  ...base,
  type: z.literal('worker_completed'),
  worker_id: z.string(),
  status: z.enum(['ok', 'failed']),
  findings: z.number().int(),
  hits_seen: z.number().int(),
  notes: z.string(),
  error: z.string().nullable(),
})

const evidenceRegistered = z.object({
  ...base,
  type: z.literal('evidence_registered'),
  total: z.number().int(),
  added: z.array(registeredSourceSchema),
})

const draftReady = z.object({
  ...base,
  type: z.literal('draft_ready'),
  revision: z.number().int(),
  markdown: z.string(),
  word_count: z.number().int(),
  edits_applied: z.number().int(),
  revisions: z.array(revisionSchema),
})

const claimsExtracted = z.object({
  ...base,
  type: z.literal('claims_extracted'),
  loop: z.number().int(),
  total: z.number().int(),
  reused: z.number().int(),
})

const auditVerdict = z.object({
  ...base,
  type: z.literal('audit_verdict'),
  loop: z.number().int(),
  claim_id: z.string(),
  claim_text: z.string(),
  anchor: z.string(),
  cited_source_ids: z.array(z.string()),
  verdict: verdictSchema,
  status: claimStatusSchema,
  reasoning: z.string(),
  supporting_quote: z.string(),
  supporting_source_id: z.string().nullable(),
  suggested_source_id: z.string().nullable(),
  reused: z.boolean(),
})

const auditSummary = z.object({
  ...base,
  type: z.literal('audit_summary'),
  loop: z.number().int(),
  total: z.number().int(),
  verified: z.number().int(),
  needs_check: z.number().int(),
  conflicting: z.number().int(),
  decision: auditDecisionSchema,
  reason: z.string(),
})

const remediationPlanned = z.object({
  ...base,
  type: z.literal('remediation_planned'),
  loop: z.number().int(),
  targets: z.array(remediationTargetSchema),
})

const budgetUpdate = z.object({
  ...base,
  type: z.literal('budget_update'),
  spent_usd: z.number(),
  budget_usd: z.number(),
  total_tokens: z.number().int(),
  input_tokens: z.number().int(),
  output_tokens: z.number().int(),
  last_node: z.string(),
  last_model: z.string(),
  last_cost_usd: z.number(),
  fallback: z.boolean(),
})

const notice = z.object({
  ...base,
  type: z.literal('notice'),
  level: z.enum(['info', 'warning']),
  code: z.enum(['budget_cap', 'loop_cap', 'model_fallback', 'worker_failed', 'mock_mode', 'degraded']),
  message: z.string(),
})

const finalReport = z.object({
  ...base,
  type: z.literal('final_report'),
  report: finalReportSchema,
})

const errorEvent = z.object({
  ...base,
  type: z.literal('error'),
  message: z.string(),
  recoverable: z.boolean(),
})

export const researchEventSchema = z.discriminatedUnion('type', [
  runStarted,
  phaseChange,
  scopePlanned,
  workerStarted,
  sourceFound,
  workerCompleted,
  evidenceRegistered,
  draftReady,
  claimsExtracted,
  auditVerdict,
  auditSummary,
  remediationPlanned,
  budgetUpdate,
  notice,
  finalReport,
  errorEvent,
])

export type ResearchEvent = z.infer<typeof researchEventSchema>
export type EventType = ResearchEvent['type']
export type EventOf<T extends EventType> = Extract<ResearchEvent, { type: T }>

export type ParseResult =
  | { readonly ok: true; readonly event: ResearchEvent }
  | { readonly ok: false; readonly error: string }

export function parseEvent(raw: unknown): ParseResult {
  const result = researchEventSchema.safeParse(raw)
  if (result.success) return { ok: true, event: result.data }
  return { ok: false, error: z.prettifyError(result.error) }
}

/** Compile-time exhaustiveness guard for switches over discriminated unions. */
export function assertNever(value: never): never {
  throw new Error(`Unhandled variant: ${JSON.stringify(value)}`)
}
