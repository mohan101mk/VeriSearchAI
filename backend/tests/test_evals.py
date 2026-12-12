"""The faithfulness benchmark harness (evals/): planting, judging, and a mock end-to-end run."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.outcome import Source, load_dataset  # noqa: E402
from evals.probe import mutate_number, plant_errors  # noqa: E402
from evals.run_benchmark import main  # noqa: E402

NORWAY = "Norway's heat pump sales rose 12% in 2023, driven by electricity price support."
JAPAN = "Japan installed 1.2 million residential heat pumps in 2022, a national record."
CHILE = "Chile's copper output fell in 2024 as ore grades declined at older mines."


def test_dataset_has_twenty_queries_across_categories_and_a_smoke_set() -> None:
    queries = load_dataset()
    assert len(queries) == 20
    assert len({q.id for q in queries}) == 20
    assert {q.category for q in queries} == {"multi_hop", "temporal", "conflicting"}
    smoke = [q for q in queries if q.smoke]
    assert len(smoke) == 5
    assert {q.category for q in smoke} == {"multi_hop", "temporal", "conflicting"}


def test_mutated_number_is_absent_from_the_source_and_years_are_left_alone() -> None:
    result = mutate_number("Norway's heat pump sales rose 12% in 2023 [S1].", [NORWAY])
    assert result is not None
    planted, detail = result
    assert detail.startswith("12 → ")
    new = detail.split(" → ")[1]
    assert new not in NORWAY and f"{new}% in 2023" in planted
    assert mutate_number("Sales peaked in 2023 [S1].", [NORWAY]) is None


def test_planting_swaps_in_a_decoy_that_does_not_state_the_sentence() -> None:
    markdown = (
        "# Heat pumps\n\n"
        "Norway's heat pump sales rose 12% in 2023 [S1]. "
        "Japan installed 1.2 million residential heat pumps in 2022 [S2].\n"
    )
    sources = [
        Source(source_id="S1", title="a", url="https://a.example", text=NORWAY),
        Source(source_id="S2", title="b", url="https://b.example", text=JAPAN),
        Source(source_id="S3", title="c", url="https://c.example", text=CHILE),
    ]
    planted, specs = plant_errors(markdown, sources, seed="t", per_kind=1)
    assert {s.kind for s in specs} == {"misattribution", "fabricated_number"}
    swap = next(s for s in specs if s.kind == "misattribution")
    assert swap.planted in planted and swap.original not in planted
    assert "[S3]" in swap.planted  # the copper source states nothing about heat pumps
    assert planted.startswith("# Heat pumps")


async def test_mock_benchmark_runs_all_three_configs_and_probes_the_auditor(
    tmp_path: Path,
) -> None:
    summary = await main(["--mock", "--limit", "2", "--out", str(tmp_path)])
    configs = summary["configs"]
    assert set(configs) == {"baseline", "no_auditor", "audited"}
    for entry in configs.values():
        assert entry["complete"] == 2
        assert 0.0 <= entry["faithfulness"] <= 1.0
        assert 0.0 <= entry["citation_precision"] <= 1.0
    audited = configs["audited"]
    assert audited["planted"] > 0 and audited["catch_rate"] > 0.5
    assert configs["baseline"]["catch_rate"] == 0.0
    assert (tmp_path / "benchmark_summary.json").exists()
    assert "| VeriSearch, audited |" in (tmp_path / "benchmark_table.md").read_text()
    assert len(list((tmp_path / "runs").rglob("*.json"))) == 6


async def test_resume_rescores_a_finished_run_without_rerunning_it(tmp_path: Path) -> None:
    from evals.outcome import RunOutcome

    await main(["--mock", "--ids", "q01", "--configs", "audited", "--out", str(tmp_path)])
    path = tmp_path / "runs" / "audited" / "q01.json"
    saved = RunOutcome.model_validate_json(path.read_text())
    assert saved.judgement is not None
    saved.judgement.error = "judge unavailable: quota"
    saved.probe = None
    saved.latency_s = 123.0  # a re-run would overwrite this
    path.write_text(saved.model_dump_json())

    summary = await main(
        ["--mock", "--ids", "q01", "--configs", "audited", "--out", str(tmp_path), "--resume"]
    )
    rescored = RunOutcome.model_validate_json(path.read_text())
    assert rescored.latency_s == 123.0
    assert rescored.judgement is not None and rescored.judgement.error is None
    assert rescored.probe is not None and rescored.probe.plants
    assert summary["configs"]["audited"]["complete"] == 1
