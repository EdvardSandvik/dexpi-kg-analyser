"""Performance benchmark of the whole pipeline (NFR-PERF-001, NFR-PERF-002; run by `make bench`).

It generates synthetic plants of 50 000 and 100 000 plant items (`scripts/gen_bench_plant.py`) into
a git-ignored folder, runs the pipeline on each in a fresh process (so that the peak memory of one
size does not hide in the other), and prints the wall time and the peak resident memory after each
stage, and in total. The stages are: read (parse, schema validation, mapping), build (knowledge
graph), analysis rest (file records and the findings report object), rules (the rule engine, timed
per rule, decision record 0011 section 8) and export (findings report files and the three graph
formats).

The benchmark exits with 1 when a threshold fails:
- NFR-PERF-001: at most 120 s wall time and at most 4 GB peak resident memory for 50 000 items;
- NFR-PERF-002: the wall time for 100 000 items is at most 2.5 times that for 50 000 items.

Peak memory comes from `resource.getrusage` (standard library); the peak never goes down, so the
figure printed after a stage is the peak up to the end of that stage. On Windows the `resource`
module does not exist: memory is then reported as not available and the memory threshold is not
asserted.

Usage:
    python scripts/bench.py [--sizes 50000 100000] [--directory .cache/bench] [--no-subprocess]
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import platform
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    import resource
except ImportError:  # Windows: no peak memory without a further dependency
    resource = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gen_bench_plant import write_plant  # noqa: E402

DEFAULT_SIZES = (50_000, 100_000)
DEFAULT_DIRECTORY = ROOT / ".cache" / "bench"
SEED = 1
MAX_SECONDS = 120.0  # NFR-PERF-001
MAX_BYTES = 4 * 1024**3  # NFR-PERF-001
MAX_RATIO = 2.5  # NFR-PERF-002
STAGES = ("read", "build", "analysis rest", "rules", "export")


@dataclass(slots=True)
class StageResult:
    """Wall time of one stage and the peak resident memory up to its end (``None``: unknown)."""

    name: str
    seconds: float
    peak_bytes: int | None


@dataclass(slots=True)
class SizeResult:
    """The outcome of the pipeline on one generated file."""

    elements: int
    file_bytes: int
    reader_status: str
    xsd_status: str
    nodes: int
    edges: int
    stages: list[StageResult] = field(default_factory=list)
    rule_seconds: dict[str, float] = field(default_factory=dict)
    rdf_view_seconds: float = 0.0
    graph_page_seconds: float = 0.0  # writing graph.html (inside the export stage)
    graph_page_bytes: int = 0

    @property
    def seconds(self) -> float:
        return sum(stage.seconds for stage in self.stages)

    @property
    def peak_bytes(self) -> int | None:
        peaks = [s.peak_bytes for s in self.stages if s.peak_bytes is not None]
        return max(peaks) if peaks else None


def peak_resident_bytes() -> int | None:
    """The peak resident memory of this process in bytes, or ``None`` where it is not available.

    ``ru_maxrss`` is in bytes on macOS and in kilobytes on Linux and the other Unix systems.
    """
    if resource is None:
        return None
    peak = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return peak if sys.platform == "darwin" else peak * 1024


def run_pipeline(path: Path, out_dir: Path, elements: int) -> SizeResult:
    """Run read, build, report and export on one file and time every stage.

    The reader and the builder are timed through wrappers on ``dexpi_kg.api``, so that the run is
    the library's own ``analyse`` and ``write_outputs`` and not a copy of them.
    """
    from dexpi_kg.config import Configuration

    api: Any = importlib.import_module("dexpi_kg.api")  # patched below, so typed loosely
    spent = {"read": 0.0, "build": 0.0, "rules": 0.0}
    rule_seconds: dict[str, float] = {}
    peak_after: dict[str, int | None] = {}
    original_read, original_build = api.read_file, api.build_from_read_result
    original_engine = api.run_rule_engine

    def timed(stage: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            started = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                spent[stage] += time.perf_counter() - started
                peak_after[stage] = peak_resident_bytes()

        return wrapper

    def engine_with_timings(*args: Any, **kwargs: Any) -> Any:
        return timed("rules", original_engine)(*args, timings=rule_seconds, **kwargs)

    api.read_file = timed("read", original_read)
    api.run_rule_engine = engine_with_timings
    api.build_from_read_result = timed("build", original_build)
    try:
        started = time.perf_counter()
        result = api.analyse(path, Configuration())
        analyse_seconds = time.perf_counter() - started
        peak_after["analysis rest"] = peak_resident_bytes()
    finally:
        api.read_file, api.build_from_read_result = original_read, original_build
        api.run_rule_engine = original_engine
    file_analysis = result.files[0]
    graph = file_analysis.graph
    size = SizeResult(
        elements=elements,
        file_bytes=path.stat().st_size,
        reader_status=file_analysis.read.status,
        xsd_status=file_analysis.read.xsd.status,
        nodes=graph.number_of_nodes() if graph is not None else 0,
        edges=graph.number_of_edges() if graph is not None else 0,
    )
    size.stages.append(StageResult("read", spent["read"], peak_after.get("read")))
    size.stages.append(StageResult("build", spent["build"], peak_after.get("build")))
    rest = analyse_seconds - spent["read"] - spent["build"] - spent["rules"]
    size.stages.append(StageResult("analysis rest", rest, peak_after["analysis rest"]))
    size.stages.append(StageResult("rules", spent["rules"], peak_after.get("rules")))
    size.rule_seconds = dict(rule_seconds)
    size.rdf_view_seconds = result.rdf_views.seconds

    original_page = api.write_graph_page
    page_seconds = [0.0]

    def timed_page(*args: Any, **kwargs: Any) -> Any:
        begun = time.perf_counter()
        try:
            return original_page(*args, **kwargs)
        finally:
            page_seconds[0] += time.perf_counter() - begun

    api.write_graph_page = timed_page
    started = time.perf_counter()
    try:
        api.write_outputs(result, out_dir)
    finally:
        api.write_graph_page = original_page
    size.graph_page_seconds = page_seconds[0]
    page = out_dir / "graph.html"
    size.graph_page_bytes = page.stat().st_size if page.is_file() else 0
    size.stages.append(StageResult("export", time.perf_counter() - started, peak_resident_bytes()))
    return size


def worker(path: Path, elements: int) -> int:
    """Run the pipeline in this process and print the result as one JSON line."""
    with tempfile.TemporaryDirectory(prefix="dexpi-bench-") as out:
        size = run_pipeline(path, Path(out), elements)
    print(json.dumps(asdict(size)))
    return 0


def run_in_fresh_process(path: Path, elements: int) -> SizeResult:
    completed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--worker", str(path), str(elements)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"benchmark worker failed:\n{completed.stderr.strip()}")
    return size_from_json(completed.stdout.strip().splitlines()[-1])


def size_from_json(line: str) -> SizeResult:
    data = json.loads(line)
    stages = [StageResult(**stage) for stage in data.pop("stages")]
    return SizeResult(**data, stages=stages)


def check_thresholds(results: Sequence[SizeResult], *, reference: int) -> list[str]:
    """The failed thresholds as sentences; an empty list means that all pass.

    ``reference`` is the element count that NFR-PERF-001 applies to (50 000). The ratio of
    NFR-PERF-002 is taken between the largest size and ``reference``, when both were run.
    """
    failures: list[str] = []
    by_size = {r.elements: r for r in results}
    for result in results:
        if result.reader_status != "ok":
            failures.append(f"{result.elements} items: reader status {result.reader_status!r}")
    base = by_size.get(reference)
    if base is not None:
        if base.seconds > MAX_SECONDS:
            failures.append(
                f"NFR-PERF-001: {base.seconds:.1f} s for {reference} items "
                f"(limit {MAX_SECONDS:.0f} s)"
            )
        if base.peak_bytes is not None and base.peak_bytes > MAX_BYTES:
            failures.append(
                f"NFR-PERF-001: peak memory {base.peak_bytes / 1024**3:.2f} GB "
                f"(limit {MAX_BYTES / 1024**3:.0f} GB)"
            )
        largest = max(by_size)
        if largest > reference:
            ratio = by_size[largest].seconds / base.seconds
            if ratio > MAX_RATIO:
                failures.append(
                    f"NFR-PERF-002: ratio {ratio:.2f} for {largest} to {reference} items "
                    f"(limit {MAX_RATIO})"
                )
    return failures


def machine_description() -> str:
    """Processor, memory, operating system and Python version of this machine."""
    memory = "memory unknown"
    try:
        if sys.platform == "darwin":
            out = subprocess.run(
                ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, check=True
            ).stdout
            memory = f"{int(out) / 1024**3:.0f} GB memory"
        elif sys.platform.startswith("linux"):
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    memory = f"{int(line.split()[1]) / 1024**2:.0f} GB memory"
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    processor = platform.processor() or platform.machine()
    if sys.platform == "darwin":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            processor = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
    return (
        f"{processor}; {memory}; {platform.system()} {platform.release()}; "
        f"Python {platform.python_version()}"
    )


def _gigabytes(value: int | None) -> str:
    return "n/a" if value is None else f"{value / 1024**3:.2f} GB"


def format_report(results: Sequence[SizeResult], failures: Sequence[str], machine: str) -> str:
    """The text the benchmark prints."""
    lines = [f"Reference machine: {machine}", ""]
    for result in results:
        lines.append(
            f"{result.elements} plant items: {result.file_bytes / 1024**2:.1f} MB file, reader "
            f"{result.reader_status}, schema {result.xsd_status}, {result.nodes} nodes, "
            f"{result.edges} edges"
        )
        for stage in result.stages:
            lines.append(
                f"  {stage.name:<14} {stage.seconds:8.2f} s   peak memory "
                f"{_gigabytes(stage.peak_bytes)}"
            )
        lines.append(
            f"  {'total':<14} {result.seconds:8.2f} s   peak memory {_gigabytes(result.peak_bytes)}"
        )
        slowest = sorted(result.rule_seconds.items(), key=lambda item: -item[1])[:10]
        lines.extend(f"    rule {rule}: {seconds:.3f} s" for rule, seconds in slowest)
        lines.append(
            f"    graph.html (filtered above the node limit): {result.graph_page_seconds:.2f} s, "
            f"{result.graph_page_bytes / 1024**2:.2f} MB (inside the export stage)"
        )
        lines.append(
            f"    shared RDF view build: {result.rdf_view_seconds:.3f} s "
            "(counted in the first rule that asks for it; the Turtle export reuses it)"
        )
        lines.append("")
    by_size = {r.elements: r for r in results}
    if len(by_size) > 1:
        small, large = min(by_size), max(by_size)
        lines.append(
            f"Ratio {large} / {small}: {by_size[large].seconds / by_size[small].seconds:.2f} "
            f"(limit {MAX_RATIO})"
        )
    lines.append("FAILED: " + "; ".join(failures) if failures else "All thresholds passed.")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--sizes", type=int, nargs="+", default=list(DEFAULT_SIZES))
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument(
        "--no-subprocess", action="store_true", help="run every size in this process (for tests)"
    )
    parser.add_argument("--worker", nargs=2, metavar=("FILE", "ELEMENTS"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker:
        return worker(Path(args.worker[0]), int(args.worker[1]))
    results: list[SizeResult] = []
    for elements in args.sizes:
        path = write_plant(args.directory / f"bench-{elements}-seed{SEED}.xml", elements, SEED)
        if args.no_subprocess:
            with tempfile.TemporaryDirectory(prefix="dexpi-bench-") as out:
                results.append(run_pipeline(path, Path(out), elements))
        else:
            results.append(run_in_fresh_process(path, elements))
    failures = check_thresholds(results, reference=min(args.sizes, key=lambda s: abs(s - 50_000)))
    print(format_report(results, failures, machine_description()))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
