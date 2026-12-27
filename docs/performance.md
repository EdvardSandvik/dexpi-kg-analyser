# Benchmark and property tests

`make bench` writes synthetic plants of 50 000 and 100 000 plant items into `.cache/bench/` (git-ignored),
runs the whole pipeline on each and prints the wall time and peak memory per stage, with the rule stage as
its own stage and the ten slowest rules listed. It exits with a non-zero code when 50 000 items take more
than 120 seconds or 4 GB, or when the time for 100 000 items is more than 2.5 times that for 50 000
(requirements NFR-PERF-001 and NFR-PERF-002). It takes about six minutes and is not part of `make check`.
The generator is `scripts/gen_bench_plant.py`: the same item count and seed give a byte-identical file. On
Windows the peak memory is reported as not available and the memory limit is not asserted.

The last recorded run (handoff 090, 2026-10-19, all outputs including the drawing and XML pages): 50 000
items in 92.7 seconds with a peak of 2.71 GB; 100 000 items in 185.5 seconds with a peak of 4.63 GB; ratio
2.00. All thresholds passed, but 50 000 items use about three quarters of the time limit.

`make check` also runs Hypothesis property tests of the knowledge graph builder
(`tests/kg/test_kg_properties.py`, 40 generated plants per property): determinism, no dangling edges,
every node typed, full provenance and an origin on every edge.
