"""Measure what every rule does on the 35 official DEXPI 1.3.1 examples (FR-RUL-010, FR-RUL-011).

Runs the whole pipeline (read, build, every catalogue rule including the rules that are disabled by
default, default parameters, timestamps on) over `tests/fixtures/public/dexpi-1.3/` and prints the
baseline as sorted, deterministic JSON without a timestamp: per rule the number of findings, the
number of files with a finding, the split by severity, the split by whether the finding carries
a known deviation (`evidence.knownDeviation`) and the number of findings per official example
(`byFile`, only the examples with a finding; run-scoped findings are counted under `run:`).

Usage:
    python scripts/baseline_official_examples.py            # print the JSON
    python scripts/baseline_official_examples.py --write    # write the baseline file

The baseline needs the Proteus XSD cache (`make xsd`): without it DEXPI-CONF-001 cannot run.
A change of the baseline must be reviewed (FR-RUL-011) before it is committed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3"
BASELINE = ROOT / "tests" / "rules" / "baseline" / "official_examples.json"
XSD_CACHE = ROOT / ".cache" / "proteus-xsd"

SEVERITIES = ("critical", "important", "minor")
RUN_KEY = "run:"  # the key of findings that belong to the run and not to one file


def run_examples() -> Any:
    """Run the whole pipeline with every rule on the 35 examples; returns the `AnalysisResult`."""
    from dexpi_kg.api import analyse
    from dexpi_kg.config import Configuration, RulesConfig, XsdConfig

    configuration = Configuration(
        rules=RulesConfig(pack="full"),
        xsd=XsdConfig(directory=XSD_CACHE),
    )
    return analyse(EXAMPLES, configuration, environ={})


def measure(result: Any = None) -> dict[str, Any]:
    """The baseline as a JSON-ready dictionary, keys in a fixed order."""
    from dexpi_kg.config import catalogue_rules

    if result is None:
        result = run_examples()
    rules = {str(rule["id"]): rule for rule in catalogue_rules()}
    counts: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "findings": 0,
            "files": set(),
            "byFile": defaultdict(int),
            "bySeverity": dict.fromkeys(SEVERITIES, 0),
            "withKnownDeviation": 0,
            "withoutKnownDeviation": 0,
        }
    )
    for finding in result.findings:
        entry = counts[finding.rule_id]
        entry["findings"] += 1
        entry["files"].add(finding.location.file)
        entry["byFile"][finding.location.file or RUN_KEY] += 1
        entry["bySeverity"][finding.severity] += 1
        key = (
            "withKnownDeviation"
            if "knownDeviation" in finding.evidence
            else "withoutKnownDeviation"
        )
        entry[key] += 1
    per_rule: dict[str, Any] = {}
    for rule_id in sorted(set(rules) | set(counts)):
        found = counts.get(rule_id)
        rule = rules.get(rule_id)
        row: dict[str, Any] = {
            "enabledByDefault": bool(rule["enabled_by_default"]) if rule else None,
            "kind": rule["kind"] if rule else None,
            "findings": found["findings"] if found else 0,
            "files": len(found["files"]) if found else 0,
            "bySeverity": found["bySeverity"] if found else dict.fromkeys(SEVERITIES, 0),
            "byFile": dict(sorted(found["byFile"].items())) if found else {},
            "withKnownDeviation": found["withKnownDeviation"] if found else 0,
            "withoutKnownDeviation": found["withoutKnownDeviation"] if found else 0,
        }
        per_rule[rule_id] = row
    unlisted = sorted(
        (
            {
                "rule": f.rule_id,
                "file": f.location.file,
                "xpath": f.location.xpath or "",
                "elementId": f.location.element_id or "",
                "message": f.message,
            }
            for f in result.findings
            if f.kind == "standard" and "knownDeviation" not in f.evidence
        ),
        key=lambda row: (row["rule"], row["file"], row["xpath"], row["message"]),
    )
    return {
        "description": (
            "Findings of every rule (pack full, default parameters, timestamps on) on the 35 "
            "official DEXPI 1.3.1 examples. Regenerate with `make baseline`; review any change "
            "(FR-RUL-011)."
        ),
        "files": len(result.files),
        "rules": per_rule,
        "standardFindingsWithoutKnownDeviation": unlisted,
    }


def render(baseline: dict[str, Any]) -> str:
    return json.dumps(baseline, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help=f"write {BASELINE.relative_to(ROOT)}")
    args = parser.parse_args(argv)
    if not any(XSD_CACHE.rglob("*.xsd")):
        print("the Proteus XSD cache is missing: run `make xsd` first", file=sys.stderr)
        return 2
    text = render(measure())
    if args.write:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(text, encoding="utf-8")
        print(f"wrote {BASELINE.relative_to(ROOT)}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
