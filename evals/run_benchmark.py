"""Compare Baseline vs VeriSearch (no auditor) vs VeriSearch (audited).

Usage, from the repository root::

    uv run --project backend python -m evals.run_benchmark --smoke          # 5 queries, live
    uv run --project backend python -m evals.run_benchmark                  # all 20, live
    uv run --project backend python -m evals.run_benchmark --mock --limit 3 # offline dry run
    uv run --project backend python -m evals.run_benchmark --resume         # finish a partial run

Each run is saved under ``results/runs/<config>/<query>.json`` (git-ignored) so a
run cut short by a quota can be resumed. The summary lands in
``results/benchmark_summary.json`` and ``results/benchmark_table.md``. Mock mode
writes to ``results/mock/`` instead: its numbers check the plumbing, nothing more.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import logging
import statistics
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from app.config import Depth, Settings, get_settings
from app.llm.gemini import GeminiClient
from app.runtime import RunContext, build_context
from app.schemas.events import ErrorEvent, FinalReportEvent
from app.schemas.report import FinalReport
from app.streaming import ResearchRequest, stream_research

from .baseline_agent import run_baseline
from .judge import judge_run
from .outcome import (
    CONFIG_LABEL,
    CONFIGS,
    ConfigName,
    Query,
    RunOutcome,
    Source,
    load_dataset,
)
from .probe import run_probe

RESULTS_DIR = Path(__file__).resolve().parent / "results"
log = logging.getLogger("verisearch.evals")


# --------------------------------------------------------------------------- running


def _from_report(outcome: RunOutcome, report: FinalReport) -> None:
    outcome.markdown = report.markdown
    outcome.sources = [
        Source(
            source_id=s.source_id,
            title=s.title,
            url=s.url,
            text=s.verbatim_snippet,
            sub_question=s.sub_question,
        )
        for s in report.sources
    ]
    outcome.cost_usd = report.metrics.spent_usd
    outcome.models = dict(report.models_used)
    outcome.halt_reason = report.metrics.halt_reason
    if report.metrics.audited:
        outcome.pipeline_faithfulness = report.metrics.faithfulness_score
        outcome.pipeline_claims = report.metrics.total_claims
        outcome.revised_claims = report.metrics.revised_claims
        outcome.audit_loops = report.metrics.audit_loops


async def run_pipeline(
    query: Query,
    ctx: RunContext,
    *,
    config: ConfigName,
    depth: Depth,
    budget: float,
    loops: int,
) -> RunOutcome:
    outcome = RunOutcome(
        config=config, query_id=query.id, category=query.category, query=query.query
    )
    request = ResearchRequest(
        query=query.query,
        depth=depth,
        budget_usd=budget,
        max_audit_loops=loops,
        enable_auditor=config == "audited",
    )
    started = time.monotonic()
    async for event in stream_research(request, ctx):
        if isinstance(event, FinalReportEvent):
            _from_report(outcome, event.report)
        elif isinstance(event, ErrorEvent):
            outcome.error = event.message
    outcome.latency_s = time.monotonic() - started
    return outcome


async def run_one(
    query: Query,
    config: ConfigName,
    ctx: RunContext,
    llm: GeminiClient | None,
    args: argparse.Namespace,
) -> RunOutcome:
    if config == "baseline":
        outcome = await run_baseline(query, ctx, llm, depth=args.depth)
    else:
        outcome = await run_pipeline(
            query, ctx, config=config, depth=args.depth, budget=args.budget, loops=args.loops
        )
    return await score(outcome, ctx, llm, args)


def _has_report(outcome: RunOutcome) -> bool:
    return outcome.error is None and not outcome.degraded and bool(outcome.markdown.strip())


def _needs_judge(outcome: RunOutcome) -> bool:
    return outcome.judgement is None or outcome.judgement.error is not None


def _needs_probe(outcome: RunOutcome, args: argparse.Namespace) -> bool:
    if outcome.config != "audited" or args.no_probe:
        return False
    probe = outcome.probe
    # "no plantable sentences" is a property of the report; only model outages are retried.
    return probe is None or (
        probe.error is not None and ("unavailable" in probe.error or "capacity" in probe.error)
    )


async def score(
    outcome: RunOutcome, ctx: RunContext, llm: GeminiClient | None, args: argparse.Namespace
) -> RunOutcome:
    """Judge a finished run (and probe an audited one), skipping what is already done."""
    if not _has_report(outcome):
        return outcome
    if _needs_judge(outcome):
        outcome.judgement = await judge_run(outcome, llm)
    if _needs_probe(outcome, args):
        outcome.probe = await run_probe(outcome, ctx)
    return outcome


# --------------------------------------------------------------------------- summary


def _mean(values: Sequence[float]) -> float | None:
    return statistics.fmean(values) if values else None


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def _why_incomplete(o: RunOutcome) -> str:
    if o.error:
        return o.error[:200]
    if o.degraded:
        return "models ran out of capacity mid-run (free-tier quota or overload)"
    if o.judgement is None:
        return "not judged"
    return o.judgement.error or "empty report"


def summarise_config(config: ConfigName, outcomes: list[RunOutcome]) -> dict[str, Any]:
    done = [o for o in outcomes if o.complete]
    judged = [o.judgement for o in done if o.judgement is not None]
    claims = sum(len(j.claims) for j in judged)
    citations = sum(j.citations for j in judged)
    models = sorted({m for o in done for m in o.models.values()})
    entry: dict[str, Any] = {
        "label": CONFIG_LABEL[config],
        "runs": len(outcomes),
        "complete": len(done),
        "incomplete": [
            {"query_id": o.query_id, "reason": _why_incomplete(o)}
            for o in outcomes
            if not o.complete
        ],
        "faithfulness": _mean([j.faithfulness for j in judged if j.faithfulness is not None]),
        "faithfulness_micro": _ratio(sum(j.supported for j in judged), claims),
        "partially_supported_rate": _ratio(sum(j.partial for j in judged), claims),
        "citation_support": _mean(
            [j.citation_support for j in judged if j.citation_support is not None]
        ),
        "citation_support_micro": _ratio(sum(j.cited_support for j in judged), claims),
        "citation_precision": _mean(
            [j.citation_precision for j in judged if j.citation_precision is not None]
        ),
        "citation_precision_micro": _ratio(sum(j.relevant_citations for j in judged), citations),
        "figure_guard_downgrades": sum(j.guarded for j in judged),
        "cited_claim_rate": _ratio(sum(1 for j in judged for s in j.claims if s.cited), claims),
        "claims_judged": claims,
        "p50_latency_s": statistics.median([o.latency_s for o in done]) if done else None,
        "avg_cost_usd": _mean([o.cost_usd for o in done]),
        "avg_sources": _mean([float(len(o.sources)) for o in done]),
        "models": models,
    }
    if config != "audited":
        entry |= {"checker": False, "catch_rate": 0.0}
        return entry

    probes = [o.probe for o in done if o.probe is not None and o.probe.error is None]
    plants = [p for pr in probes for p in pr.plants]
    by_kind: dict[str, dict[str, Any]] = {}
    for kind in ("misattribution", "fabricated_number"):
        mine = [p for p in plants if p.kind == kind]
        by_kind[kind] = {
            "planted": len(mine),
            "caught": sum(1 for p in mine if p.caught),
            "catch_rate": _ratio(sum(1 for p in mine if p.caught), len(mine)),
        }
    entry |= {
        "checker": True,
        "catch_rate": _ratio(sum(1 for p in plants if p.caught), len(plants)),
        "planted": len(plants),
        "catch_rate_by_kind": by_kind,
        "false_alarm_rate": _ratio(
            sum(pr.unplanted_flagged for pr in probes), sum(pr.unplanted_claims for pr in probes)
        ),
        "probe_errors": [
            {"query_id": o.query_id, "reason": o.probe.error}
            for o in done
            if o.probe is not None and o.probe.error is not None
        ],
        "pipeline_self_reported_faithfulness": _mean(
            [o.pipeline_faithfulness for o in done if o.pipeline_faithfulness is not None]
        ),
        "avg_revised_claims": _mean([float(o.revised_claims or 0) for o in done]),
        "avg_audit_loops": _mean([float(o.audit_loops or 0) for o in done]),
    }
    return entry


def build_summary(
    outcomes: list[RunOutcome],
    queries: list[Query],
    args: argparse.Namespace,
    *,
    mode: str,
    stopped_early: str | None,
) -> dict[str, Any]:
    judges = [o.judgement for o in outcomes if o.judgement is not None]
    return {
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": mode,
        "dataset": "evals/dataset.json",
        "queries": [q.id for q in queries],
        "categories": sorted({q.category for q in queries}),
        "depth": args.depth,
        "budget_usd": args.budget,
        "max_audit_loops": args.loops,
        "judge": {
            "kind": judges[0].kind if judges else None,
            "models": sorted({m for j in judges for m in j.models}),
            "cost_usd": round(sum(j.cost_usd for j in judges), 6),
        },
        "probe_cost_usd": round(sum(o.probe.cost_usd for o in outcomes if o.probe is not None), 6),
        "stopped_early": stopped_early,
        "configs": {
            config: summarise_config(config, [o for o in outcomes if o.config == config])
            for config in CONFIGS
            if any(o.config == config for o in outcomes)
        },
    }


def _pct(value: object) -> str:
    return f"{value * 100:.0f}%" if isinstance(value, float) else "–"


def render_table(summary: dict[str, Any]) -> str:
    configs = cast(dict[str, dict[str, Any]], summary["configs"])
    lines = [
        "| Configuration | Claim faithfulness | Citation support | Citation precision | Catch rate (planted errors) | p50 latency | Avg cost / run | Complete runs |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for entry in configs.values():
        catch = _pct(entry["catch_rate"]) + ("" if entry["checker"] else " (no checker)")
        latency = entry["p50_latency_s"]
        cost = entry["avg_cost_usd"]
        lines.append(
            f"| {entry['label']} | {_pct(entry['faithfulness'])} | {_pct(entry['citation_support'])} "
            f"| {_pct(entry['citation_precision'])} "
            f"| {catch} | {f'{latency:.0f} s' if latency is not None else '–'} "
            f"| {f'${cost:.3f}' if cost is not None else '–'} | {entry['complete']}/{entry['runs']} |"
        )
    return "\n".join(lines)


def render_markdown(summary: dict[str, Any]) -> str:
    configs = cast(dict[str, dict[str, Any]], summary["configs"])
    judge = cast(dict[str, Any], summary["judge"])
    mock = summary["mode"] == "mock"
    head = [
        "# VeriSearch faithfulness benchmark",
        "",
        f"Mode: **{summary['mode']}**"
        + (
            " (deterministic mock providers and a lexical judge: these numbers check the harness, they are not results)"
            if mock
            else ""
        )
        + f" · {len(summary['queries'])} queries ({', '.join(summary['queries'])})"
        + f" · depth `{summary['depth']}` · budget cap ${summary['budget_usd']:.2f}"
        + f" · up to {summary['max_audit_loops']} audit loops · generated {summary['generated_at'][:10]}",
        "",
        render_table(summary),
        "",
        "## How to read it",
        "",
        "- **Claim faithfulness**: share of factual sentences that the run's own evidence fully states, averaged per run. "
        + (
            f"Scored by an LLM judge ({', '.join(judge['models']) or 'n/a'}) with a prompt written independently of the pipeline's auditor; "
            "the judge sees every source the run had, not only the cited ones."
            if judge["kind"] == "llm"
            else "Scored by lexical overlap in mock mode."
        ),
        "- **Citation support** (ALCE citation recall): share of factual sentences whose own cited sources, read together, fully state them. An uncited claim has none.",
        "- **Citation precision** (ALCE): share of `[S#]` citations that state at least part of the sentence they are attached to.",
        "- **Figure guard**: after the judge, every figure in a sentence (other than those in the question) must appear in the evidence credited for it, or the verdict is lowered; it errs strict on unit conversions.",
        "- **Catch rate**: errors planted into each audited final report (a citation swapped for a source that does not state the sentence, or a figure changed to one the source does not contain), then audited once. Caught means the auditor did not mark that sentence verified. Baseline and no-auditor runs have no checker, so planted errors pass through them by construction.",
        "- **Cost**: list-price metering of the run itself (judge and probe excluded); on a free-tier key the real bill is $0. **Latency**: wall clock per run, runs executed one at a time.",
    ]
    audited = configs.get("audited")
    if audited is not None and audited.get("planted"):
        kinds = cast(dict[str, dict[str, Any]], audited["catch_rate_by_kind"])
        parts = [
            f"{k.replace('_', ' ')}: {v['caught']}/{v['planted']}"
            for k, v in kinds.items()
            if v["planted"]
        ]
        head += [
            "",
            "## Audited runs in detail",
            "",
            f"- Planted errors caught: {'; '.join(parts)}. Unplanted (already verified) claims flagged on re-audit: {_pct(audited['false_alarm_rate'])}.",
            f"- The pipeline's own auditor reported {_pct(audited['pipeline_self_reported_faithfulness'])} of claims verified; the independent judge scored {_pct(audited['faithfulness'])}.",
            f"- Average sentences rewritten by remediation: {audited['avg_revised_claims'] or 0:.1f}; average audit loops: {audited['avg_audit_loops'] or 0:.1f}.",
        ]
    head += ["", "## Models", ""]
    if mock:
        head.append("Mock providers report the configured model names; no model was called.")
    head += [f"- {e['label']}: {', '.join(e['models']) or '–'}" for e in configs.values()]
    incomplete = [(e["label"], i) for e in configs.values() for i in e["incomplete"]]
    if incomplete or summary["stopped_early"]:
        head += ["", "## Incomplete runs", ""]
        if summary["stopped_early"]:
            head.append(f"- Stopped early: {summary['stopped_early']}")
        head += [f"- {label}, {i['query_id']}: {i['reason']}" for label, i in incomplete]
    return "\n".join(head) + "\n"


# --------------------------------------------------------------------------- files


def load_run(path: Path) -> RunOutcome | None:
    if not path.exists():
        return None
    return RunOutcome.model_validate_json(path.read_text(encoding="utf-8"))


def save_run(path: Path, outcome: RunOutcome) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(outcome.model_dump_json(indent=2), encoding="utf-8")


def write_outputs(out_dir: Path, summary: dict[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "benchmark_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "benchmark_table.md").write_text(render_markdown(summary), encoding="utf-8")


# --------------------------------------------------------------------------- cli


def select_queries(args: argparse.Namespace) -> list[Query]:
    queries = load_dataset()
    if args.ids:
        wanted = [i.strip() for i in args.ids.split(",") if i.strip()]
        known = {q.id: q for q in queries}
        missing = [i for i in wanted if i not in known]
        if missing:
            raise SystemExit(f"Unknown query ids: {', '.join(missing)}")
        return [known[i] for i in wanted]
    if args.smoke:
        queries = [q for q in queries if q.smoke]
    return queries[: args.limit] if args.limit else queries


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--smoke", action="store_true", help="the 5-query subset marked in the dataset"
    )
    parser.add_argument("--ids", help="comma-separated query ids, e.g. q02,q08")
    parser.add_argument("--limit", type=int, default=0, help="first N selected queries")
    parser.add_argument(
        "--configs", default=",".join(CONFIGS), help="subset of baseline,no_auditor,audited"
    )
    parser.add_argument("--depth", default="quick", choices=["quick", "standard", "deep"])
    parser.add_argument("--budget", type=float, default=0.30)
    parser.add_argument("--loops", type=int, default=2)
    parser.add_argument(
        "--mock", action="store_true", help="offline: mock providers, lexical judge"
    )
    parser.add_argument("--resume", action="store_true", help="reuse finished runs saved earlier")
    parser.add_argument("--no-probe", action="store_true", help="skip the planted-error probe")
    parser.add_argument(
        "--rejudge",
        action="store_true",
        help="with --resume: score saved runs again with the current judge (runs are not repeated)",
    )
    parser.add_argument(
        "--stop-after-degraded",
        type=int,
        default=2,
        help="stop when this many runs in a row lose their models (daily quota spent)",
    )
    parser.add_argument("--out", type=Path, help="results directory (default: evals/results)")
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> dict[str, Any]:
    args = parse_args(argv)
    configs = [c for c in CONFIGS if c in {s.strip() for s in args.configs.split(",")}]
    if not configs:
        raise SystemExit("No known configs selected")

    if args.mock:
        settings = Settings(use_mock_providers=True, mock_latency_scale=0.0)
    else:
        settings = get_settings()
        if settings.mock_mode:
            raise SystemExit(
                "GOOGLE_API_KEY and TAVILY_API_KEY are needed for a live benchmark "
                "(or pass --mock for an offline dry run)."
            )
    ctx = build_context(settings)
    llm = None if ctx.mock_mode else GeminiClient(settings)
    mode = "mock" if ctx.mock_mode else "live"
    out_dir: Path = args.out or (RESULTS_DIR / "mock" if args.mock else RESULTS_DIR)
    runs_dir = out_dir / "runs"

    queries = select_queries(args)
    total = len(queries) * len(configs)
    print(f"{mode} benchmark: {len(queries)} queries × {len(configs)} configs → {out_dir}")

    outcomes: list[RunOutcome] = []
    degraded_streak = 0
    stopped_early: str | None = None
    done = 0
    for query in queries:
        for config in configs:
            done += 1
            path = runs_dir / config / f"{query.id}.json"
            saved = load_run(path) if args.resume or args.rejudge else None
            if saved is not None and args.rejudge and _has_report(saved):
                saved.judgement = None
            if saved is not None and saved.complete and not _needs_probe(saved, args):
                outcomes.append(saved)
                print(f"[{done}/{total}] {query.id} {config:<10} reused")
                continue
            if stopped_early:
                if saved is not None:
                    outcomes.append(saved)
                continue
            if saved is not None and _has_report(saved):
                # The run itself finished earlier; only its scoring is missing.
                outcome = await score(saved, ctx, llm, args)
            else:
                outcome = await run_one(query, config, ctx, llm, args)
            save_run(path, outcome)
            outcomes.append(outcome)
            j = outcome.judgement
            status = "ok" if outcome.complete else f"incomplete ({_why_incomplete(outcome)[:80]})"
            scores = (
                f" faith={_pct(j.faithfulness)} support={_pct(j.citation_support)}"
                f" precision={_pct(j.citation_precision)}"
                if j is not None and j.error is None
                else ""
            )
            catch = (
                f" caught={outcome.probe.caught}/{len(outcome.probe.plants)}"
                if outcome.probe is not None
                else ""
            )
            print(
                f"[{done}/{total}] {query.id} {config:<10} {status}{scores}{catch}"
                f" {outcome.latency_s:.0f}s ${outcome.cost_usd:.3f}",
                flush=True,
            )
            degraded_streak = degraded_streak + 1 if outcome.degraded or outcome.error else 0
            if degraded_streak >= args.stop_after_degraded > 0:
                stopped_early = (
                    f"{degraded_streak} runs in a row lost their models; the free-tier daily "
                    "quota is probably spent. Re-run with --resume after it resets."
                )
                print(stopped_early)

    selected_ids = {q.id for q in queries}
    summary = build_summary(
        [o for o in outcomes if o.query_id in selected_ids],
        queries,
        args,
        mode=mode,
        stopped_early=stopped_early,
    )
    write_outputs(out_dir, summary)
    print()
    print(render_table(summary))
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(main(sys.argv[1:]))
    except KeyboardInterrupt:
        raise SystemExit(130) from None
