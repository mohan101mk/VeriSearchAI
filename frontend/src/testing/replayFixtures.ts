import { parseEvent, type ResearchEvent } from '../types/events'

const files = import.meta.glob<unknown>(['../data/replays/*.json', '!../data/replays/manifest.json'], {
  eager: true,
  import: 'default',
})

export interface RecordedRun {
  readonly slug: string
  readonly events: readonly ResearchEvent[]
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

/** Every recorded replay shipped with the app, validated against the event contract. */
export function recordedRuns(): RecordedRun[] {
  return Object.entries(files).map(([path, doc]) => {
    if (!isRecord(doc) || !Array.isArray(doc.events)) throw new Error(`${path} is not a replay file`)
    const events = doc.events.map((raw, index) => {
      const parsed = parseEvent(raw)
      if (!parsed.ok) throw new Error(`${path} event #${index}: ${parsed.error}`)
      return parsed.event
    })
    return { slug: String(doc.slug), events }
  })
}
