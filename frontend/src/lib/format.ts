import type { ClaimStatus, HaltReason, Phase, Verdict } from '../types/events'

export function formatUsd(value: number): string {
  if (value === 0) return '$0.00'
  if (value < 0.01) return `$${value.toFixed(4)}`
  if (value < 1) return `$${value.toFixed(3)}`
  return `$${value.toFixed(2)}`
}

/** A round budget figure: $0.30, $1.00. */
export function formatCap(value: number): string {
  return `$${value.toFixed(2)}`
}

export function formatDuration(ms: number): string {
  const totalSeconds = Math.max(0, Math.round(ms / 1000))
  if (totalSeconds < 60) return `${totalSeconds}s`
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${minutes}m ${seconds.toString().padStart(2, '0')}s`
}

export function formatTokens(value: number): string {
  if (value < 1000) return value.toString()
  if (value < 100_000) return `${(value / 1000).toFixed(1)}k`
  return `${Math.round(value / 1000)}k`
}

export function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

export function formatPercent(fraction: number): string {
  return `${Math.round(fraction * 100)}%`
}

export function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

export const PHASE_LABEL: Readonly<Record<Phase, string>> = {
  scope: 'Scope',
  research: 'Research',
  synthesis: 'Synthesis',
  audit: 'Citation audit',
  remediation: 'Targeted re-research',
  finalize: 'Final report',
}

export const STATUS_LABEL: Readonly<Record<ClaimStatus, string>> = {
  verified: 'Verified',
  needs_check: 'Needs check',
  conflicting: 'Conflicting',
}

export const VERDICT_LABEL: Readonly<Record<Verdict, string>> = {
  supported: 'Supported',
  partially_supported: 'Partially supported',
  unsupported: 'Not supported by the cited source',
  contradicted: 'Contradicted by the cited source',
  misattributed: 'Misattributed: another source states this',
  uncited: 'Factual claim without a citation',
  fabricated_citation: 'Cites a source that is not in the register',
  not_checked: 'Not checked: the auditor model was unavailable',
}

export const HALT_LABEL: Readonly<Record<HaltReason, string>> = {
  passed: 'Every claim passed the audit.',
  loop_cap: 'Stopped at the re-research loop cap; remaining flags are marked.',
  budget: 'Stopped at the budget cap; remaining flags are marked.',
  auditor_disabled: 'The auditor was switched off for this run.',
  no_claims: 'The report made no checkable claims.',
  models_unavailable: 'The language models ran out of capacity during this run; anything unchecked is marked.',
}

const NODE_LABEL: Readonly<Record<string, string>> = {
  scope: 'Scope',
  supervisor: 'Supervisor',
  researcher_worker: 'Workers',
  synthesizer: 'Synthesis',
  auditor: 'Audit',
}

export function nodeLabel(node: string): string {
  return NODE_LABEL[node] ?? node.replace(/_/g, ' ')
}

const GROQ_PREFIX = 'groq:'

/**
 * "gemini-3.6-flash" -> "Gemini 3.6 Flash"
 * "groq:openai/gpt-oss-120b" -> "GPT-OSS 120B on Groq"
 */
export function modelLabel(model: string): string {
  if (model.startsWith(GROQ_PREFIX)) {
    const name = model.slice(GROQ_PREFIX.length).split('/').pop() ?? model
    const words = name
      .split('-')
      .map((part) =>
        /^\d+(\.\d+)?b$/i.test(part) ? part.toUpperCase() : part.charAt(0).toUpperCase() + part.slice(1),
      )
      .join(' ')
      .replace(/^Gpt Oss\b/, 'GPT-OSS')
    return `${words} on Groq`
  }
  return model
    .split('-')
    .filter((part) => part !== 'preview')
    .map((part) => (/^\d/.test(part) ? part : part.charAt(0).toUpperCase() + part.slice(1)))
    .join(' ')
}

/** Model ids inside free text, e.g. a fallback notice (a sentence's closing period is left out). */
export const MODEL_ID_PATTERN = /(?:groq:[\w./-]+|gemini-[\w.-]+)(?<!\.)/g
