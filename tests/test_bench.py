"""The benchmark generator and the benchmark script (NFR-PERF-001 to NFR-PERF-003).

The 50 000 and 100 000 item benchmark itself is `make bench` and is not part of `make check`; these
tests run the same code on small files.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
import tempfile
from pathlib import Path
from types import ModuleType

import pytest

from dexpi_kg.readers import coverage_of, default_context, read_file

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
XSD_CACHE = Path(__file__).resolve().parents[1] / ".cache" / "proteus-xsd"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gen = _load("gen_bench_plant")
bench = _load("bench")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_same_count_and_seed_give_the_same_file_hash(tmp_path: Path) -> None:
    """NFR-PERF-003."""
    first = gen.write_plant(tmp_path / "a" / "plant.xml", 500, seed=7)
    second = gen.write_plant(tmp_path / "b" / "other-name.xml", 500, seed=7)
    assert sha(first) == sha(second)
    assert sha(gen.write_plant(tmp_path / "c.xml", 500, seed=8)) != sha(first)
    assert sha(gen.write_plant(tmp_path / "d.xml", 501, seed=7)) != sha(first)


@pytest.mark.parametrize("elements", [1, 21, 22, 23, 500])
def test_the_file_has_exactly_the_requested_number_of_plant_items(
    tmp_path: Path, elements: int
) -> None:
    path = gen.write_plant(tmp_path / "plant.xml", elements)
    assert path.read_text(encoding="utf-8").count(" ComponentClass=") == elements


def test_a_generated_file_reads_without_problems(tmp_path: Path) -> None:
    path = gen.write_plant(tmp_path / "plant.xml", 400, seed=3)
    result = read_file(path, default_context(path))
    assert result.status == "ok"
    assert result.findings == ()
    assert result.xsd.violations == ()
    if any(XSD_CACHE.rglob("*.xsd")):
        assert result.xsd.status == "validated"
    coverage = coverage_of(result)
    assert coverage is not None
    assert coverage.unmapped == {}


def test_the_generator_refuses_a_zero_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert gen.main([str(tmp_path / "x.xml"), "--elements", "0"]) == 2
    assert "at least 1" in capsys.readouterr().err
    assert not (tmp_path / "x.xml").exists()
    assert gen.main([str(tmp_path / "x.xml"), "--elements", "30"]) == 0
    assert (tmp_path / "x.xml").is_file()


def test_the_benchmark_runs_on_small_files_and_prints_every_stage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bench.main(["--sizes", "100", "200", "--directory", str(tmp_path), "--no-subprocess"])
    out = capsys.readouterr().out
    assert code in (0, 1)  # on a tiny file only the ratio may fail
    for stage in bench.STAGES:
        assert stage in out
    assert "Reference machine:" in out
    assert "Ratio 200 / 100" in out


def test_the_benchmark_worker_round_trips_through_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = gen.write_plant(tmp_path / "plant.xml", 100)
    assert bench.main(["--worker", str(path), "100"]) == 0
    result = bench.size_from_json(capsys.readouterr().out.strip())
    assert result.elements == 100
    assert result.reader_status == "ok"
    assert [s.name for s in result.stages] == list(bench.STAGES)
    assert result.nodes > 100


def _result(elements: int, seconds: float, peak: int | None, status: str = "ok") -> object:
    return bench.SizeResult(
        elements=elements,
        file_bytes=1,
        reader_status=status,
        xsd_status="validated",
        nodes=1,
        edges=1,
        stages=[bench.StageResult("read", seconds, peak)],
    )


def test_the_thresholds_are_asserted() -> None:
    gb = 1024**3
    good = [_result(50_000, 100.0, 3 * gb), _result(100_000, 240.0, 3 * gb)]
    assert bench.check_thresholds(good, reference=50_000) == []
    slow = [_result(50_000, 121.0, gb), _result(100_000, 200.0, gb)]
    assert "NFR-PERF-001" in bench.check_thresholds(slow, reference=50_000)[0]
    big = [_result(50_000, 10.0, 5 * gb)]
    assert "peak memory" in bench.check_thresholds(big, reference=50_000)[0]
    steep = [_result(50_000, 10.0, gb), _result(100_000, 26.0, gb)]
    assert "NFR-PERF-002" in bench.check_thresholds(steep, reference=50_000)[0]
    unread = [_result(50_000, 10.0, None, status="failed")]
    assert "reader status" in bench.check_thresholds(unread, reference=50_000)[0]
    assert "FAILED" in bench.format_report(steep, ["x"], "machine")


def test_the_rule_stage_is_timed_per_rule(tmp_path: Path) -> None:
    path = gen.write_plant(tmp_path / "plant.xml", 100, 1)
    with tempfile.TemporaryDirectory() as out:
        size = bench.run_pipeline(path, Path(out), 100)
    stages = {stage.name: stage for stage in size.stages}
    assert list(stages) == list(bench.STAGES)
    assert stages["rules"].seconds > 0
    assert "KG-STRUCT-009" in size.rule_seconds
    assert all(seconds >= 0 for seconds in size.rule_seconds.values())
    assert sum(size.rule_seconds.values()) <= stages["rules"].seconds + 1e-6
    text = bench.format_report([size], [], "machine")
    assert "rules " in text
    assert "rule KG-STRUCT-009" in text or len(size.rule_seconds) > 10


def test_peak_memory_is_a_positive_number_where_available() -> None:
    peak = bench.peak_resident_bytes()
    assert peak is None or peak > 1_000_000
