import { AlertTriangle, Check, CircleSlash, Info, LoaderCircle, X } from 'lucide-react'
import type { ReactNode } from 'react'

import { domainOf, formatDuration, HALT_LABEL, MODEL_ID_PATTERN, modelLabel, PHASE_LABEL, VERDICT_LABEL } from '../../lib/format'
import type {
  AuditPass,
  DraftView,
  NoticeView,
  RegistryEntry,
  RemediationPlan,
  RunState,
  Stage,
  WorkerView,
} from '../../state/run'
import type { Phase } from '../../types/events'
import { StatusLine, Tag } from '../ui/marks'

const PIPELINE: readonly { readonly phase: Phase; readonly text: string }[] = [
  { phase: 'scope', text: 'Split the question into focused sub-questions.' },
  { phase: 'research', text: 'Parallel workers search the web; every passage kept is filed in the register as S1, S2…' },
  { phase: 'synthesis', text: 'Write the report, citing only filed sources.' },
  { phase: 'audit', text: 'An adversarial auditor checks each claim against the exact passage it cites.' },
  { phase: 'remediation', text: 'Flagged claims, and only those, go back for targeted re-research.' },
  { phase: 'finalize', text: 'File the report with every sentence marked verified, needs check or conflicting.' },
]

export function Timeline({
  state,
  activeSourceId,
  onOpenSource,
}: {
  readonly state: RunState
  readonly activeSourceId: string | null
  readonly onOpenSource: (sourceId: string) => void
}) {
  if (state.status === 'idle') return <PipelineGuide />

  const running = state.status === 'running'
  const lastIndex = state.stages.length - 1

  return (
    <ol className="relative px-5 pt-4 pb-10" aria-label="Execution trace">
      {state.stages.length === 0 && running && (
        <li className="flex items-center gap-2 text-sm text-fog">
          <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
          Connecting…
        </li>
      )}
      {state.stages.map((stage) => (
        <StageItem
          key={stage.index}
          stage={stage}
          active={running && stage.index === lastIndex}
          figure={filedRange(state.registry.filter((e) => e.stageIndex === stage.index))}
          elapsedMs={state.elapsedMs}
          last={stage.index === lastIndex && state.status !== 'error' && state.status !== 'cancelled'}
        >
          <StageBody state={state} stage={stage} activeSourceId={activeSourceId} onOpenSource={onOpenSource} />
        </StageItem>
      ))}
      {state.status === 'error' && (
        <li className="relative pl-7">
          <span aria-hidden="true" className="absolute top-1 left-0 grid size-[15px] place-items-center bg-conflict-lift">
            <X className="size-3 text-box-deep" strokeWidth={3} />
          </span>
          <p className="text-sm font-semibold text-conflict-lift">Run failed</p>
          <p className="mt-1 text-sm whitespace-pre-line text-bone">{state.error}</p>
        </li>
      )}
      {state.status === 'cancelled' && (
        <li className="relative pl-7">
          <span aria-hidden="true" className="absolute top-1 left-0 grid size-[15px] place-items-center border border-fog">
            <CircleSlash className="size-2.5 text-fog" />
          </span>
          <p className="text-sm font-semibold text-bone">Stopped</p>
          <p className="mt-0.5 text-sm text-fog">You stopped this run. Nothing after this point was charged.</p>
        </li>
      )}
    </ol>
  )
}

function PipelineGuide() {
  return (
    <div className="px-5 pt-5 pb-10">
      <p className="max-w-[44ch] text-sm leading-relaxed text-fog">
        Each run leaves a full record here: what was searched, which passages were filed as evidence, what it cost,
        and what the auditor found.
      </p>
      <ol className="mt-5 border-l border-box-line">
        {PIPELINE.map((step) => (
          <li key={step.phase} className="relative pb-4 pl-6 last:pb-0">
            <span aria-hidden="true" className="absolute top-[0.3rem] -left-[5px] size-[9px] border border-fog/70 bg-box" />
            <p className="text-sm font-semibold text-bone">{PHASE_LABEL[step.phase]}</p>
            <p className="mt-0.5 max-w-[46ch] text-sm leading-snug text-fog">{step.text}</p>
          </li>
        ))}
      </ol>
    </div>
  )
}

/** "S1–S13 filed": the accession numbers a research stage added to the register. */
function filedRange(entries: readonly RegistryEntry[]): string | null {
  const first = entries[0]
  const last = entries.at(-1)
  if (!first || !last) return null
  return first === last ? `${first.source_id} filed` : `${first.source_id}–${last.source_id} filed`
}

function StageItem({
  stage,
  active,
  figure,
  last,
  elapsedMs,
  children,
}: {
  readonly stage: Stage
  readonly active: boolean
  readonly figure: string | null
  readonly last: boolean
  readonly elapsedMs: number
  readonly children: ReactNode
}) {
  const duration = (stage.endMs ?? elapsedMs) - stage.startMs
  return (
    <li className="relative pb-6 pl-7 last:pb-0">
      {!last && <span aria-hidden="true" className="absolute top-4 bottom-0 left-[7px] w-px bg-box-line" />}
      {/* An open box while the stage works; it fills when the stage closes. */}
      <span
        aria-hidden="true"
        className={`absolute top-[0.3rem] left-[3px] size-[9px] overflow-hidden border ${active ? 'border-buff' : 'border-bone'}`}
      >
        <span
          className={`absolute inset-0 origin-bottom bg-bone transition-transform duration-300 ease-out-quint ${active ? 'scale-y-0' : 'scale-y-100'}`}
        />
      </span>
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-sm font-semibold text-bone">
          {PHASE_LABEL[stage.phase]}
          {stage.loop > 0 && <span className="ml-1.5 font-normal text-fog">loop {stage.loop}</span>}
        </h3>
        <span className="tnum shrink-0 text-xs text-fog">
          {active && <span className="sr-only">running, </span>}
          {figure !== null && <span className="font-semibold text-buff">{figure} · </span>}
          {formatDuration(duration)}
        </span>
      </div>
      <p className="mt-0.5 text-sm leading-snug text-fog">{stage.message}</p>
      <div className="mt-2.5 space-y-3 empty:hidden">{children}</div>
    </li>
  )
}

function StageBody({
  state,
  stage,
  activeSourceId,
  onOpenSource,
}: {
  readonly state: RunState
  readonly stage: Stage
  readonly activeSourceId: string | null
  readonly onOpenSource: (sourceId: string) => void
}) {
  const at = <T extends { readonly stageIndex: number }>(items: readonly T[]): T[] =>
    items.filter((item) => item.stageIndex === stage.index)
  const notices = at(state.notices)
  const workers = at(state.workers)
  const registry = at(state.registry)

  return (
    <>
      {stage.phase === 'scope' && state.subQuestions.length > 0 && (
        <ul className="space-y-1.5">
          {state.subQuestions.map((q) => (
            <li key={q.id} className="flex gap-2 text-sm leading-snug text-bone">
              <Tag tone="record" className="mt-px">
                {q.id}
              </Tag>
              <span>{q.question}</span>
            </li>
          ))}
        </ul>
      )}
      {at(state.remediations).map((plan) => (
        <RemediationTargets key={plan.loop} plan={plan} />
      ))}
      {workers.length > 0 && (
        <ul aria-label="Search workers">
          {workers.map((w) => (
            <WorkerRow key={w.id} worker={w} />
          ))}
        </ul>
      )}
      {registry.length > 0 && (
        <RegisterLedger entries={registry} activeSourceId={activeSourceId} onOpenSource={onOpenSource} />
      )}
      {at(state.drafts).map((draft) => (
        <DraftNote
          key={draft.revision}
          draft={draft}
          revisionsInLoop={state.revisions.filter((r) => r.loop === stage.loop).length}
        />
      ))}
      {at(state.audits).map((audit) => (
        <AuditNote
          key={audit.loop}
          audit={audit}
          verdictsSoFar={audit.summary === null ? state.claims.length : 0}
        />
      ))}
      {stage.phase === 'finalize' && state.report && (
        <p className="flex items-start gap-2 text-sm text-bone">
          <Check className="mt-0.5 size-4 shrink-0 text-verified-lift" aria-hidden="true" />
          {HALT_LABEL[state.report.metrics.halt_reason]}
        </p>
      )}
      {notices.map((n) => (
        <NoticeLine key={n.seq} notice={n} />
      ))}
    </>
  )
}

function WorkerRow({ worker }: { readonly worker: WorkerView }) {
  const line = (
    <>
      <Tag tone="record">{worker.id}</Tag>
      <span className="min-w-0 truncate text-sm text-bone" title={worker.question}>
        {worker.question}
      </span>
      <span className="tnum text-xs whitespace-nowrap text-fog">
        {worker.hits.length > 0 && `${worker.hits.length} read`}
        {worker.findings !== null && ` · ${worker.findings} kept`}
      </span>
      <WorkerStatus worker={worker} />
    </>
  )
  const grid = 'grid grid-cols-[auto_minmax(0,1fr)_auto_1rem] items-center gap-x-2 py-1'
  return (
    <li>
      {worker.hits.length > 0 ? (
        <details className="group">
          <summary
            className={`${grid} cursor-pointer list-none rounded-[3px] transition-colors marker:hidden hover:bg-box-raise [&::-webkit-details-marker]:hidden`}
          >
            {line}
          </summary>
          <ul className="mt-0.5 mb-2 space-y-1 border-l border-box-line pl-3">
            {worker.hits.map((hit) => (
              <li key={hit.url} className="text-xs leading-snug">
                <span className="text-fog">{domainOf(hit.url)}</span> <span className="text-bone">{hit.title}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : (
        <div className={grid}>{line}</div>
      )}
      {worker.status === 'failed' && worker.error && (
        <p className="mb-1 text-xs text-conflict-lift">{worker.error}</p>
      )}
    </li>
  )
}

function WorkerStatus({ worker }: { readonly worker: WorkerView }) {
  switch (worker.status) {
    case 'running':
      return (
        <span className="flex shrink-0 items-center text-fog">
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
          <span className="sr-only">searching</span>
        </span>
      )
    case 'ok':
      return <Check className="size-3.5 shrink-0 text-verified-lift" aria-label="done" />
    case 'failed':
      return <X className="size-3.5 shrink-0 text-conflict-lift" aria-label="failed" />
  }
}

/** The accession ledger: passages filed under sequential S# numbers as workers report. */
function RegisterLedger({
  entries,
  activeSourceId,
  onOpenSource,
}: {
  readonly entries: readonly RegistryEntry[]
  readonly activeSourceId: string | null
  readonly onOpenSource: (sourceId: string) => void
}) {
  const columns = 'grid grid-cols-[3rem_minmax(0,1fr)_auto] items-baseline gap-x-2'
  return (
    <div>
      <p aria-hidden="true" className={`${columns} border-b border-fog/40 pb-1 text-2xs font-semibold text-fog`}>
        <span>No.</span>
        <span>Filed to the evidence register</span>
        <span>By</span>
      </p>
      <ul aria-label="Filed to the evidence register" className="divide-y divide-box-line/70 border-b border-box-line/70">
        {entries.map((entry, i) => {
          const delay = { animationDelay: `${Math.min(i, 8) * 70}ms` }
          return (
            <li key={entry.source_id} className="animate-file" style={delay}>
              <button
                type="button"
                onClick={() => onOpenSource(entry.source_id)}
                aria-current={activeSourceId === entry.source_id ? 'true' : undefined}
                className={`${columns} w-full py-1.5 text-left transition-colors hover:bg-box-raise aria-[current=true]:bg-box-raise`}
              >
                <Tag className="animate-stamp justify-self-start" style={delay}>
                  {entry.source_id}
                </Tag>
                <span className="min-w-0 text-xs leading-snug">
                  <span className="block truncate text-bone">{entry.title}</span>
                  <span className="text-fog">
                    {domainOf(entry.url)}
                    {!entry.quote_verified && ' · provider extract'}
                  </span>
                </span>
                <span className="tnum text-2xs text-fog">{entry.worker_id}</span>
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function RemediationTargets({ plan }: { readonly plan: RemediationPlan }) {
  return (
    <ul className="space-y-2">
      {plan.targets.map((t) => (
        <li key={t.claim_id} className="text-sm leading-snug">
          <div className="flex items-baseline gap-2">
            <Tag tone="record">{t.claim_id}</Tag>
            <span className="text-xs text-check-lift">{VERDICT_LABEL[t.verdict]}</span>
          </div>
          <p className="mt-1 text-bone">{t.claim_text}</p>
          <p className="mt-0.5 text-xs text-fog">
            Searching: <span className="text-bone/90">{t.search_query}</span>
          </p>
        </li>
      ))}
    </ul>
  )
}

function DraftNote({ draft, revisionsInLoop }: { readonly draft: DraftView; readonly revisionsInLoop: number }) {
  return (
    <p className="tnum text-sm text-bone">
      Draft {draft.revision} filed · {draft.wordCount} words
      {draft.revision > 1 && (
        <span className="text-fog">
          {' '}
          · {revisionsInLoop} {revisionsInLoop === 1 ? 'sentence' : 'sentences'} rewritten, the rest untouched
        </span>
      )}
    </p>
  )
}

function AuditNote({ audit, verdictsSoFar }: { readonly audit: AuditPass; readonly verdictsSoFar: number }) {
  const summary = audit.summary
  return (
    <div className="text-sm">
      <p className="tnum text-bone">
        {audit.total} claims extracted
        {audit.reused > 0 && <span className="text-fog"> · {audit.reused} unchanged, verdicts carried over</span>}
      </p>
      {summary === null ? (
        <p className="tnum mt-1 flex items-center gap-1.5 text-xs text-fog">
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
          {verdictsSoFar > 0 ? `${verdictsSoFar} of ${audit.total} checked` : 'Checking each claim against its cited passage'}
        </p>
      ) : (
        <>
          <ul className="tnum mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-bone">
            <li className="flex items-center gap-1.5">
              <StatusLine status="verified" surface="box" />
              {summary.verified} verified
            </li>
            <li className="flex items-center gap-1.5">
              <StatusLine status="needs_check" surface="box" />
              {summary.needs_check} need checking
            </li>
            <li className="flex items-center gap-1.5">
              <StatusLine status="conflicting" surface="box" />
              {summary.conflicting} conflicting
            </li>
          </ul>
          <p className={`mt-1.5 text-xs ${summary.decision === 'remediate' ? 'text-check-lift' : 'text-fog'}`}>
            {summary.reason}
          </p>
        </>
      )}
    </div>
  )
}

function NoticeLine({ notice }: { readonly notice: NoticeView }) {
  const warning = notice.level === 'warning'
  const Icon = warning ? AlertTriangle : Info
  const message = notice.code === 'model_fallback' ? prettifyModels(notice.message) : notice.message
  return (
    <p className={`flex items-start gap-1.5 text-xs leading-snug ${warning ? 'text-check-lift' : 'text-fog'}`}>
      <Icon className="mt-px size-3.5 shrink-0" aria-hidden="true" />
      {message}
    </p>
  )
}

function prettifyModels(message: string): string {
  return message.replace(MODEL_ID_PATTERN, (m) => modelLabel(m))
}
