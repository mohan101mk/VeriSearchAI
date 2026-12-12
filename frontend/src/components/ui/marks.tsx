import type { CSSProperties, ReactNode } from 'react'

import type { ClaimStatus } from '../../types/events'

const INK: Readonly<Record<ClaimStatus, { paper: string; box: string }>> = {
  verified: { paper: 'var(--color-verified)', box: 'var(--color-verified-lift)' },
  needs_check: { paper: 'var(--color-check)', box: 'var(--color-check-lift)' },
  conflicting: { paper: 'var(--color-conflict)', box: 'var(--color-conflict-lift)' },
}

/**
 * The line form of an audit state: solid (verified), dashed (needs check),
 * doubled (conflicting). Matches the underline drawn under report sentences.
 */
export function StatusLine({
  status,
  surface = 'paper',
  width = 18,
}: {
  readonly status: ClaimStatus
  readonly surface?: 'paper' | 'box'
  readonly width?: number
}) {
  const color = INK[status][surface]
  return (
    <svg width={width} height="8" viewBox={`0 0 ${width} 8`} aria-hidden="true" className="inline-block shrink-0">
      {status === 'verified' && <line x1="0" x2={width} y1="4" y2="4" stroke={color} strokeWidth="2" />}
      {status === 'needs_check' && (
        <line x1="0" x2={width} y1="4" y2="4" stroke={color} strokeWidth="2" strokeDasharray="4 2.5" />
      )}
      {status === 'conflicting' && (
        <>
          <line x1="0" x2={width} y1="2.25" y2="2.25" stroke={color} strokeWidth="1.5" />
          <line x1="0" x2={width} y1="5.75" y2="5.75" stroke={color} strokeWidth="1.5" />
        </>
      )}
    </svg>
  )
}

type TagTone = 'source' | 'record' | 'paper'

const TAG_TONE: Readonly<Record<TagTone, string>> = {
  // label stock: every accessioned source, on either surface
  source: 'bg-buff text-buff-ink',
  // a working-record identifier on the slate box (worker, sub-question)
  record: 'border border-box-line text-fog',
  // an identifier on paper
  paper: 'border border-rule text-ink-soft',
}

/** An accession-style identifier tag: S3, L0-Q1, Q2, C14. */
export function Tag({
  children,
  tone = 'source',
  className = '',
  style,
}: {
  readonly children: ReactNode
  readonly tone?: TagTone
  readonly className?: string
  readonly style?: CSSProperties
}) {
  return (
    <span
      style={style}
      className={`tnum inline-flex h-[1.125rem] shrink-0 items-center rounded-[3px] px-1.5 text-2xs font-semibold tracking-[0.02em] ${TAG_TONE[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

/** An accession number set as a headline: the source's name in the register. */
export function AccessionNo({ children }: { readonly children: ReactNode }) {
  return (
    <span className="tnum inline-flex h-7 shrink-0 items-center rounded-[3px] bg-buff px-2 text-[1.0625rem] leading-none font-semibold tracking-[0.01em] text-buff-ink">
      {children}
    </span>
  )
}
