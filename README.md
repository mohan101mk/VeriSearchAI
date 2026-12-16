# VeriSearch

VeriSearch is a multi-agent research engine that checks its own citations. You ask a question. It splits the question into sub-questions and sends parallel workers to search. Every passage it keeps is filed, verbatim, in an evidence register. A synthesizer then writes a cited report, and an **adversarial citation auditor** breaks that report into atomic claims and checks each one against the exact passage it cites. Claims that fail go back for targeted re-research and a sentence-level rewrite. Anything that still fails is marked in the report, never hidden.

The whole run streams to a split-screen workspace. On the left is the live execution trace, with a cost meter and the evidence register filling up. On the right is the audited report, with claim marks, clickable `[S#]` citations and an evidence drawer that shows the verbatim passage beside the auditor's verdict.

- **Backend:** Python 3.12, LangGraph 1.3, FastAPI with native server-sent events, Gemini through `google-genai` plus optional Groq (OpenAI-compatible) as a second free tier, Tavily search. Managed with uv.
- **Frontend:** React 19, Vite, TypeScript (strict, `noUncheckedIndexedAccess`, zero `any`), Tailwind v4, zod-validated event stream.
- **Works without keys.** Deterministic mock providers drive the full pipeline, and three recorded real runs replay in the browser.

## Architecture

```mermaid
flowchart TD
    Q(["Question · depth · budget cap"]) --> Scope["Scope planner<br/>sub-questions"]
    Scope --> Sup{{"Supervisor<br/>Send() fan-out"}}
    Sup -->|"one task per sub-question"| W["Researcher workers ×N, in parallel<br/>search → keep verbatim passages only"]
    W --> Reg[("Evidence register<br/>S1 … Sn")]
    Reg --> Syn["Synthesizer<br/>cited draft, or a rewrite of flagged sentences only"]
    Syn --> Aud["Adversarial citation auditor<br/>atomic claims · cited-passage check · quote guard"]
    Aud -->|"claims flagged, loops and budget left"| Sup
    Sup -.->|"targeted re-research for flagged claims"| W
    Aud -->|"all verified, or loop / budget cap"| Fin["Finalize<br/>badges · metrics · annotated export"]
    Fin --> SSE[/"Typed SSE events"/]
    SSE --> UI["React workspace<br/>trace · audited report · evidence drawer"]
```

Every conditional edge checks the budget cap. The auditor's edge also enforces the remediation-loop cap. When the cap is reached the run finalizes cleanly with the unverified claims marked, instead of erroring.

### The audit, step by step

1. **Claim extraction.** Each cited sentence is split into atomic claims, and each claim keeps the exact substring (its *anchor*) it came from, so the UI can mark it.
2. **Deterministic precheck.** Claims with no citation are marked `uncited`, and citations to sources that aren't in the register are marked `fabricated_citation`. Neither needs a model.
3. **Adversarial verification.** The auditor model sees each claim beside the full text of the passages it cites. Its verdict is one of `supported`, `partially_supported`, `unsupported`, `misattributed` (a different register source states it) or `contradicted`.
4. **Quote guard.** A `supported` verdict must quote the passage verbatim. If the quote can't be found in the cited passage, the verdict is downgraded.
5. **Remediation.** The supervisor turns flagged claims into targeted searches (capped per depth). Workers file new passages, and the synthesizer rewrites only the flagged sentences. Each rewrite keeps its original, and the drawer shows it struck through. Then the auditor runs again.
6. **Halt.** The run stops when every claim passes, or when it hits the loop cap, the budget cap, or a model outage. The report says which.

### Model routing

Every role has a fallback chain. The first model that is available and within quota answers. A 429 benches a model for the run; two 503s or a timeout bench it briefly. If every model in a chain is benched and the shortest wait is a short overload, the client waits it out once before giving up.

Chains can mix providers. Entries starting `groq:` go to Groq and everything else to Gemini, so two free tiers pool into one: when Gemini's daily quota runs out, the run carries on with Groq instead of degrading. Groq entries are skipped when `GROQ_API_KEY` is not set.

| Role | Chain (first available answers) | Why |
|---|---|---|
| Scope, supervisor, synthesizer | `gemini-3.1-pro-preview → 3.6-flash → 3.8-flash → 3.5-flash-lite → groq:gpt-oss-120b → groq:qwen3.8-27b` | Planning and long-form writing under strict citation rules. |
| Auditor | same strong chain | The checker has to be at least as capable as the writer. |
| Claim extractor | `3.6-flash → 3.5-flash-lite → groq:gpt-oss-120b → groq:gpt-oss-20b` | Mechanical splitting. |
| Worker compression | `3.5-flash-lite → 3.6-flash → groq:gpt-oss-20b` | Runs once per worker in parallel. It only picks verbatim spans, and each one is string-checked against the page. Groq is last because these prompts (up to ~10K tokens) rarely fit its free 8K-token minute. |
| Eval judge | `groq:gpt-oss-120b → 3.6-flash → 3.5-flash-lite → groq:qwen3.8-27b` | Scores every claim in the benchmark. Groq first, so a different model family judges the reports Gemini wrote. |

Groq-specific handling (`llm/groq.py`): requests to each model are paced (6 s apart for the free 10-a-minute limit); a prompt too big for the 8K-token minute is skipped locally without spending a request; the completion cap shrinks to fit what is left of that minute; a daily limit benches the model for an hour, while a per-minute 429 waits for `retry-after`. Output uses JSON-schema mode and is validated with pydantic, falling back to JSON-object mode if a model rejects the schema.

**Free-tier note.** A free Google AI Studio key allows 0 requests to Pro and about 20 requests per day per Flash model. A quick run makes 10–25 model calls. On a free key the strong roles therefore fall back to Flash and then Flash-Lite. Turning on billing removes the cap, and no code change is needed because Pro is already first in every chain. A free Groq key adds about 100 requests a day per Groq model (10 a minute, 8,000 tokens a minute; Dec 2026) behind Gemini. The cost meter always charges list prices, so the budget cap means the same thing on any key.

**Graceful degradation.** A model outage never crashes a run:

- Scope falls back to researching the question as a single sub-question.
- Remediation falls back to searching the claim's key terms.
- If no writer model is available, the run files the verbatim evidence digest, unaudited and labelled as such.
- If revision fails, the audited draft stands.
- Claims the auditor can't reach are marked `not_checked` and the run halts as `models_unavailable`.

Each fallback also emits a visible notice.

## Run it

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/), plus Node 22 or newer.

```bash
cp .env.example .env
```

Add `GOOGLE_API_KEY` and `TAVILY_API_KEY` to `.env`, and optionally `GROQ_API_KEY` (free at console.groq.com) for more daily runs. Leave the Google and Tavily keys blank to run everything on the mock providers.

**Backend** (http://localhost:8000):

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload
```

**Frontend** (http://localhost:5173; it proxies `/api` to the backend):

```bash
cd frontend && npm install && npm run dev
```

**Docker** (http://localhost:8080; nginx serves the build and proxies the event stream unbuffered):

```bash
docker compose up --build
```

The API reads its keys from `.env` at run time; they are never baked into an image. The first build downloads the Python, Node and nginx base images plus all dependencies; on a slow network where Docker Hub times out, a registry mirror such as `"registry-mirrors": ["https://mirror.gcr.io"]` in Docker Desktop's Docker Engine settings helps.

**No keys and no backend?** Open the frontend and choose a recorded run under *Recorded runs*. These are real event logs from live runs, replayed through the same reducer and components as a live stream:

- GLP-1 long-term outcomes: 24 claims, 11 flagged, 2 re-research loops, 22 of 22 verified
- Sodium-ion vs LFP for grid storage: 23 of 23 verified after 1 loop
- Four-day work week trials: 17 of 17 verified after 2 loops

### API

`POST /api/research/stream` returns `text/event-stream`. The request body:

```json
{ "query": "How safe are home heat pumps in very cold climates?",
  "depth": "quick | standard | deep",
  "budget_usd": 0.30,
  "max_audit_loops": 2,
  "enable_auditor": true }
```

Events form a discriminated union on `type`. The backend defines them in `backend/app/schemas/events.py` and the frontend mirrors them in `frontend/src/types/events.ts` with zod:

| Group | Event types |
|---|---|
| Run lifecycle | `run_started`, `phase_change`, `scope_planned` |
| Research | `worker_started`, `source_found`, `worker_completed`, `evidence_registered` |
| Writing and audit | `draft_ready`, `claims_extracted`, `audit_verdict`, `audit_summary`, `remediation_planned` |
| Status and result | `budget_update`, `notice`, `final_report`, `error` |

`GET /health` reports status, mock mode and the primary models. `GET /api/config` reports budget limits and depth profiles.

| Depth | Sub-questions | Searches each | Results per search | Target words | Max claims re-researched per loop |
|---|---|---|---|---|---|
| quick | 3 | 1 | 4 | 350 | 2 |
| standard | 4 | 1 | 5 | 600 | 3 |
| deep | 5 | 2 | 5 | 900 | 4 |

## Faithfulness benchmark

`evals/` compares three configurations on 20 questions (`evals/dataset.json`: multi-hop, temporal and conflicting-evidence questions):

1. **Baseline**: one search and one model call that writes a cited summary. It uses the same writer model chain and the same search provider.
2. **VeriSearch, no auditor**: the parallel research pipeline without the audit loop.
3. **VeriSearch, audited**: the full pipeline.

```bash
uv run --project backend python -m evals.run_benchmark --smoke
```

That command runs 5 queries live. For other runs:

```bash
uv run --project backend python -m evals.run_benchmark
```

That runs all 20 queries, which needs a billed key or several days of free quota.

```bash
uv run --project backend python -m evals.run_benchmark --resume
```

That finishes a run that a quota cut short.

```bash
uv run --project backend python -m evals.run_benchmark --mock --limit 3
```

That is an offline dry run of the harness itself.

The metrics:

- **Claim faithfulness.** The share of factual sentences that the run's own evidence fully states. An LLM judge scores it (the spec's fallback, used because DeepEval's default judge needs an OpenAI key this project doesn't use). The judge's prompt was written independently of the auditor's, and it sees every source the run had, not just the cited ones.
- **Citation support.** The share of factual sentences whose own cited sources, read together, fully state them; an uncited claim has none. This is ALCE's citation recall.
- **Citation precision.** The share of `[S#]` citations that state at least part of the sentence they are attached to (ALCE's citation precision).
- **Figure guard.** A small judge grading its own model family is lenient: in the first smoke run it credited sources for figures they don't contain. So after the judge, a deterministic check requires every figure in a sentence (other than those in the question) to appear in the evidence credited for it, or the verdict is lowered. It normalises "7,000"/"7000", ".22"/"0.22", "5.0"/"5" and "2023-24", and errs strict on unit conversions.
- **Catch rate.** Two kinds of error are planted into each audited final report: a citation swapped for a register source that doesn't state the sentence, and a figure changed to one the source doesn't contain. The report is then audited once, and the catch rate is the share of planted errors flagged. The probe also reports how often already-verified claims get flagged on re-audit (false alarms). The backend test suite plants the same misattribution and checks that the full graph catches, re-researches and repairs it.
- **p50 latency and average cost per run.** Wall clock per run, with runs executed one at a time. Cost is the list-price metering of the run itself; judge and probe costs are reported separately.

Results land in `evals/results/benchmark_summary.json` and `evals/results/benchmark_table.md`.

<!-- benchmark:start -->
**Smoke run, 15 Dec 2026:** 5 queries (q02, q08, q11, q15, q19, covering all three categories) × 3 configurations, `quick` depth, $0.30 cap, up to 2 audit loops. All 15 runs complete.

| Configuration | Claim faithfulness | Citation support | Citation precision | Planted errors caught | p50 latency | Avg cost / run |
|---|---:|---:|---:|---:|---:|---:|
| Baseline (single search + summarise) | 96% | 95% | 100% | none (no checker) | 7 s | $0.011 |
| VeriSearch, no auditor | 89% | 89% | 100% | none (no checker) | 17 s | $0.036 |
| VeriSearch, audited | 100% | 98% | 100% | 19/19 (10 misattributions, 9 altered figures) | 102 s | $0.071 |

- The audited pipeline is the only configuration in which every claim was judged fully supported, and the only one that catches planted errors. On re-audit it also flagged 6% of claims that had been verified and were not planted (false alarms).
- The multi-worker pipeline without the auditor scores *below* the single-search baseline: it writes longer reports from more sources, so it has more room to overreach. That gap is what the audit loop closes.
- **Read these as a smoke test, not a result.** Five queries is a small sample. The free-tier key had exhausted the Flash models' daily quota, so every configuration, *and the judge*, ran on `gemini-3.5-flash-lite`, and the judge is grading its own model family (the figure guard above exists because of that). The full 20-query run with the configured model chains is still to do.
- Judge cost for the 15 runs was $0.058 and the planted-error probe $0.055, on top of the run costs above. Cost is list-price metering; on a free-tier key the real bill is $0.
<!-- benchmark:end -->

## Development

```bash
cd backend && uv run ruff check . && uv run mypy && uv run pytest
```

```bash
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
```

To record a new demo replay (needs keys), run:

```bash
cd backend && uv run python scripts/record_replay.py <slug> "<question>" --depth quick
```

Then rebuild the replay menu:

```bash
cd backend && uv run python scripts/build_replay_manifest.py
```

The backend tests that matter most:

- `tests/test_auditor.py`: a planted misattributed citation is caught. The full graph re-researches it, rewrites only that sentence, records the revision and ends verified.
- `tests/test_budget.py`: a $0.01 budget halts cleanly with a report and a notice, not an error.
- `tests/test_degraded.py`: model outages at every stage degrade the run instead of crashing it.

The frontend tests replay every recorded run through the reducer. They assert that every audited claim's anchor lands on a visible, clickable sentence in the rendered report.

## Layout

```
backend/
  app/
    main.py              FastAPI app: /api/research/stream, /health, /api/config
    streaming.py         graph run → typed SSE events, cost meter, fallback notices
    config.py            settings, model chains, price table, depth profiles
    graph/builder.py     StateGraph wiring, Send() fan-out, RetryPolicy
    graph/nodes/         scope, supervisor, worker, registry, synthesizer, auditor, finalize
    agents/              prompts, Gemini agents, deterministic mock agents
    llm/client.py        fallback chains across providers, last-resort wait
    llm/gemini.py        Gemini attempts: quota and overload breaker, exact metering
    llm/groq.py          Groq attempts: pacing, token-minute fit, JSON-schema output
    tools/search.py      Tavily client, URL dedup, mock search
  scripts/               replay recording and manifest
  tests/
frontend/src/
  api/                   SSE parser, streaming client
  types/events.ts        zod mirror of the event union
  state/run.ts           one reducer for live and replayed runs
  components/            top bar, trace pane, report, evidence drawer
  report/markdown.ts     Markdown reader that maps claim anchors onto rendered sentences
  data/replays/          three recorded runs
evals/                   dataset, baseline, judge, planted-error probe, runner, results
docs/build-log.html      decisions made during the build, and why
```

## Limitations

- On a free Gemini key, live runs are rate-limited to a handful per day, and the strong roles run on Flash or Flash-Lite. A free Groq key raises that, but Groq's open models are weaker writers and auditors than Gemini, so a run that reaches them may audit less sharply. Recorded runs and the benchmark list the models that actually answered.
- The auditor checks claims against the passages the workers kept, not the whole web. A claim can be faithful to a source that is itself wrong.
- Without a Groq key, the judge and the pipeline share a model family. The judge's prompt and inputs are independent, but self-preference bias can't be ruled out. With a Groq key the judge starts on gpt-oss-120b, a different family; the published smoke numbers predate this and used a Gemini judge.
