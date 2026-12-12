import { ArrowRight } from 'lucide-react'

import { REPLAYS } from '../../data/replays'
import { formatDuration, formatUsd } from '../../lib/format'
import { StatusLine, Tag } from '../ui/marks'

export function EmptyState({ onReplay }: { readonly onReplay: (slug: string) => void }) {
  return (
    <div className="px-6 pt-14 pb-24 lg:px-10">
      <div className="max-w-[64ch]">
        <h1 className="font-serif text-[2.25rem] leading-[1.12] font-semibold tracking-[-0.02em] text-ink [font-variation-settings:'opsz'_60] [text-wrap:balance]">
          Research that checks its own citations.
        </h1>
        <p className="mt-5 font-serif text-[1.0625rem] leading-[1.72] text-ink-soft">
          Ask a question above. VeriSearch splits it into sub-questions, sends parallel workers to search, and files
          every passage it keeps in an evidence register. Once the report is written, an adversarial auditor breaks it
          into atomic claims and checks each one against the exact passage it cites. Claims that fail go back for
          targeted re-research. Whatever still fails is marked, never hidden.
        </p>

        <h2 className="mt-10 font-sans text-sm font-semibold text-ink">Reading a report</h2>
        <dl className="mt-3 grid grid-cols-[2.5rem_1fr] items-baseline gap-x-3 gap-y-2.5 font-sans text-sm text-ink-soft">
          <dt className="flex justify-center">
            <StatusLine status="verified" width={24} />
          </dt>
          <dd>
            <span className="font-semibold text-ink">Verified.</span> The cited passage states the claim.
          </dd>
          <dt className="flex justify-center">
            <StatusLine status="needs_check" width={24} />
          </dt>
          <dd>
            <span className="font-semibold text-ink">Needs check.</span> The passage supports it only in part, not at
            all, or the claim has no citation.
          </dd>
          <dt className="flex justify-center">
            <StatusLine status="conflicting" width={24} />
          </dt>
          <dd>
            <span className="font-semibold text-ink">Conflicting.</span> The cited passage contradicts the claim.
          </dd>
          <dt className="flex justify-center">
            <Tag>S3</Tag>
          </dt>
          <dd>Opens the passage the auditor checked, its verdict and its reasoning.</dd>
        </dl>
      </div>

      <section className="mt-12 max-w-[72ch]" aria-labelledby="recorded-runs">
        <h2 id="recorded-runs" className="font-sans text-sm font-semibold text-ink">
          Watch a recorded run
        </h2>
        <p className="mt-1 font-sans text-sm text-ink-soft">
          Real runs with live models and web search, replayed from their event streams. No API keys needed.
        </p>
        <ul className="mt-4 divide-y divide-rule border-y border-rule">
          {REPLAYS.map((r) => (
            <li key={r.slug}>
              <button
                type="button"
                onClick={() => onReplay(r.slug)}
                className="group grid w-full grid-cols-[4.75rem_minmax(0,1fr)_auto] items-baseline gap-x-3 py-4 text-left transition-colors hover:bg-paper-shade focus-visible:bg-paper-shade"
              >
                <span className="pl-1">
                  <Tag className="translate-y-[-0.1em]">S1–S{r.sources}</Tag>
                </span>
                <span className="min-w-0">
                  <span className="block font-serif text-[1.0625rem] leading-snug text-ink group-hover:underline group-hover:decoration-ink-faint">
                    {r.question}
                  </span>
                  <span className="tnum mt-1 block font-sans text-xs text-ink-faint">
                    {r.verified} of {r.claims} claims verified
                    {r.revised > 0 && ` · ${r.revised} revised by re-research`}
                    {r.flagged > 0 && ` · ${r.flagged} still flagged`} · {r.sources} sources filed ·{' '}
                    {formatUsd(r.spent_usd)} · {formatDuration(r.elapsed_s * 1000)} live
                  </span>
                </span>
                <ArrowRight
                  className="mr-1 size-4 self-center text-ink-faint transition-transform group-hover:translate-x-0.5 group-hover:text-ink"
                  aria-hidden="true"
                />
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
