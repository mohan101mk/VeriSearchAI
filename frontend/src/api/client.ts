import { z } from 'zod'

import { type Depth, parseEvent, type ResearchEvent } from '../types/events'
import { readSse } from './sse'

export interface ResearchRequest {
  readonly query: string
  readonly depth: Depth
  readonly budget_usd: number
  readonly max_audit_loops: number
  readonly enable_auditor: boolean
}

/** The request could not be started (bad input, backend down, HTTP error). */
export class StreamError extends Error {
  override readonly name = 'StreamError'
}

/** The backend sent something that does not match the event contract. */
export class ProtocolError extends Error {
  override readonly name = 'ProtocolError'
}

const healthSchema = z.object({
  status: z.string(),
  mock_mode: z.boolean(),
  models: z.record(z.string(), z.string()),
})
export type Health = z.infer<typeof healthSchema>

export async function fetchHealth(signal?: AbortSignal): Promise<Health | null> {
  try {
    const res = await fetch('/health', signal ? { signal } : {})
    if (!res.ok) return null
    const parsed = healthSchema.safeParse(await res.json())
    return parsed.success ? parsed.data : null
  } catch {
    return null
  }
}

const validationErrorSchema = z.object({
  detail: z.array(z.object({ loc: z.array(z.union([z.string(), z.number()])), msg: z.string() })),
})

async function describeHttpError(res: Response): Promise<string> {
  const text = await res.text().catch(() => '')
  try {
    const parsed = validationErrorSchema.safeParse(JSON.parse(text))
    if (parsed.success) {
      return parsed.data.detail.map((d) => `${String(d.loc.at(-1) ?? 'request')}: ${d.msg}`).join('; ')
    }
  } catch {
    // not JSON; fall through
  }
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    return 'The research backend is not reachable. Start it with `uv run uvicorn app.main:app` or watch a recorded run instead.'
  }
  return `The backend answered ${res.status} ${res.statusText}.`
}

/** POST the question and yield validated events until the stream ends. */
export async function* streamResearch(
  request: ResearchRequest,
  signal: AbortSignal,
): AsyncGenerator<ResearchEvent> {
  let res: Response
  try {
    res = await fetch('/api/research/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(request),
      signal,
    })
  } catch (error) {
    if (signal.aborted) return
    throw new StreamError(
      `Could not reach the research backend (${error instanceof Error ? error.message : 'network error'}).`,
    )
  }
  if (!res.ok) throw new StreamError(await describeHttpError(res))
  if (!res.body) throw new StreamError('The backend returned an empty response.')

  for await (const message of readSse(res.body)) {
    let raw: unknown
    try {
      raw = JSON.parse(message.data)
    } catch {
      throw new ProtocolError(`Event "${message.event}" was not valid JSON.`)
    }
    const parsed = parseEvent(raw)
    if (!parsed.ok) throw new ProtocolError(`Event "${message.event}" did not match the contract:\n${parsed.error}`)
    yield parsed.event
  }
}
