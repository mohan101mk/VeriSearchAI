import { ArrowDown } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import { EvidenceDrawer } from './components/drawer/EvidenceDrawer'
import type { Selection } from './components/report/ReportBody'
import { ReportPane } from './components/report/ReportPane'
import { TopBar } from './components/TopBar'
import { TracePane } from './components/trace/TracePane'
import { readDeepLink, syncAddressBar } from './lib/deepLink'
import { buildSources } from './lib/sources'
import { REPLAYS } from './data/replays'
import { useFollowTail } from './state/useFollowTail'
import { useBackendStatus } from './state/useHealth'
import { useResearchRun } from './state/useResearchRun'

type MobileView = 'trace' | 'report'

export default function App() {
  const run = useResearchRun()
  const backend = useBackendStatus()
  const { state, startReplay: beginReplay, reset: resetRun } = run
  // A shared link (?replay=…) opens that recorded run; read once, on first render.
  const [deepLink] = useState(() => readDeepLink(window.location.search, new Set(REPLAYS.map((r) => r.slug))))
  const [selection, setSelection] = useState<Selection | null>(() =>
    deepLink !== null && deepLink.sourceId !== null ? { sourceId: deepLink.sourceId, anchor: null } : null,
  )
  const [marksOn, setMarksOn] = useState(true)
  const [mobileView, setMobileView] = useState<MobileView>(deepLink !== null && !deepLink.atEnd ? 'trace' : 'report')

  useEffect(() => {
    if (deepLink !== null) beginReplay(deepLink.slug, { atEnd: deepLink.atEnd })
  }, [deepLink, beginReplay])
  // Live runs tick a local clock between events; replays show the recorded run's own clock.
  const [liveStartedAt, setLiveStartedAt] = useState<number | null>(null)
  const liveTicking = state.status === 'running' && state.source.kind === 'live'
  const now = useNow(liveTicking)
  const clockMs =
    liveTicking && liveStartedAt !== null ? Math.max(state.elapsedMs, now - liveStartedAt) : state.elapsedMs

  const sources = useMemo(
    () =>
      buildSources(state.registry, state.report, (id) => state.subQuestions.find((q) => q.id === id)?.question ?? null),
    [state.registry, state.report, state.subQuestions],
  )

  const closeDrawer = useCallback(() => setSelection(null), [])
  const select = useCallback((next: Selection) => {
    setSelection(next)
    setMobileView('report')
  }, [])
  const openSource = useCallback((sourceId: string) => select({ sourceId, anchor: null }), [select])

  const startReplay = useCallback(
    (slug: string) => {
      setSelection(null)
      setMobileView('trace')
      syncAddressBar(slug)
      beginReplay(slug)
    },
    [beginReplay],
  )
  const reset = useCallback(() => {
    syncAddressBar(null)
    resetRun()
  }, [resetRun])

  const running = state.status === 'running'
  // The trace follows the newest stage while a run streams in, until the reader scrolls away.
  const tail = useFollowTail(running, state.source)

  return (
    <div className="grid h-dvh grid-rows-[auto_auto_minmax(0,1fr)] lg:grid-rows-[auto_minmax(0,1fr)]">
      <TopBar
        running={running}
        replaying={state.source.kind === 'replay' && state.status !== 'idle'}
        hasRun={state.status !== 'idle'}
        backend={backend}
        onRun={(request) => {
          setSelection(null)
          setMobileView('trace')
          setLiveStartedAt(Date.now())
          syncAddressBar(null)
          run.startLive(request)
        }}
        onStop={run.stop}
        onReplay={startReplay}
      />

      <div role="tablist" aria-label="Pane" className="on-box flex border-b border-box-line bg-box-deep px-4 lg:hidden">
        {(['trace', 'report'] as const).map((view) => (
          <button
            key={view}
            type="button"
            role="tab"
            aria-selected={mobileView === view}
            onClick={() => setMobileView(view)}
            className="-mb-px border-b-2 border-transparent px-3 py-2 text-sm font-medium text-fog aria-selected:border-buff aria-selected:text-bone"
          >
            {view === 'trace' ? 'Trace' : 'Report'}
          </button>
        ))}
      </div>

      <main className="grid min-h-0 lg:grid-cols-[minmax(22rem,38fr)_62fr]">
        <section
          ref={tail.ref}
          aria-label="Execution trace"
          className={`on-box min-h-0 overflow-y-auto bg-box lg:block lg:border-r lg:border-box-line ${mobileView === 'trace' ? 'block' : 'hidden'}`}
        >
          <TracePane
            state={state}
            clockMs={clockMs}
            activeSourceId={selection?.sourceId ?? null}
            onOpenSource={openSource}
            onSkip={run.skipToEnd}
          />
          {running && !tail.following && (
            <div className="pointer-events-none sticky bottom-0 h-0">
              <button
                type="button"
                onClick={tail.resume}
                className="pointer-events-auto absolute bottom-4 left-1/2 inline-flex h-8 -translate-x-1/2 items-center gap-1.5 rounded-[4px] border border-fog/50 bg-box-deep px-3 text-xs font-semibold text-bone transition-colors hover:border-bone hover:bg-box-raise"
              >
                <ArrowDown className="size-3.5" aria-hidden="true" />
                Follow run
              </button>
            </div>
          )}
        </section>
        <section
          aria-label="Report"
          className={`relative min-h-0 overflow-y-auto bg-paper lg:block ${mobileView === 'report' ? 'block' : 'hidden'}`}
        >
          <ReportPane
            state={state}
            sources={sources}
            selection={selection}
            marksOn={marksOn}
            onToggleMarks={setMarksOn}
            onSelect={select}
            onReplay={startReplay}
            onReset={reset}
          />
        </section>
      </main>

      {selection !== null && (selection.sourceId === null || sources.has(selection.sourceId)) && (
        <EvidenceDrawer
          key={selection.anchor ?? `source:${selection.sourceId ?? ''}`}
          selection={selection}
          sources={sources}
          claims={state.claims}
          revisions={state.revisions}
          onSelect={setSelection}
          onClose={closeDrawer}
        />
      )}
    </div>
  )
}

/** Wall-clock time, refreshed twice a second while `active`. */
function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const id = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(id)
  }, [active])
  return now
}
