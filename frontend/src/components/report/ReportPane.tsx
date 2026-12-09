import { RotateCcw } from 'lucide-react'

import { domainOf } from '../../lib/format'
import type { SourceView } from '../../lib/sources'
import { reportMarkdown, type RunState } from '../../state/run'
import { Tag } from '../ui/marks'
import { AuditBar } from './AuditBar'
import { EmptyState } from './EmptyState'
import { ReportBody, type Selection } from './ReportBody'

export function ReportPane({
  state,
  sources,
  selection,
  marksOn,
  onToggleMarks,
  onSelect,
  onReplay,
  onReset,
}: {
  readonly state: RunState
  readonly sources: ReadonlyMap<string, SourceView>
  readonly selection: Selection | null
  readonly marksOn: boolean
  readonly onToggleMarks: (on: boolean) => void
  readonly onSelect: (selection: Selection) => void
  readonly onReplay: (slug: string) => void
  readonly onReset: () => void
}) {
  if (state.status === 'idle') return <EmptyState onReplay={onReplay} />

  const markdown = reportMarkdown(state)
  if (markdown === null) {
    if (state.status === 'error' || state.status === 'cancelled') {
      return (
        <div className="px-6 pt-14 lg:px-10">
          <p className="max-w-[60ch] font-serif text-[1.0625rem] leading-relaxed text-ink-soft">
            {state.status === 'error'
              ? 'No report was written before the run stopped. The trace on the left shows how far it got and why.'
              : 'You stopped the run before a report was written.'}
          </p>
          <button
            type="button"
            onClick={onReset}
            className="mt-5 inline-flex h-9 items-center gap-1.5 rounded-[4px] border border-rule px-3 text-sm font-semibold text-ink transition-colors hover:border-ink-faint hover:bg-paper-shade"
          >
            <RotateCcw className="size-4" aria-hidden="true" />
            Start over
          </button>
        </div>
      )
    }
    return <ReportSkeleton message={state.stages.at(-1)?.message ?? 'Starting the run'} />
  }

  const knownSources = new Set(sources.keys())
  const register = [...sources.values()]
  const citedCount = new Map(state.report?.sources.map((s) => [s.source_id, s.citation_count]) ?? [])

  return (
    <>
      <AuditBar state={state} marksOn={marksOn} onToggleMarks={onToggleMarks} />
      <div className={`px-6 pt-9 pb-28 lg:px-10 ${marksOn ? '' : 'marks-off'}`}>
        <ReportBody
          markdown={markdown}
          claims={state.claims}
          knownSources={knownSources}
          selection={selection}
          onSelect={onSelect}
        />
        {register.length > 0 && (
          <section className="mt-14 max-w-[68ch] font-sans" aria-labelledby="register-heading">
            <h2 id="register-heading" className="border-b border-ink/70 pb-2 text-sm font-semibold text-ink">
              Evidence register
            </h2>
            <ul className="divide-y divide-rule">
              {register.map((s) => {
                const cites = citedCount.get(s.id)
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => onSelect({ sourceId: s.id, anchor: null })}
                      aria-pressed={selection?.sourceId === s.id && selection.anchor === null}
                      className="grid w-full grid-cols-[2.75rem_minmax(0,1fr)_auto] items-baseline gap-x-3 py-2.5 text-left transition-colors hover:bg-paper-shade aria-pressed:bg-paper-shade"
                    >
                      <Tag className="justify-self-start">{s.id}</Tag>
                      <span className="min-w-0 text-sm leading-snug">
                        <span className="block text-ink">{s.title}</span>
                        <span className="text-xs text-ink-faint">{domainOf(s.url)}</span>
                      </span>
                      <span className="tnum text-xs text-ink-faint">
                        {cites === undefined ? '' : cites === 0 ? 'not cited' : `cited ${cites}×`}
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </section>
        )}
      </div>
    </>
  )
}

/** Loading state: the report's shape, not a spinner. */
function ReportSkeleton({ message }: { readonly message: string }) {
  const widths = ['92%', '97%', '88%', '95%', '64%']
  return (
    <div className="px-6 pt-12 lg:px-10" aria-busy="true">
      <p className="mb-8 font-sans text-sm text-ink-soft">{message}…</p>
      <div className="max-w-[68ch] animate-pulse" aria-hidden="true">
        <div className="mb-7 h-7 w-3/4 rounded-[3px] bg-rule" />
        {[0, 1].map((p) => (
          <div key={p} className="mb-7 space-y-3">
            {widths.map((w, i) => (
              <div key={i} className="h-3 rounded-[2px] bg-rule/80" style={{ width: w }} />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
