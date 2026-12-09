"""Summarise recorded replays into frontend/src/data/replays/manifest.json.

The UI lists replays (with their real audit numbers) from this small manifest
and only loads a replay's full event log when the visitor opens it.
"""

from __future__ import annotations

import json
from pathlib import Path

REPLAY_DIR = Path(__file__).resolve().parents[2] / "frontend" / "src" / "data" / "replays"
ORDER = ["glp1-long-term", "sodium-ion-grid", "four-day-week"]


def summarise(path: Path) -> dict[str, object]:
    doc = json.loads(path.read_text())
    final = next(e for e in reversed(doc["events"]) if e["type"] == "final_report")
    report = final["report"]
    metrics = report["metrics"]
    return {
        "slug": doc["slug"],
        "question": doc["question"],
        "depth": doc["depth"],
        "recorded_at": doc["recorded_at"],
        "title": report["title"],
        "claims": metrics["total_claims"],
        "verified": metrics["verified"],
        "flagged": metrics["needs_check"] + metrics["conflicting"],
        "revised": metrics["revised_claims"],
        "audit_loops": metrics["audit_loops"],
        "sources": metrics["sources_found"],
        "spent_usd": metrics["spent_usd"],
        "elapsed_s": metrics["elapsed_s"],
        "events": len(doc["events"]),
    }


def main() -> None:
    files = {p.stem: p for p in REPLAY_DIR.glob("*.json") if p.name != "manifest.json"}
    slugs = [s for s in ORDER if s in files] + sorted(s for s in files if s not in ORDER)
    manifest = [summarise(files[s]) for s in slugs]
    out = REPLAY_DIR / "manifest.json"
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {out} ({len(manifest)} replays)")


if __name__ == "__main__":
    main()
