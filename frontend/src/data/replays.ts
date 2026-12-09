/**
 * Recorded runs: real event logs captured from live research runs
 * (backend/scripts/record_replay.py), replayed through the same reducer as a
 * live stream so a visitor without API keys sees the genuine product.
 */
import { z } from 'zod'

import { depthSchema, parseEvent, type ResearchEvent } from '../types/events'
import manifestJson from './replays/manifest.json'

const manifestEntrySchema = z.object({
  slug: z.string(),
  question: z.string(),
  depth: depthSchema,
  recorded_at: z.string(),
  title: z.string(),
  claims: z.number().int(),
  verified: z.number().int(),
  flagged: z.number().int(),
  revised: z.number().int(),
  audit_loops: z.number().int(),
  sources: z.number().int(),
  spent_usd: z.number(),
  elapsed_s: z.number(),
  events: z.number().int(),
})
export type ReplaySummary = z.infer<typeof manifestEntrySchema>

export const REPLAYS: readonly ReplaySummary[] = z.array(manifestEntrySchema).parse(manifestJson)

const replayFileSchema = z.object({
  slug: z.string(),
  recorded_at: z.string(),
  question: z.string(),
  depth: depthSchema,
  events: z.array(z.unknown()),
})

export interface Replay {
  readonly summary: ReplaySummary
  readonly events: readonly ResearchEvent[]
}

const loaders = import.meta.glob<unknown>(['./replays/*.json', '!./replays/manifest.json'], {
  import: 'default',
})

export async function loadReplay(slug: string): Promise<Replay> {
  const summary = REPLAYS.find((r) => r.slug === slug)
  const load = loaders[`./replays/${slug}.json`]
  if (!summary || !load) throw new Error(`No recorded run named "${slug}".`)
  const file = replayFileSchema.parse(await load())
  const events: ResearchEvent[] = []
  for (const [index, raw] of file.events.entries()) {
    const parsed = parseEvent(raw)
    if (!parsed.ok) throw new Error(`Recorded event #${index} is invalid:\n${parsed.error}`)
    events.push(parsed.event)
  }
  return { summary, events }
}

// ---- playback -----------------------------------------------------------

/** Target wall-clock length of a replay; real runs take minutes. */
const TARGET_MS = 32_000
const MAX_GAP_MS = 1_600
const MIN_GAP_MS: Partial<Record<ResearchEvent['type'], number>> = {
  audit_verdict: 70,
  source_found: 90,
  evidence_registered: 120,
  worker_started: 110,
}

/** Delay before each event, compressing the recorded timeline to ~30 s. */
export function playbackDelays(events: readonly ResearchEvent[]): number[] {
  const total = events.at(-1)?.elapsed_ms ?? 0
  const factor = Math.max(1, total / TARGET_MS)
  let previous = 0
  return events.map((event) => {
    const gap = Math.max(0, event.elapsed_ms - previous) / factor
    previous = event.elapsed_ms
    return Math.round(Math.min(MAX_GAP_MS, Math.max(MIN_GAP_MS[event.type] ?? 0, gap)))
  })
}

export interface Playback {
  /** Deliver every remaining event now. */
  skip(): void
  stop(): void
}

export function play(
  events: readonly ResearchEvent[],
  onEvent: (event: ResearchEvent) => void,
  onDone: () => void,
): Playback {
  const delays = playbackDelays(events)
  let index = 0
  let timer: ReturnType<typeof setTimeout> | null = null
  let stopped = false

  const finish = (): void => {
    stopped = true
    onDone()
  }

  const step = (): void => {
    timer = null
    if (stopped) return
    const event = events[index]
    if (event === undefined) {
      finish()
      return
    }
    onEvent(event)
    index += 1
    if (index >= events.length) {
      finish()
      return
    }
    timer = setTimeout(step, delays[index] ?? 0)
  }

  timer = setTimeout(step, delays[0] ?? 0)

  return {
    skip() {
      if (stopped) return
      if (timer !== null) clearTimeout(timer)
      for (; index < events.length; index += 1) {
        const event = events[index]
        if (event !== undefined) onEvent(event)
      }
      finish()
    },
    stop() {
      stopped = true
      if (timer !== null) clearTimeout(timer)
    },
  }
}
