/**
 * A deliberately small Markdown reader for synthesizer output.
 *
 * Why not a library: claim anchors are exact substrings of the raw markdown
 * (the backend segments sentences deterministically), so sentences must be
 * located in the *raw* block text before inline syntax is parsed. Owning the
 * parser keeps that mapping exact and the bundle small.
 */

export type Block =
  | { readonly kind: 'heading'; readonly level: 1 | 2 | 3 | 4; readonly text: string }
  | { readonly kind: 'paragraph'; readonly text: string }
  | { readonly kind: 'list'; readonly ordered: boolean; readonly items: readonly string[] }
  | { readonly kind: 'table'; readonly header: readonly string[]; readonly rows: readonly (readonly string[])[] }
  | { readonly kind: 'quote'; readonly text: string }
  | { readonly kind: 'code'; readonly text: string }
  | { readonly kind: 'rule' }

export type Inline =
  | { readonly kind: 'text'; readonly text: string }
  | { readonly kind: 'strong'; readonly children: readonly Inline[] }
  | { readonly kind: 'em'; readonly children: readonly Inline[] }
  | { readonly kind: 'code'; readonly text: string }
  | { readonly kind: 'cite'; readonly sourceId: string }
  | { readonly kind: 'link'; readonly href: string; readonly children: readonly Inline[] }

const HEADING_RE = /^(#{1,6})\s+(.*?)\s*#*\s*$/
const LIST_RE = /^\s*(?:([-*+])|(\d+)[.)])\s+(.*)$/
const RULE_RE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/
const TABLE_SEP_RE = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$/

function splitRow(line: string): string[] {
  let row = line.trim()
  if (row.startsWith('|')) row = row.slice(1)
  if (row.endsWith('|')) row = row.slice(0, -1)
  return row.split('|').map((cell) => cell.trim())
}

export function parseBlocks(markdown: string): Block[] {
  const lines = markdown.replace(/\r\n?/g, '\n').split('\n')
  const blocks: Block[] = []
  let i = 0

  const at = (index: number): string => lines[index] ?? ''

  while (i < lines.length) {
    const line = at(i)

    if (line.trim() === '') {
      i += 1
      continue
    }

    if (line.trimStart().startsWith('```')) {
      const body: string[] = []
      i += 1
      while (i < lines.length && !at(i).trimStart().startsWith('```')) {
        body.push(at(i))
        i += 1
      }
      i += 1 // closing fence
      blocks.push({ kind: 'code', text: body.join('\n') })
      continue
    }

    const heading = HEADING_RE.exec(line)
    if (heading) {
      const hashes = heading[1] ?? '#'
      const level = Math.min(hashes.length, 4) as 1 | 2 | 3 | 4
      blocks.push({ kind: 'heading', level, text: heading[2] ?? '' })
      i += 1
      continue
    }

    if (RULE_RE.test(line)) {
      blocks.push({ kind: 'rule' })
      i += 1
      continue
    }

    if (line.includes('|') && TABLE_SEP_RE.test(at(i + 1))) {
      const header = splitRow(line)
      const rows: string[][] = []
      i += 2
      while (i < lines.length && at(i).includes('|') && at(i).trim() !== '') {
        rows.push(splitRow(at(i)))
        i += 1
      }
      blocks.push({ kind: 'table', header, rows })
      continue
    }

    if (line.trimStart().startsWith('>')) {
      const body: string[] = []
      while (i < lines.length && at(i).trimStart().startsWith('>')) {
        body.push(at(i).trimStart().replace(/^>\s?/, ''))
        i += 1
      }
      blocks.push({ kind: 'quote', text: body.join(' ') })
      continue
    }

    const listItem = LIST_RE.exec(line)
    if (listItem) {
      const ordered = listItem[2] !== undefined
      const items: string[] = []
      while (i < lines.length) {
        const current = LIST_RE.exec(at(i))
        if (current && (current[2] !== undefined) === ordered) {
          items.push(current[3] ?? '')
          i += 1
        } else if (at(i).trim() !== '' && /^\s{2,}\S/.test(at(i)) && items.length > 0) {
          // continuation line of the previous item
          items[items.length - 1] = `${items[items.length - 1] ?? ''} ${at(i).trim()}`
          i += 1
        } else {
          break
        }
      }
      blocks.push({ kind: 'list', ordered, items })
      continue
    }

    const body: string[] = [line]
    i += 1
    while (i < lines.length) {
      const next = at(i)
      if (
        next.trim() === '' ||
        HEADING_RE.test(next) ||
        LIST_RE.test(next) ||
        next.trimStart().startsWith('```') ||
        next.trimStart().startsWith('>') ||
        (next.includes('|') && TABLE_SEP_RE.test(at(i + 1)))
      ) {
        break
      }
      body.push(next)
      i += 1
    }
    blocks.push({ kind: 'paragraph', text: body.join(' ') })
  }
  return blocks
}

// ---- inline -------------------------------------------------------------

const CITE_RE = /^\[(S\d+)\]/
const LINK_RE = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/

export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  let buffer = ''
  const flush = (): void => {
    if (buffer !== '') out.push({ kind: 'text', text: buffer })
    buffer = ''
  }

  let i = 0
  while (i < text.length) {
    const rest = text.slice(i)
    const ch = text[i] ?? ''

    if (ch === '[') {
      const cite = CITE_RE.exec(rest)
      if (cite) {
        flush()
        out.push({ kind: 'cite', sourceId: cite[1] ?? '' })
        i += cite[0].length
        continue
      }
      const link = LINK_RE.exec(rest)
      if (link) {
        flush()
        out.push({ kind: 'link', href: link[2] ?? '', children: parseInline(link[1] ?? '') })
        i += link[0].length
        continue
      }
    }

    if (ch === '`') {
      const end = text.indexOf('`', i + 1)
      if (end > i + 1) {
        flush()
        out.push({ kind: 'code', text: text.slice(i + 1, end) })
        i = end + 1
        continue
      }
    }

    if (rest.startsWith('**') || rest.startsWith('__')) {
      const marker = rest.slice(0, 2)
      const end = text.indexOf(marker, i + 2)
      if (end > i + 2) {
        flush()
        out.push({ kind: 'strong', children: parseInline(text.slice(i + 2, end)) })
        i = end + 2
        continue
      }
    }

    if ((ch === '*' || ch === '_') && text[i + 1] !== ' ' && text[i + 1] !== ch) {
      const end = text.indexOf(ch, i + 1)
      // `_` only counts at word boundaries so snake_case survives.
      const boundary = ch === '*' || ((i === 0 || /\W/.test(text[i - 1] ?? '')) && /\W|$/.test(text[end + 1] ?? ''))
      if (end > i + 1 && text[end - 1] !== ' ' && boundary) {
        flush()
        out.push({ kind: 'em', children: parseInline(text.slice(i + 1, end)) })
        i = end + 1
        continue
      }
    }

    buffer += ch
    i += 1
  }
  flush()
  return out
}

// ---- claim anchoring ----------------------------------------------------

export interface Segment {
  readonly text: string
  /** The claim anchor this text is, or null for unaudited text. */
  readonly anchor: string | null
}

/**
 * Split a block's raw text into anchored sentences and the text between them.
 * Anchors are exact substrings; overlapping matches keep the earliest-longest.
 */
export function segmentByAnchors(text: string, anchors: readonly string[]): Segment[] {
  const spans: { start: number; end: number; anchor: string }[] = []
  for (const anchor of anchors) {
    if (anchor === '') continue
    const start = text.indexOf(anchor)
    if (start !== -1) spans.push({ start, end: start + anchor.length, anchor })
  }
  spans.sort((a, b) => a.start - b.start || b.end - a.end)

  const out: Segment[] = []
  let cursor = 0
  for (const span of spans) {
    if (span.start < cursor) continue
    if (span.start > cursor) out.push({ text: text.slice(cursor, span.start), anchor: null })
    out.push({ text: span.anchor, anchor: span.anchor })
    cursor = span.end
  }
  if (cursor < text.length) out.push({ text: text.slice(cursor), anchor: null })
  return out
}

/** Raw text of every block that can hold claims, for anchor lookup. */
export function blockTexts(block: Block): readonly string[] {
  switch (block.kind) {
    case 'paragraph':
    case 'quote':
      return [block.text]
    case 'list':
      return block.items
    case 'table':
      return [...block.header, ...block.rows.flat()]
    case 'heading':
    case 'code':
    case 'rule':
      return []
  }
}

export function plainText(inlines: readonly Inline[]): string {
  return plainParts(inlines)
    .replace(/\s+([.,;:!?])/g, '$1')
    .replace(/\s{2,}/g, ' ')
}

function plainParts(inlines: readonly Inline[]): string {
  return inlines
    .map((node) => {
      switch (node.kind) {
        case 'text':
        case 'code':
          return node.text
        case 'cite':
          return ''
        case 'strong':
        case 'em':
        case 'link':
          return plainParts(node.children)
      }
    })
    .join('')
}
