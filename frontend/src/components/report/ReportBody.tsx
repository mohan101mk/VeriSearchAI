import { Fragment, memo, type ReactNode, useMemo } from 'react'

import { STATUS_LABEL } from '../../lib/format'
import {
  type Block,
  blockTexts,
  type Inline,
  parseBlocks,
  parseInline,
  segmentByAnchors,
} from '../../report/markdown'
import { type ClaimMark, tallyClaims, worstStatus } from '../../state/run'
import { StatusLine } from '../ui/marks'

export interface Selection {
  readonly sourceId: string | null
  readonly anchor: string | null
}

interface Context {
  readonly claimsByAnchor: ReadonlyMap<string, readonly ClaimMark[]>
  readonly anchors: readonly string[]
  readonly knownSources: ReadonlySet<string>
  readonly selection: Selection | null
  readonly onSelect: (selection: Selection) => void
}

export const ReportBody = memo(function ReportBody({
  markdown,
  claims,
  knownSources,
  selection,
  onSelect,
}: {
  readonly markdown: string
  readonly claims: readonly ClaimMark[]
  readonly knownSources: ReadonlySet<string>
  readonly selection: Selection | null
  readonly onSelect: (selection: Selection) => void
}) {
  const blocks = useMemo(() => parseBlocks(markdown), [markdown])
  const claimsByAnchor = useMemo(() => {
    const map = new Map<string, ClaimMark[]>()
    for (const claim of claims) {
      const list = map.get(claim.anchor)
      if (list) list.push(claim)
      else map.set(claim.anchor, [claim])
    }
    return map
  }, [claims])
  const anchors = useMemo(() => [...claimsByAnchor.keys()], [claimsByAnchor])

  const ctx: Context = { claimsByAnchor, anchors, knownSources, selection, onSelect }

  return (
    <article className="font-serif text-ink">
      {blocks.map((block, index) => (
        <BlockRow key={index} block={block} ctx={ctx} first={index === 0} />
      ))}
    </article>
  )
})

/** One report block with its shoulder note (the audit tally for that block). */
function BlockRow({ block, ctx, first }: { readonly block: Block; readonly ctx: Context; readonly first: boolean }) {
  const blockClaims = blockTexts(block).flatMap((text) =>
    ctx.anchors.filter((a) => text.includes(a)).flatMap((a) => ctx.claimsByAnchor.get(a) ?? []),
  )
  return (
    <div className="grid grid-cols-1 gap-x-8 xl:grid-cols-[minmax(0,68ch)_9.5rem]">
      <div className="min-w-0">
        <BlockView block={block} ctx={ctx} first={first} />
      </div>
      <aside className="hidden pt-[0.45rem] xl:block" aria-hidden={blockClaims.length === 0}>
        {blockClaims.length > 0 && <ShoulderTally claims={blockClaims} />}
      </aside>
    </div>
  )
}

function ShoulderTally({ claims }: { readonly claims: readonly ClaimMark[] }) {
  const tally = tallyClaims(claims)
  const flagged = tally.needsCheck + tally.conflicting
  const status = worstStatus(claims) ?? 'verified'
  return (
    <p className="tnum flex items-center gap-1.5 font-sans text-2xs leading-tight text-ink-faint">
      <StatusLine status={status} width={14} />
      {flagged === 0
        ? `${tally.total} ${tally.total === 1 ? 'claim' : 'claims'} verified`
        : `${flagged} of ${tally.total} flagged`}
    </p>
  )
}

function BlockView({ block, ctx, first }: { readonly block: Block; readonly ctx: Context; readonly first: boolean }) {
  switch (block.kind) {
    case 'heading': {
      const text = <InlineList nodes={parseInline(block.text)} ctx={ctx} />
      if (block.level === 1)
        return (
          <h1
            className={`${first ? '' : 'mt-10'} mb-6 text-[2rem] leading-[1.15] font-semibold tracking-[-0.015em] [font-variation-settings:'opsz'_48] [text-wrap:balance]`}
          >
            {text}
          </h1>
        )
      if (block.level === 2)
        return (
          <h2 className="mt-9 mb-3 text-[1.3125rem] leading-snug font-semibold tracking-[-0.005em] [font-variation-settings:'opsz'_24] [text-wrap:balance]">
            {text}
          </h2>
        )
      return <h3 className="mt-7 mb-2 text-[1.0625rem] leading-snug font-semibold">{text}</h3>
    }
    case 'paragraph':
      return (
        <p className="mb-4 text-[1.0625rem] leading-[1.72] [font-variation-settings:'opsz'_16]">
          <Anchored text={block.text} ctx={ctx} />
        </p>
      )
    case 'quote':
      return (
        <blockquote className="mb-4 border-l-2 border-rule pl-4 text-[1.0625rem] leading-[1.7] text-ink-soft italic">
          <Anchored text={block.text} ctx={ctx} />
        </blockquote>
      )
    case 'list': {
      const Tag = block.ordered ? 'ol' : 'ul'
      return (
        <Tag
          className={`mb-4 space-y-1.5 pl-6 text-[1.0625rem] leading-[1.68] ${block.ordered ? 'list-decimal' : 'list-disc'} marker:text-ink-faint`}
        >
          {block.items.map((item, i) => (
            <li key={i} className="pl-1">
              <Anchored text={item} ctx={ctx} />
            </li>
          ))}
        </Tag>
      )
    }
    case 'table':
      return (
        <div className="mb-5 overflow-x-auto">
          <table className="w-full border-collapse font-sans text-sm">
            <thead>
              <tr className="border-b border-ink/70">
                {block.header.map((cell, i) => (
                  <th key={i} className="px-2 py-1.5 text-left align-bottom font-semibold first:pl-0">
                    <Anchored text={cell} ctx={ctx} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r} className="border-b border-rule">
                  {row.map((cell, c) => (
                    <td key={c} className="tnum px-2 py-1.5 align-top leading-snug first:pl-0">
                      <Anchored text={cell} ctx={ctx} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case 'code':
      return (
        <pre className="mb-4 overflow-x-auto rounded-[4px] bg-paper-shade p-3 font-mono text-sm">{block.text}</pre>
      )
    case 'rule':
      return <hr className="my-8 border-rule" />
  }
}

/** Raw block text split into audited sentences (marked) and plain text. */
function Anchored({ text, ctx }: { readonly text: string; readonly ctx: Context }) {
  const segments = segmentByAnchors(text, ctx.anchors)
  return (
    <>
      {segments.map((segment, i) => {
        const claims = segment.anchor ? ctx.claimsByAnchor.get(segment.anchor) : undefined
        if (!segment.anchor || !claims) {
          return <InlineList key={i} nodes={parseInline(segment.text)} ctx={ctx} />
        }
        return <ClaimSentence key={i} anchor={segment.anchor} claims={claims} ctx={ctx} />
      })}
    </>
  )
}

function ClaimSentence({
  anchor,
  claims,
  ctx,
}: {
  readonly anchor: string
  readonly claims: readonly ClaimMark[]
  readonly ctx: Context
}) {
  const status = worstStatus(claims) ?? 'verified'
  const revised = claims.some((c) => c.revised)
  const active = ctx.selection?.anchor === anchor
  const firstSource = claims.flatMap((c) => c.citedSourceIds).find((id) => ctx.knownSources.has(id)) ?? null
  const open = (): void => ctx.onSelect({ anchor, sourceId: firstSource })

  return (
    <>
      {/* The sentence is mouse-clickable; keyboard users reach the same drawer through its citations or badge. */}
      <span className="claim" data-status={status} data-active={active} onClick={open}>
        <InlineList nodes={parseInline(anchor)} ctx={ctx} anchor={anchor} />
      </span>
      {(status !== 'verified' || revised) && (
        <button
          type="button"
          onClick={open}
          className={`claim-badge ml-1 inline-flex translate-y-[-0.12em] items-center gap-1 rounded-[3px] px-1 align-middle font-sans text-2xs font-semibold tracking-[0.01em] transition-colors ${
            status === 'conflicting'
              ? 'border-[3px] border-double border-conflict text-conflict hover:bg-conflict/8'
              : status === 'needs_check'
                ? 'border border-dashed border-check text-check hover:bg-check/8'
                : 'px-0.5 text-ink-faint underline decoration-rule decoration-dotted underline-offset-2 hover:text-ink'
          }`}
        >
          {status === 'verified' ? 'revised' : STATUS_LABEL[status]}
          {status !== 'verified' && revised && <span className="font-normal">· revised</span>}
        </button>
      )}
    </>
  )
}

function InlineList({
  nodes,
  ctx,
  anchor = null,
}: {
  readonly nodes: readonly Inline[]
  readonly ctx: Context
  readonly anchor?: string | null
}) {
  return (
    <>
      {nodes.map((node, i) => (
        <Fragment key={i}>{renderInline(node, ctx, anchor)}</Fragment>
      ))}
    </>
  )
}

function renderInline(node: Inline, ctx: Context, anchor: string | null): ReactNode {
  switch (node.kind) {
    case 'text':
      return node.text
    case 'strong':
      return (
        <strong className="font-semibold">
          <InlineList nodes={node.children} ctx={ctx} anchor={anchor} />
        </strong>
      )
    case 'em':
      return (
        <em>
          <InlineList nodes={node.children} ctx={ctx} anchor={anchor} />
        </em>
      )
    case 'code':
      return <code className="rounded-[3px] bg-paper-shade px-1 font-mono text-[0.9em]">{node.text}</code>
    case 'link':
      return (
        <a href={node.href} target="_blank" rel="noreferrer" className="text-ink underline decoration-ink-faint">
          <InlineList nodes={node.children} ctx={ctx} anchor={anchor} />
        </a>
      )
    case 'cite':
      return <CitationPill sourceId={node.sourceId} anchor={anchor} ctx={ctx} />
  }
}

function CitationPill({
  sourceId,
  anchor,
  ctx,
}: {
  readonly sourceId: string
  readonly anchor: string | null
  readonly ctx: Context
}) {
  const known = ctx.knownSources.has(sourceId)
  const active = ctx.selection?.sourceId === sourceId && (anchor === null || ctx.selection.anchor === anchor)
  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation()
        ctx.onSelect({ sourceId, anchor })
      }}
      aria-label={known ? `Source ${sourceId}: open the cited passage` : `${sourceId} is not in the evidence register`}
      aria-pressed={active}
      className={`tnum mx-[0.1em] inline-flex h-[1.15rem] translate-y-[-0.14em] items-center rounded-[3px] px-[0.3rem] align-middle font-sans text-[0.6875rem] font-semibold tracking-[0.02em] transition-[background-color,box-shadow] duration-150 ${
        known
          ? 'bg-buff text-buff-ink hover:bg-buff-deep aria-pressed:bg-ink aria-pressed:text-buff'
          : 'border border-dashed border-conflict text-conflict'
      }`}
    >
      {sourceId}
    </button>
  )
}
