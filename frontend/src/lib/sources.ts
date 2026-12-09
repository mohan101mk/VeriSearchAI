import type { RegistryEntry } from '../state/run'
import type { FinalReport } from '../types/events'

/** One accessioned source, whichever stage of the run it is read from. */
export interface SourceView {
  readonly id: string
  readonly url: string
  readonly title: string
  readonly snippet: string
  readonly publishedDate: string | null
  readonly quoteVerified: boolean
  readonly subQuestion: string | null
  readonly workerId: string | null
  readonly loop: number
}

export function buildSources(
  registry: readonly RegistryEntry[],
  report: FinalReport | null,
  subQuestionText: (id: string) => string | null,
): ReadonlyMap<string, SourceView> {
  const map = new Map<string, SourceView>()
  for (const entry of registry) {
    map.set(entry.source_id, {
      id: entry.source_id,
      url: entry.url,
      title: entry.title,
      snippet: entry.snippet,
      publishedDate: entry.published_date,
      quoteVerified: entry.quote_verified,
      subQuestion: subQuestionText(entry.sub_question_id),
      workerId: entry.worker_id,
      loop: entry.loop,
    })
  }
  for (const source of report?.sources ?? []) {
    const known = map.get(source.source_id)
    map.set(source.source_id, {
      id: source.source_id,
      url: source.url,
      title: source.title,
      snippet: source.verbatim_snippet,
      publishedDate: source.published_date,
      quoteVerified: source.quote_verified,
      subQuestion: source.sub_question || known?.subQuestion || null,
      workerId: known?.workerId ?? null,
      loop: known?.loop ?? 0,
    })
  }
  return map
}

const FOLD: Readonly<Record<string, string>> = {
  '‘': "'",
  '’': "'",
  '“': '"',
  '”': '"',
  '–': '-',
  '—': '-',
  ' ': ' ',
}

/** Lower-case, fold quotes and dashes, collapse whitespace; keep a map back to the original. */
function normalise(text: string): { readonly folded: string; readonly origin: readonly number[] } {
  let folded = ''
  const origin: number[] = []
  let lastSpace = true
  for (let i = 0; i < text.length; i += 1) {
    const raw = text[i] ?? ''
    const ch = FOLD[raw] ?? raw
    if (/\s/.test(ch)) {
      if (!lastSpace) {
        folded += ' '
        origin.push(i)
      }
      lastSpace = true
      continue
    }
    if (ch === '*' || ch === '_' || ch === '`') continue
    folded += ch.toLowerCase()
    origin.push(i)
    lastSpace = false
  }
  return { folded, origin }
}

/**
 * Where the auditor's supporting quote sits inside a snippet, as [start, end)
 * offsets into the original snippet, or null when it is not there verbatim.
 */
export function locateQuote(snippet: string, quote: string): readonly [number, number] | null {
  const trimmed = quote.trim().replace(/^["'“‘]|["'”’]$/g, '').replace(/\.{3}|…/g, '').trim()
  if (trimmed.length < 8) return null
  const exact = snippet.indexOf(trimmed)
  if (exact !== -1) return [exact, exact + trimmed.length]
  const hay = normalise(snippet)
  const needle = normalise(trimmed).folded.trim()
  if (needle === '') return null
  const at = hay.folded.indexOf(needle)
  if (at === -1) return null
  const start = hay.origin[at]
  const last = hay.origin[at + needle.length - 1]
  if (start === undefined || last === undefined) return null
  return [start, last + 1]
}
