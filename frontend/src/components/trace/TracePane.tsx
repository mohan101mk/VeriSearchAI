import { FastForward } from 'lucide-react'

import { formatDate, PHASE_LABEL } from '../../lib/format'
import type { RunState } from '../../state/run'
import { CostMeter } from './CostMeter'
import { Timeline } from './Timeline'

const DEPTH_LABEL = { quick: 'Quick', standard: 'Standard', deep: 'Deep' } as const

export function TracePane({
  state,
  clockMs,
  activeSourceId,
  onOpenSource,
  onSkip,
}: {
  readonly state: RunState
  readonly clockMs: number
  readonly activeSourceId: string | null
  readonly onOpenSource: (sourceId: string) => void
  readonly onSkip: () => void
}) {
  const replay = state.source.kind === 'replay' ? state.source : null
  const running = state.status === 'running'
  const current = state.stages.at(-1)
  const phase =
    state.status === 'running'
      ? current
        ? PHASE_LABEL[current.phase]
        : 'Starting'
      : state.status === 'done'
        ? 'Filed'
        : state.status === 'cancelled'
          ? 'Stopped'
          : 'Failed'

  return (
    <div className="on-box min-h-full bg-box text-bone">
      {state.status === 'idle' ? (
        <div className="border-b border-box-line px-5 pt-5 pb-4">
          <h2 className="text-base font-semibold text-bone">Execution trace</h2>
        </div>
      ) : (
        <>
          <div className="border-b border-box-line px-5 pt-4 pb-3.5">
            <h2 className="text-base leading-snug font-semibold text-bone [text-wrap:balance]">{state.query}</h2>
            <div className="mt-1.5 flex min-h-6 items-center justify-between gap-3 text-xs text-fog">
              <p>
                {replay ? `Recorded run, ${formatDate(replay.recordedAt)}` : 'Live run'} · {DEPTH_LABEL[state.depth]}{' '}
                depth
                {state.mockMode && ' · mock providers'}
              </p>
              {replay && running && (
                <button
                  type="button"
                  onClick={onSkip}
                  className="-mr-1.5 inline-flex shrink-0 items-center gap-1 rounded-[3px] px-1.5 py-0.5 font-medium text-bone transition-colors hover:bg-box-raise"
                >
                  <FastForward className="size-3.5" aria-hidden="true" />
                  Skip to report
                </button>
              )}
            </div>
          </div>
          <CostMeter meter={state.meter} phase={phase} elapsedMs={clockMs} live={running && !replay} />
        </>
      )}
      <Timeline state={state} activeSourceId={activeSourceId} onOpenSource={onOpenSource} />
    </div>
  )
}
