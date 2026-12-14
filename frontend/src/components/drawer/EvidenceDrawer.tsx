import { ArrowUpRight, X } from 'lucide-react'
import { type ReactNode, useEffect, useId, useRef } from 'react'

import { domainOf, formatDate, STATUS_LABEL, VERDICT_LABEL } from '../../lib/format'
import { locateQuote, type SourceView } from '../../lib/sources'
import { parseInline, plainText } from '../../report/markdown'
import { type ClaimMark, worstStatus } from '../../state/run'
import type { Revision } from '../../types/events'
import type { Selection } from '../report/ReportBody'
import { AccessionNo, StatusLine, Tag } from '../ui/marks'

export function EvidenceDrawer({
  selection,
  sources,
  claims,
  revisions,
  onSelect,
  onClose,
}: {
  readonly selection: Selection
  readonly sources: ReadonlyMap<string, SourceView>
  readonly claims: readonly ClaimMark[]
  readonly revisions: readonly Revision[]
  readonly onSelect: (selection: Selection) => void
  readonly onClose: () => void
}) {
  const titleId = useId()
  const closeRef = useRef<HTMLButtonElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  // Move focus into the drawer when it opens; hand it back when it closes.
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    closeRef.current?.focus({ preventScroll: true })
    return () => previous?.focus({ preventScroll: true })
  }, [])

  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 })
  }, [selection.anchor, selection.sourceId])

  const anchorClaims = selection.anchor === null ? [] : claims.filter((c) => c.anchor === selection.anchor)
  const citedIds =
    selection.anchor === null
      ? []
      : [...new Set(anchorClaims.flatMap((c) => c.citedSourceIds).concat(citedInAnchor(selection.anchor)))]
  const source = selection.sourceId === null ? null : (sources.get(selection.sourceId) ?? null)
  const relevantClaims =
    selection.anchor !== null
      ? anchorClaims
      : claims.filter((c) => selection.sourceId !== null && c.citedSourceIds.includes(selection.sourceId))
  const quotes = source
    ? relevantClaims
        .filter((c) => (c.supportingSourceId ?? c.citedSourceIds[0]) === source.id && c.supportingQuote !== '')
        .map((c) => c.supportingQuote)
    : []

  return (
    <aside
      role="dialog"
      aria-modal="false"
      aria-labelledby={titleId}
      className="fixed inset-y-0 right-0 z-30 flex w-[min(32rem,100vw)] animate-drawer flex-col border-l border-rule bg-paper shadow-[-24px_0_48px_-24px_rgb(23_33_43/0.28)]"
    >
      <header className="flex min-h-14 items-center justify-between gap-3 border-b border-rule px-6 py-3">
        {selection.anchor === null && source ? (
          <h2 id={titleId} className="flex items-center gap-2.5">
            <AccessionNo>{source.id}</AccessionNo>
            <span className="text-sm font-semibold text-ink-soft">in the evidence register</span>
          </h2>
        ) : (
          <h2 id={titleId} className="text-sm font-semibold text-ink">
            {selection.anchor === null ? 'Unfiled citation' : 'Claim and evidence'}
          </h2>
        )}
        <button
          ref={closeRef}
          type="button"
          onClick={onClose}
          aria-label="Close evidence panel"
          className="grid size-8 place-items-center rounded-[4px] text-ink-soft transition-colors hover:bg-paper-shade hover:text-ink"
        >
          <X className="size-4" aria-hidden="true" />
        </button>
      </header>

      <div ref={scrollRef} className="flex-1 overflow-y-auto overscroll-contain px-6 pt-5 pb-12">
        {selection.anchor !== null && (
          <SentenceBlock anchor={selection.anchor} claims={anchorClaims}>
            {citedIds.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-ink-faint">
                <span className="mr-1">Cites</span>
                {citedIds.map((id) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onSelect({ anchor: selection.anchor, sourceId: id })}
                    aria-pressed={selection.sourceId === id}
                    className="rounded-[3px] outline-offset-1 transition-opacity aria-[pressed=false]:opacity-55 aria-[pressed=false]:hover:opacity-100"
                  >
                    <Tag>{id}</Tag>
                  </button>
                ))}
              </div>
            )}
          </SentenceBlock>
        )}

        {source ? (
          <SourceBlock source={source} quotes={quotes} headline={selection.anchor !== null} />
        ) : (
          selection.sourceId !== null && (
            <p className="mt-6 rounded-[4px] border border-dashed border-conflict px-3 py-2.5 text-sm text-conflict">
              {selection.sourceId} is not in the evidence register. The draft cited a source that was never filed.
            </p>
          )
        )}

        {relevantClaims.length > 0 ? (
          <section className="mt-8" aria-label="Auditor verdicts">
            <h3 className="border-b border-rule pb-2 text-xs font-semibold text-ink-soft">
              {selection.anchor === null
                ? `Claims citing ${selection.sourceId ?? 'this source'}`
                : relevantClaims.length === 1
                  ? 'Auditor verdict'
                  : `Auditor verdicts on ${relevantClaims.length} claims`}
            </h3>
            <ul className="divide-y divide-rule">
              {relevantClaims.map((claim) => (
                <ClaimVerdict
                  key={claim.claimId}
                  claim={claim}
                  revision={findRevision(revisions, claim.anchor)}
                  onOpenSource={(id) => onSelect({ anchor: selection.anchor, sourceId: id })}
                  showSentence={selection.anchor === null}
                  onOpenSentence={() => onSelect({ anchor: claim.anchor, sourceId: selection.sourceId })}
                />
              ))}
            </ul>
          </section>
        ) : (
          <p className="mt-8 text-sm text-ink-faint">
            {selection.anchor === null ? 'No audited claim cites this source.' : 'This sentence has not been audited yet.'}
          </p>
        )}
      </div>
    </aside>
  )
}

function lastWord(text: string): string {
  return /\S+$/.exec(text.trimEnd())?.[0] ?? ''
}

function leadingWords(text: string): string {
  const trimmed = text.trimEnd()
  return trimmed.slice(0, trimmed.length - lastWord(trimmed).length)
}

function citedInAnchor(anchor: string): string[] {
  return parseInline(anchor).flatMap((node) => (node.kind === 'cite' ? [node.sourceId] : []))
}

function findRevision(revisions: readonly Revision[], anchor: string): Revision | null {
  return revisions.findLast((r) => r.after !== '' && (r.after.includes(anchor) || anchor.includes(r.after))) ?? null
}

function SentenceBlock({
  anchor,
  claims,
  children,
}: {
  readonly anchor: string
  readonly claims: readonly ClaimMark[]
  readonly children: ReactNode
}) {
  const status = worstStatus(claims)
  return (
    <section aria-label="The sentence">
      {status && (
        <p className="mb-2 flex items-center gap-2 text-xs font-semibold text-ink-soft">
          <StatusLine status={status} />
          {STATUS_LABEL[status]}
        </p>
      )}
      <p className="font-serif text-[1.125rem] leading-[1.6] text-ink">{plainText(parseInline(anchor)).trim()}</p>
      {children}
    </section>
  )
}

function SourceBlock({
  source,
  quotes,
  headline,
}: {
  readonly source: SourceView
  readonly quotes: readonly string[]
  /** Lead with the accession number (when the drawer's own heading is the claim). */
  readonly headline: boolean
}) {
  const ranges = mergeRanges(
    quotes.map((q) => locateQuote(source.snippet, q)).filter((r): r is readonly [number, number] => r !== null),
  )
  return (
    <section className={headline ? 'mt-8 border-t border-rule pt-6' : ''} aria-label={`Source ${source.id}`}>
      {headline && (
        <h3 className="mb-3">
          <AccessionNo>{source.id}</AccessionNo>
        </h3>
      )}
      <div>
        <div className="min-w-0">
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer"
            className="group text-[0.9375rem] leading-snug font-semibold text-ink hover:underline"
          >
            {leadingWords(source.title)}
            {/* The arrow stays with the title's last word instead of wrapping to a line of its own. */}
            <span className="whitespace-nowrap">
              {lastWord(source.title)}
              <ArrowUpRight
                className="ml-0.5 inline size-3.5 align-[-0.1em] text-ink-faint group-hover:text-ink"
                aria-label="(opens in a new tab)"
              />
            </span>
          </a>
          <p className="mt-0.5 text-xs text-ink-faint">
            {domainOf(source.url)}
            {source.publishedDate && ` · ${formatDate(source.publishedDate)}`}
            {source.workerId && ` · filed by ${source.workerId}`}
          </p>
        </div>
      </div>
      {source.subQuestion && (
        <p className="mt-3 text-xs leading-snug text-ink-soft">
          Gathered for: <span className="text-ink">{source.subQuestion}</span>
        </p>
      )}
      <blockquote className="mt-4 rounded-[4px] border border-rule bg-paper-shade px-4 py-3.5 font-serif text-[0.9375rem] leading-[1.65] text-ink">
        <Highlighted text={source.snippet} ranges={ranges} />
      </blockquote>
      <p className="mt-2 text-xs leading-snug text-ink-faint">
        {source.quoteVerified
          ? 'Verbatim passage from the page, as stored in the register. Highlighted: the words the auditor relied on.'
          : "The search provider's extract: the worker's chosen quote was not found word for word in the page text."}
      </p>
    </section>
  )
}

function Highlighted({ text, ranges }: { readonly text: string; readonly ranges: readonly (readonly [number, number])[] }) {
  if (ranges.length === 0) return <>{text}</>
  const parts: ReactNode[] = []
  let cursor = 0
  for (const [start, end] of ranges) {
    if (start > cursor) parts.push(text.slice(cursor, start))
    parts.push(
      <mark key={start} className="rounded-[2px] bg-buff px-0.5 text-buff-ink">
        {text.slice(start, end)}
      </mark>,
    )
    cursor = end
  }
  if (cursor < text.length) parts.push(text.slice(cursor))
  return <>{parts}</>
}

function mergeRanges(ranges: readonly (readonly [number, number])[]): (readonly [number, number])[] {
  const sorted = [...ranges].sort((a, b) => a[0] - b[0])
  const out: [number, number][] = []
  for (const [start, end] of sorted) {
    const last = out.at(-1)
    if (last && start <= last[1]) last[1] = Math.max(last[1], end)
    else out.push([start, end])
  }
  return out
}

function ClaimVerdict({
  claim,
  revision,
  showSentence,
  onOpenSource,
  onOpenSentence,
}: {
  readonly claim: ClaimMark
  readonly revision: Revision | null
  readonly showSentence: boolean
  readonly onOpenSource: (sourceId: string) => void
  readonly onOpenSentence: () => void
}) {
  return (
    <li className="py-4">
      <div className="flex items-center gap-2 text-xs">
        <StatusLine status={claim.status} />
        <span className="font-semibold text-ink">{VERDICT_LABEL[claim.verdict]}</span>
        <span className="tnum ml-auto text-ink-faint">
          {claim.claimId} · audit pass {claim.loop + 1}
        </span>
      </div>
      <p className="mt-2 text-sm leading-snug text-ink">{claim.text}</p>
      {claim.reasoning && (
        <p className="mt-2 text-sm leading-relaxed text-ink-soft">
          <span className="font-semibold text-ink-soft">Auditor: </span>
          {claim.reasoning}
        </p>
      )}
      {claim.supportingQuote && (
        <p className="mt-2 border-l-2 border-buff-deep pl-3 font-serif text-sm leading-relaxed text-ink-soft italic">
          “{claim.supportingQuote}”
          {claim.supportingSourceId && (
            <button type="button" onClick={() => onOpenSource(claim.supportingSourceId ?? '')} className="ml-1.5 not-italic">
              <Tag>{claim.supportingSourceId}</Tag>
            </button>
          )}
        </p>
      )}
      {claim.suggestedSourceId && claim.suggestedSourceId !== claim.supportingSourceId && (
        <p className="mt-2 flex items-center gap-1.5 text-sm text-ink-soft">
          The auditor found this fact in
          <button type="button" onClick={() => onOpenSource(claim.suggestedSourceId ?? '')}>
            <Tag>{claim.suggestedSourceId}</Tag>
          </button>
        </p>
      )}
      {revision && (
        <div className="mt-3 rounded-[4px] border border-rule px-3 py-2.5 text-sm">
          <p className="text-xs font-semibold text-ink-soft">Rewritten after re-research, loop {revision.loop}</p>
          <p className="mt-1.5 font-serif leading-snug text-ink-faint line-through decoration-ink-faint/70">
            {plainText(parseInline(revision.before)).trim()}
          </p>
        </div>
      )}
      {showSentence && (
        <button type="button" onClick={onOpenSentence} className="mt-2.5 text-xs font-semibold text-ink underline decoration-rule underline-offset-2 hover:decoration-ink">
          Show this sentence’s full audit
        </button>
      )}
    </li>
  )
}
