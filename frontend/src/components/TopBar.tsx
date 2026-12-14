import { ArrowRight, History, PenLine, Square } from 'lucide-react'
import { type FormEvent, useEffect, useId, useRef, useState } from 'react'

import type { ResearchRequest } from '../api/client'
import { REPLAYS } from '../data/replays'
import { formatCap, formatDuration, formatUsd } from '../lib/format'
import type { BackendStatus } from '../state/useHealth'
import { DEPTHS, type Depth } from '../types/events'
import { Tag } from './ui/marks'

const BUDGETS = [0.1, 0.3, 0.5, 1] as const
const DEPTH_LABEL: Readonly<Record<Depth, string>> = { quick: 'Quick', standard: 'Standard', deep: 'Deep' }
const DEPTH_HINT: Readonly<Record<Depth, string>> = {
  quick: '3 sub-questions, ~350 words',
  standard: '4 sub-questions, ~600 words',
  deep: '5 sub-questions, ~900 words',
}

export function TopBar({
  running,
  replaying,
  hasRun,
  backend,
  onRun,
  onStop,
  onReplay,
}: {
  readonly running: boolean
  readonly replaying: boolean
  /** A run is on screen: on small screens the question controls fold away behind "New question". */
  readonly hasRun: boolean
  readonly backend: BackendStatus
  readonly onRun: (request: ResearchRequest) => void
  readonly onStop: () => void
  readonly onReplay: (slug: string) => void
}) {
  const [query, setQuery] = useState('')
  const [depth, setDepth] = useState<Depth>('quick')
  const [budget, setBudget] = useState<number>(0.3)
  // Why Research did nothing, said out loud instead of a silently disabled button.
  const [hint, setHint] = useState<string | null>(null)
  const [composing, setComposing] = useState(false)
  const folded = hasRun && !composing
  const queryRef = useRef<HTMLInputElement>(null)
  const queryId = useId()
  const budgetId = useId()
  const hintId = useId()

  useEffect(() => {
    if (composing) queryRef.current?.focus()
  }, [composing])

  const offline = backend.kind === 'offline'
  const ready = !offline && query.trim().length >= 3

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault()
    if (running) return
    if (offline) {
      setHint('The research backend is offline. Recorded runs still work.')
      return
    }
    if (query.trim().length < 3) {
      setHint('Type a research question first.')
      queryRef.current?.focus()
      return
    }
    setHint(null)
    setComposing(false)
    onRun({ query: query.trim(), depth, budget_usd: budget, max_audit_loops: 2, enable_auditor: true })
  }

  return (
    <header className="on-box border-b border-box-line bg-box-deep text-bone">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 px-4 py-3 lg:flex-nowrap lg:px-5">
        <div className="flex shrink-0 items-baseline gap-2">
          <span className="text-[1.0625rem] font-bold tracking-[-0.01em]">VeriSearch</span>
          {backend.kind === 'online' && backend.health.mock_mode && !replaying && (
            <span
              title="No API keys found: live runs use deterministic mock search and models. Recorded runs are real."
              className="rounded-[3px] border border-check-lift/60 px-1.5 text-2xs font-semibold text-check-lift"
            >
              Mock backend
            </span>
          )}
        </div>

        {folded && (
          <button
            type="button"
            onClick={running ? onStop : () => setComposing(true)}
            className="ml-auto inline-flex h-9 items-center gap-1.5 rounded-[4px] border border-fog/40 px-3 text-sm font-semibold text-bone transition-colors hover:border-bone hover:bg-box-raise lg:hidden"
          >
            {running ? (
              <Square className="size-3.5" aria-hidden="true" fill="currentColor" />
            ) : (
              <PenLine className="size-4" aria-hidden="true" />
            )}
            {running ? 'Stop' : 'New question'}
          </button>
        )}

        <form
          onSubmit={submit}
          className={`relative order-3 flex w-full min-w-0 flex-wrap items-center gap-2 lg:order-none lg:flex-1 lg:flex-nowrap ${folded ? 'max-lg:hidden' : ''}`}
        >
          <label htmlFor={queryId} className="sr-only">
            Research question
          </label>
          <input
            id={queryId}
            ref={queryRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setHint(null)
            }}
            aria-invalid={hint !== null && !offline}
            aria-describedby={hintId}
            placeholder="Ask a research question, e.g. How safe are home heat pumps in very cold climates?"
            minLength={3}
            maxLength={500}
            autoComplete="off"
            disabled={running}
            className="h-9 min-w-0 flex-1 basis-full rounded-[4px] border border-box-line bg-box px-3 text-sm text-bone placeholder:text-fog/80 hover:border-fog/50 focus:border-buff focus:outline-none disabled:opacity-60 sm:basis-auto"
          />

          <fieldset className="flex h-9 shrink-0 items-stretch rounded-[4px] border border-box-line p-0.5" disabled={running}>
            <legend className="sr-only">Research depth</legend>
            {DEPTHS.map((d) => (
              <label
                key={d}
                title={DEPTH_HINT[d]}
                className="flex cursor-pointer items-center rounded-[3px] px-2.5 text-xs font-medium text-fog transition-colors hover:text-bone has-[:checked]:bg-box-raise has-[:checked]:text-bone has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-buff has-[:disabled]:cursor-not-allowed"
              >
                <input
                  type="radio"
                  name="depth"
                  value={d}
                  checked={depth === d}
                  onChange={() => setDepth(d)}
                  className="sr-only"
                />
                {DEPTH_LABEL[d]}
              </label>
            ))}
          </fieldset>

          <label htmlFor={budgetId} className="sr-only">
            Budget cap
          </label>
          <select
            id={budgetId}
            value={budget}
            onChange={(e) => setBudget(Number(e.target.value))}
            disabled={running}
            className="tnum h-9 shrink-0 rounded-[4px] border border-box-line bg-box px-2 text-xs font-medium text-bone hover:border-fog/50 focus:border-buff focus:outline-none disabled:opacity-60"
          >
            {BUDGETS.map((b) => (
              <option key={b} value={b}>
                Cap {formatCap(b)}
              </option>
            ))}
          </select>

          {running ? (
            <button
              type="button"
              onClick={onStop}
              className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-[4px] border border-fog/40 max-sm:flex-1 px-3.5 text-sm font-semibold text-bone transition-colors hover:border-bone hover:bg-box-raise active:bg-box"
            >
              <Square className="size-3.5" aria-hidden="true" fill="currentColor" />
              Stop
            </button>
          ) : (
            <button
              type="submit"
              aria-disabled={!ready}
              aria-describedby={hintId}
              className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-[4px] bg-buff px-3.5 max-sm:flex-1 text-sm font-semibold text-buff-ink transition-colors hover:bg-buff-deep active:translate-y-px aria-disabled:bg-box-raise aria-disabled:text-fog aria-disabled:hover:bg-box-raise"
            >
              Research
              <ArrowRight className="size-4" aria-hidden="true" />
            </button>
          )}
          <div id={hintId} role="status" className="pointer-events-none absolute top-full left-0 z-20 mt-1.5">
            {hint !== null && (
              <p className="rounded-[3px] border border-check-lift/50 bg-box-deep px-2 py-1 text-xs text-check-lift">{hint}</p>
            )}
          </div>
        </form>

        <ReplayMenu onReplay={onReplay} offline={offline} compact={folded} />
      </div>
    </header>
  )
}

function ReplayMenu({
  onReplay,
  offline,
  compact,
}: {
  readonly onReplay: (slug: string) => void
  readonly offline: boolean
  /** Icon only on small screens, to share the row with "New question". */
  readonly compact: boolean
}) {
  const menuId = useId()
  return (
    <div className={`flex shrink-0 items-center gap-3 lg:ml-0 ${compact ? '' : 'ml-auto'}`}>
      {offline && <span className="hidden text-xs text-fog xl:inline">Backend offline</span>}
      <button
        type="button"
        popoverTarget={menuId}
        className="inline-flex h-9 items-center gap-1.5 rounded-[4px] px-2.5 text-sm font-medium text-fog transition-colors hover:bg-box-raise hover:text-bone"
      >
        <History className="size-4" aria-hidden="true" />
        <span className={compact ? 'max-sm:sr-only' : ''}>Recorded runs</span>
      </button>
      <div
        id={menuId}
        popover="auto"
        className="on-box fixed inset-auto top-14 right-4 m-0 w-[min(26rem,calc(100vw-2rem))] rounded-[6px] border border-fog/45 bg-box-deep p-1.5 text-bone"
      >
        <p className="px-2.5 pt-1.5 pb-2 text-xs text-fog">Real runs, recorded with live models and search. No API keys needed.</p>
        <ul>
          {REPLAYS.map((r) => (
            <li key={r.slug}>
              <button
                type="button"
                popoverTarget={menuId}
                popoverTargetAction="hide"
                onClick={() => onReplay(r.slug)}
                className="w-full rounded-[4px] px-2.5 py-2 text-left transition-colors hover:bg-box-raise"
              >
                <span className="block text-sm leading-snug font-medium text-bone">{r.question}</span>
                <span className="tnum mt-1 flex flex-wrap items-center gap-x-1.5 text-xs text-fog">
                  <Tag>S1–S{r.sources}</Tag>
                  <span>
                    filed · {r.verified}/{r.claims} claims verified · {r.revised} revised · {formatUsd(r.spent_usd)} ·{' '}
                    {formatDuration(r.elapsed_s * 1000)}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
