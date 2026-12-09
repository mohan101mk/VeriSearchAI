# Product

<!-- impeccable:product-schema 1 -->

> Inferred record. The owner asked for an autonomous build and was away, so this file was
> written from the build spec (`verisearch_autonomous_build_spec.md`) without an interview.
> Every line marked *(inferred)* is an assumption to confirm.

## Platform

web

## Stack

React 19 + Vite + TypeScript (strict, `noUncheckedIndexedAccess`) + Tailwind CSS v4 for the
frontend; Python 3.12 (uv) + LangGraph + FastAPI for the backend. Pinned by the build spec.

## Users

- Primary *(inferred)*: analysts, researchers and technically literate professionals who need a
  multi-source answer they can trust and defend, and who will check sources rather than take
  prose at face value.
- Secondary (named in the spec): portfolio visitors and recruiters evaluating the engineering,
  usually without API keys, through one-click demo prompts and a cached instant replay.

## Product Purpose

VeriSearch answers a research question with a cited report, then attacks its own citations: an
adversarial auditor splits the draft into atomic claims and checks each `[S#]` citation strictly
against the verbatim snippet stored in the Evidence Registry. Failing claims trigger targeted
re-research of only those claims, within a hard USD budget and loop cap. Success: the reader can
see, for every sentence, whether it is verified, needs checking, or conflicts with its source,
and can open the exact quote behind it.

## Positioning

Other research agents cite; VeriSearch proves. The differentiator is the visible audit: verbatim
quote, verdict and reasoning per claim, plus the live trace of how the answer was built and what
it cost.

## Operating Context

- A run is watched live (seconds to a few minutes): scope → parallel workers → synthesis → audit
  → optional remediation loops → final report, streamed over SSE.
- The user sets research depth (Quick / Standard / Deep) and a USD budget cap ($0.05–$1.00).
- The report is read long-form, then spot-checked by clicking citations into an evidence drawer.
- Reports are exported to Markdown.

## Capabilities and Constraints

- Models: Gemini (role-based fallback chains); search: Tavily. Free-tier keys mean Gemini Pro may
  be unavailable and Flash models answer instead; the UI must state which model answered.
- Mock providers run the full pipeline with synthetic sources when keys are missing.
- Claim statuses: `verified`, `needs_check`, `conflicting`. Verdicts: supported, partially
  supported, unsupported, contradicted, misattributed, uncited, fabricated citation.
- Cost meter shows list-price USD even on a free tier.

## Evidence on Hand

- Recorded demo replays from real runs (written during the build to
  `frontend/src/data/`). No testimonials, customers, or published benchmarks exist; benchmark
  numbers may only come from `evals/results/`.

## Product Principles

1. Proof over prose: every claim shows its source quote one click away.
2. Show the work: the live trace is part of the product, not a loading screen.
3. Uncertainty stays visible: flagged claims are marked, never hidden or silently dropped.
4. Cost is a first-class signal: spend and budget are always on screen.

## Accessibility & Inclusion

*(inferred)* WCAG 2.2 AA: status never conveyed by colour alone (badges carry text/shape),
keyboard access to every citation and the drawer, reduced-motion support for live animations.
