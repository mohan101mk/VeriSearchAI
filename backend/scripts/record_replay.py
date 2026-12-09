"""Record a live research run as a demo replay for the frontend.

Usage (from backend/):
    uv run python scripts/record_replay.py <slug> "<question>" [--depth quick] [--budget 0.30]

Writes ../frontend/src/data/replays/<slug>.json: the exact SSE event sequence the
API would have streamed, so the UI can replay a real run with no API keys.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.runtime import build_context
from app.streaming import ResearchRequest, stream_research

OUT_DIR = Path(__file__).resolve().parents[2] / "frontend" / "src" / "data" / "replays"


async def record(
    slug: str, question: str, depth: str, budget: float, loops: int, allow_degraded: bool
) -> Path:
    settings = get_settings()
    ctx = build_context(settings)
    if ctx.mock_mode:
        raise SystemExit("Refusing to record a replay in mock mode: set the API keys in .env")
    request = ResearchRequest(
        query=question,
        depth=depth,
        budget_usd=budget,
        max_audit_loops=loops,
        enable_auditor=True,
    )
    events: list[dict[str, object]] = []
    async for event in stream_research(request, ctx):
        payload = event.model_dump(mode="json")
        events.append(payload)
        print(f"{event.elapsed_ms / 1000:7.1f}s  {event.type}", flush=True)
    if not events or events[-1]["type"] != "final_report":
        raise SystemExit(f"Run did not finish with a report (last event: {events[-1]['type']})")
    report = events[-1]["report"]
    halt = report["metrics"]["halt_reason"] if isinstance(report, dict) else None
    if halt == "models_unavailable" and not allow_degraded:
        raise SystemExit("Models ran out of capacity mid-run; not saving a degraded replay.")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{slug}.json"
    doc = {
        "slug": slug,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "question": question,
        "depth": depth,
        "events": events,
    }
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug")
    parser.add_argument("question")
    parser.add_argument("--depth", default="quick", choices=["quick", "standard", "deep"])
    parser.add_argument("--budget", type=float, default=0.30)
    parser.add_argument("--loops", type=int, default=2)
    parser.add_argument("--allow-degraded", action="store_true")
    args = parser.parse_args()
    out = asyncio.run(
        record(args.slug, args.question, args.depth, args.budget, args.loops, args.allow_degraded)
    )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
