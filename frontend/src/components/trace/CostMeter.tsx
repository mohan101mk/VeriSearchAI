import { formatCap, formatDuration, formatTokens, formatUsd, modelLabel, nodeLabel } from '../../lib/format'
import type { Meter } from '../../state/run'

export function CostMeter({
  meter,
  phase,
  elapsedMs,
  live,
}: {
  readonly meter: Meter
  /** What the run is doing now ("Citation audit"), or how it ended. */
  readonly phase: string
  readonly elapsedMs: number
  readonly live: boolean
}) {
  const fraction = meter.budgetUsd > 0 ? Math.min(1, meter.spentUsd / meter.budgetUsd) : 0
  const fill =
    fraction >= 0.95 ? 'bg-conflict-lift' : fraction >= 0.75 ? 'bg-check-lift' : 'bg-buff'

  return (
    <section aria-label="Cost and usage" className="border-b border-box-line px-5 pt-4 pb-4">
      <div className="flex items-baseline justify-between gap-4">
        <p className="tnum text-[1.375rem] leading-none font-semibold tracking-[-0.01em] text-bone">
          {formatUsd(meter.spentUsd)}
          <span className="ml-1.5 text-sm font-normal text-fog">
            of {meter.budgetUsd > 0 ? formatCap(meter.budgetUsd) : 'n/a'} cap
          </span>
        </p>
        <p className="tnum text-sm whitespace-nowrap text-fog">
          <span className="font-semibold text-bone">{phase}</span> · {formatDuration(elapsedMs)}
          {live && <span className="sr-only"> elapsed</span>}
        </p>
      </div>

      <div
        role="meter"
        aria-label="Budget used"
        aria-valuemin={0}
        aria-valuemax={meter.budgetUsd}
        aria-valuenow={meter.spentUsd}
        aria-valuetext={`${formatUsd(meter.spentUsd)} of ${formatCap(meter.budgetUsd)}`}
        className="mt-3 h-1.5 overflow-hidden rounded-full bg-box-line"
      >
        <div
          className={`h-full rounded-full ${fill} transition-[width] duration-300 ease-out`}
          style={{ width: `${(fraction * 100).toFixed(2)}%` }}
        />
      </div>

      <dl className="tnum mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
        <dt className="text-fog">Tokens</dt>
        <dd className="text-bone">
          {formatTokens(meter.totalTokens)}{' '}
          <span className="text-fog">
            ({formatTokens(meter.inputTokens)} in, {formatTokens(meter.outputTokens)} out)
          </span>
        </dd>
        {meter.byNode.length > 0 && (
          <>
            <dt className="text-fog">By stage</dt>
            <dd className="flex flex-wrap gap-x-3 gap-y-0.5 text-bone">
              {meter.byNode.map((n) => (
                <span key={n.node}>
                  {nodeLabel(n.node)} <span className="text-fog">{formatUsd(n.usd)}</span>
                </span>
              ))}
            </dd>
          </>
        )}
        {meter.lastModel && (
          <>
            <dt className="text-fog">Last model</dt>
            <dd className="text-bone">{modelLabel(meter.lastModel)}</dd>
          </>
        )}
      </dl>
    </section>
  )
}
