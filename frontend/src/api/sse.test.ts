import { describe, expect, it } from 'vitest'

import { createSseParser, readSse } from './sse'

describe('createSseParser', () => {
  it('parses events split at arbitrary chunk boundaries', () => {
    const wire = 'event: phase_change\nid: 1\ndata: {"a":1}\n\nevent: notice\ndata: {"b":2}\n\n'
    for (let cut = 1; cut < wire.length; cut += 1) {
      const parser = createSseParser()
      const messages = [...parser.feed(wire.slice(0, cut)), ...parser.feed(wire.slice(cut)), ...parser.end()]
      expect(messages).toEqual([
        { event: 'phase_change', data: '{"a":1}', id: '1' },
        { event: 'notice', data: '{"b":2}', id: '1' },
      ])
    }
  })

  it('handles CRLF line endings, including a CRLF split across chunks', () => {
    const parser = createSseParser()
    const out = [...parser.feed('data: x\r'), ...parser.feed('\n\r\n')]
    expect(out).toEqual([{ event: 'message', data: 'x', id: null }])
  })

  it('joins multi-line data and ignores comments and unknown fields', () => {
    const parser = createSseParser()
    const out = parser.feed(': ping\nretry: 10\ndata: line one\ndata: line two\nfoo: bar\n\n')
    expect(out).toEqual([{ event: 'message', data: 'line one\nline two', id: null }])
  })

  it('does not dispatch a block without data', () => {
    const parser = createSseParser()
    expect(parser.feed('event: lonely\n\n')).toEqual([])
  })

  it('flushes a final message with no trailing blank line', () => {
    const parser = createSseParser()
    expect(parser.feed('data: tail')).toEqual([])
    expect(parser.end()).toEqual([{ event: 'message', data: 'tail', id: null }])
  })
})

describe('readSse', () => {
  it('decodes a byte stream, including multi-byte characters split across chunks', async () => {
    const bytes = new TextEncoder().encode('data: {"q":"café — naïve"}\n\n')
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, 15))
        controller.enqueue(bytes.slice(15))
        controller.close()
      },
    })
    const messages = []
    for await (const message of readSse(stream)) messages.push(message)
    expect(messages).toEqual([{ event: 'message', data: '{"q":"café — naïve"}', id: null }])
  })
})
