/**
 * A small, spec-faithful Server-Sent Events parser.
 *
 * `fetch` + `ReadableStream` (rather than `EventSource`) because the research
 * endpoint is a POST with a JSON body, and we want AbortController cancellation.
 */

export interface SseMessage {
  readonly event: string
  readonly data: string
  readonly id: string | null
}

export interface SseParser {
  /** Feed decoded text; returns every message completed by this chunk. */
  feed(text: string): SseMessage[]
  /** Flush a trailing message that was not followed by a blank line. */
  end(): SseMessage[]
}

export function createSseParser(): SseParser {
  let buffer = ''
  let dataLines: string[] = []
  let eventName = ''
  let lastId: string | null = null
  let sawField = false

  const dispatch = (out: SseMessage[]): void => {
    if (sawField && dataLines.length > 0) {
      out.push({ event: eventName || 'message', data: dataLines.join('\n'), id: lastId })
    }
    dataLines = []
    eventName = ''
    sawField = false
  }

  const processLine = (line: string, out: SseMessage[]): void => {
    if (line === '') {
      dispatch(out)
      return
    }
    if (line.startsWith(':')) return // comment / keep-alive ping
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    sawField = true
    switch (field) {
      case 'data':
        dataLines.push(value)
        break
      case 'event':
        eventName = value
        break
      case 'id':
        if (!value.includes('\0')) lastId = value
        break
      default:
        // `retry` and unknown fields are irrelevant to a one-shot stream.
        break
    }
  }

  return {
    feed(text) {
      buffer += text
      const out: SseMessage[] = []
      // Lines end in CRLF, LF or CR. Keep a trailing CR in the buffer: it may be
      // the first half of a CRLF split across chunks.
      const re = /\r\n|\n|\r(?!$)/g
      let start = 0
      for (let match = re.exec(buffer); match !== null; match = re.exec(buffer)) {
        processLine(buffer.slice(start, match.index), out)
        start = match.index + match[0].length
      }
      buffer = buffer.slice(start)
      return out
    },
    end() {
      const out: SseMessage[] = []
      if (buffer !== '') processLine(buffer.replace(/\r$/, ''), out)
      buffer = ''
      dispatch(out)
      return out
    },
  }
}

/** Decode a byte stream into SSE messages as they complete. */
export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseMessage> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  const parser = createSseParser()
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      yield* parser.feed(decoder.decode(value, { stream: true }))
    }
    yield* parser.feed(decoder.decode())
    yield* parser.end()
  } finally {
    reader.releaseLock()
  }
}
