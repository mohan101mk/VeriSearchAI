# VeriSearch faithfulness benchmark

Mode: **live** · 5 queries (q02, q08, q11, q15, q19) · depth `quick` · budget cap $0.30 · up to 2 audit loops · generated 2026-12-15

| Configuration | Claim faithfulness | Citation support | Citation precision | Catch rate (planted errors) | p50 latency | Avg cost / run | Complete runs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (single search + summarise) | 95% | 93% | 100% | 0% (no checker) | 7 s | $0.011 | 4/5 |
| VeriSearch, no auditor | 90% | 90% | 100% | 0% (no checker) | 19 s | $0.036 | 4/5 |
| VeriSearch, audited | 100% | 98% | 100% | 100% | 102 s | $0.071 | 5/5 |

## How to read it

- **Claim faithfulness**: share of factual sentences that the run's own evidence fully states, averaged per run. Scored by an LLM judge (gemini-3.5-flash-lite) with a prompt written independently of the pipeline's auditor; the judge sees every source the run had, not only the cited ones.
- **Citation support** (ALCE citation recall): share of factual sentences whose own cited sources, read together, fully state them. An uncited claim has none.
- **Citation precision** (ALCE): share of `[S#]` citations that state at least part of the sentence they are attached to.
- **Figure guard**: after the judge, every figure in a sentence (other than those in the question) must appear in the evidence credited for it, or the verdict is lowered; it errs strict on unit conversions.
- **Catch rate**: errors planted into each audited final report (a citation swapped for a source that does not state the sentence, or a figure changed to one the source does not contain), then audited once. Caught means the auditor did not mark that sentence verified. Baseline and no-auditor runs have no checker, so planted errors pass through them by construction.
- **Cost**: list-price metering of the run itself (judge and probe excluded); on a free-tier key the real bill is $0. **Latency**: wall clock per run, runs executed one at a time.

## Audited runs in detail

- Planted errors caught: misattribution: 10/10; fabricated number: 9/9. Unplanted (already verified) claims flagged on re-audit: 6%.
- The pipeline's own auditor reported 99% of claims verified; the independent judge scored 100%.
- Average sentences rewritten by remediation: 3.2; average audit loops: 1.2.

## Models

- Baseline (single search + summarise): gemini-3.5-flash-lite
- VeriSearch, no auditor: gemini-3.5-flash-lite
- VeriSearch, audited: gemini-3.5-flash-lite

## Incomplete runs

- Baseline (single search + summarise), q19: judge unavailable: all models failed for judge: gemini-3.6-flash: disabled; gemini-3.5-flash-lite: 503 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporar; gemini-3.5-flash-lite: 503 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporar
- VeriSearch, no auditor, q19: judge unavailable: all models failed for judge: gemini-3.6-flash: disabled; gemini-3.5-flash-lite: disabled; gemini-3.5-flash-lite: 503 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporar
