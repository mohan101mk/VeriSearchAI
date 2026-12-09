import { useCallback, useEffect, useReducer, useRef } from 'react'

import { ProtocolError, type ResearchRequest, StreamError, streamResearch } from '../api/client'
import { loadReplay, type Playback, play } from '../data/replays'
import { initialRunState, type RunState, runReducer } from './run'

export interface ResearchRun {
  readonly state: RunState
  readonly startLive: (request: ResearchRequest) => void
  readonly startReplay: (slug: string) => void
  readonly stop: () => void
  /** Replays only: jump to the finished report. */
  readonly skipToEnd: () => void
  readonly reset: () => void
}

export function useResearchRun(): ResearchRun {
  const [state, dispatch] = useReducer(runReducer, initialRunState)
  const abortRef = useRef<AbortController | null>(null)
  const playbackRef = useRef<Playback | null>(null)

  const halt = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    playbackRef.current?.stop()
    playbackRef.current = null
  }, [])

  useEffect(() => halt, [halt])

  const startLive = useCallback(
    (request: ResearchRequest) => {
      halt()
      const controller = new AbortController()
      abortRef.current = controller
      dispatch({
        type: 'start',
        source: { kind: 'live' },
        query: request.query,
        depth: request.depth,
        budgetUsd: request.budget_usd,
      })
      void (async () => {
        try {
          for await (const event of streamResearch(request, controller.signal)) {
            dispatch({ type: 'event', event })
          }
          if (!controller.signal.aborted) {
            // The stream closed without a terminal event: the server went away mid-run.
            dispatch({ type: 'failed', message: 'The connection closed before the report was finished.' })
          }
        } catch (error) {
          if (controller.signal.aborted) return
          const message =
            error instanceof StreamError || error instanceof ProtocolError
              ? error.message
              : `The stream broke: ${error instanceof Error ? error.message : 'unknown error'}.`
          dispatch({ type: 'failed', message })
        }
      })()
    },
    [halt],
  )

  const startReplay = useCallback(
    (slug: string) => {
      halt()
      void (async () => {
        try {
          const replay = await loadReplay(slug)
          dispatch({
            type: 'start',
            source: { kind: 'replay', slug, recordedAt: replay.summary.recorded_at },
            query: replay.summary.question,
            depth: replay.summary.depth,
            budgetUsd: 0,
          })
          playbackRef.current = play(
            replay.events,
            (event) => dispatch({ type: 'event', event }),
            () => {
              playbackRef.current = null
            },
          )
        } catch (error) {
          dispatch({ type: 'start', source: { kind: 'replay', slug, recordedAt: '' }, query: slug, depth: 'quick', budgetUsd: 0 })
          dispatch({ type: 'failed', message: error instanceof Error ? error.message : 'The recorded run could not be loaded.' })
        }
      })()
    },
    [halt],
  )

  const stop = useCallback(() => {
    halt()
    dispatch({ type: 'cancelled' })
  }, [halt])

  const skipToEnd = useCallback(() => {
    playbackRef.current?.skip()
  }, [])

  const reset = useCallback(() => {
    halt()
    dispatch({ type: 'reset' })
  }, [halt])

  return { state, startLive, startReplay, stop, skipToEnd, reset }
}
