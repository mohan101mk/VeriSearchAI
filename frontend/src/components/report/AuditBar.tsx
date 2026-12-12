import { Download } from 'lucide-react'
import { useId } from 'react'

import { formatPercent, HALT_LABEL } from '../../lib/format'
import { draftAwaitingAudit, type RunState, tallyClaims } from '../../state/run'
import { StatusLine } from '../ui/marks'

/** The audit ledger line above the report: what was checked and how it came out. */
export function AuditBar({
  state,
  marksOn,
  onToggleMarks,
}: {
  readonly state: RunState
  readonly marksOn: boolean
  readonly onToggleMarks: (on: boolean) => void
}) {
  const toggleId = useId()
  const report = state.report
  const audit = state.audits.at(-1) ?? null
  const tally = tallyClaims(state.claims)
  const auditing = audit !== null && audit.summary === null && state.status === 'running'
  const draft = state.drafts.at(-1)
  const awaiting = report ? null : draftAwaitingAudit(state)

  let headline: string
  if (report) {
    headline = report.metrics.audited ? `${formatPercent(report.metrics.faithfulness_score)} of claims verified` : 'Not audited'
  } else if (awaiting) {
    const n = awaiting.rewritten
    headline = `Draft ${awaiting.revision}: ${n} flagged ${n === 1 ? 'sentence' : 'sentences'} rewritten, re-audit next`
  } else if (auditing) {
    headline = `Auditing draft ${draft?.revision ?? 1}: ${state.claims.length} of ${audit.total} checked`
  } else if (audit?.summary) {
    headline = `Draft ${draft?.revision ?? 1} audited`
  } else {
    headline = `Draft ${draft?.revision ?? 1}, not yet audited`
  }

  const exportMarkdown = (): void => {
    if (!report) return
    const blob = new Blob([report.annotated_markdown], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${slugify(report.title) || 'verisearch-report'}.md`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="sticky top-0 z-10 border-b border-rule bg-paper">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 px-6 py-3 lg:px-10">
        <p className="text-sm font-semibold text-ink">{headline}</p>
        {tally.total > 0 && awaiting === null && (
          <ul className="tnum flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-soft" aria-label="Claim tally">
            <li className="flex items-center gap-1.5">
              <StatusLine status="verified" />
              {tally.verified} verified
            </li>
            <li className="flex items-center gap-1.5">
              <StatusLine status="needs_check" />
              {tally.needsCheck} need checking
            </li>
            <li className="flex items-center gap-1.5">
              <StatusLine status="conflicting" />
              {tally.conflicting} conflicting
            </li>
            {report && report.metrics.revised_claims > 0 && (
              <li>
                {report.metrics.revised_claims} revised after {report.metrics.audit_loops} re-research{' '}
                {report.metrics.audit_loops === 1 ? 'loop' : 'loops'}
              </li>
            )}
          </ul>
        )}
        <div className="ml-auto flex items-center gap-4">
          <label htmlFor={toggleId} className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink-soft select-none">
            <input
              id={toggleId}
              type="checkbox"
              role="switch"
              checked={marksOn}
              onChange={(e) => onToggleMarks(e.target.checked)}
              className="peer sr-only"
            />
            <span
              aria-hidden="true"
              className="relative h-4 w-7 rounded-full bg-rule transition-colors peer-checked:bg-ink peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ink after:absolute after:top-0.5 after:left-0.5 after:size-3 after:rounded-full after:bg-paper after:transition-transform peer-checked:after:translate-x-3"
            />
            Audit marks
          </label>
          <button
            type="button"
            onClick={exportMarkdown}
            disabled={!report}
            title={report ? 'Markdown with unverified claims marked and an audit appendix' : 'Available when the report is final'}
            className="inline-flex h-8 items-center gap-1.5 rounded-[4px] border border-rule px-2.5 text-xs font-semibold text-ink transition-colors hover:border-ink-faint hover:bg-paper-shade disabled:cursor-not-allowed disabled:text-ink-faint disabled:hover:border-rule disabled:hover:bg-transparent"
          >
            <Download className="size-3.5" aria-hidden="true" />
            Export .md
          </button>
        </div>
      </div>
      {report && report.metrics.halt_reason !== 'passed' && (
        <p className="border-t border-rule bg-paper-shade px-6 py-2 text-xs text-ink-soft lg:px-10">
          {HALT_LABEL[report.metrics.halt_reason]}
          {report.notice && ` ${report.notice}`}
        </p>
      )}
    </div>
  )
}

function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60)
}
