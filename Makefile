VENV := .venv/bin

.PHONY: viz-vendor xsd-present sync lint format typecheck test check xsd rules-docs rules-docs-check bench baseline

sync:
	uv sync

lint:
	$(VENV)/ruff check .
	$(VENV)/ruff format --check .

format:
	$(VENV)/ruff format .
	$(VENV)/ruff check --fix .

typecheck:
	$(VENV)/mypy

test:
	$(VENV)/pytest -rs

# `make check` fails when the Proteus XML schema cache is missing (run `make xsd` first), because
# the tests that need it would otherwise skip and the check would pass without them. To check
# without the cache on purpose, run `make check ALLOW_MISSING_XSD=1` (the skips then stay visible
# in the pytest summary).
check: xsd-present lint typecheck test

xsd-present:
	@if [ -z "$(ALLOW_MISSING_XSD)" ] && [ -z "$$(find .cache/proteus-xsd -name '*.xsd' 2>/dev/null | head -1)" ]; then \
		echo "The Proteus XML schema cache .cache/proteus-xsd/ is missing: run 'make xsd' first,"; \
		echo "or run 'make check ALLOW_MISSING_XSD=1' to accept skipped tests."; exit 1; fi

# Fetch the Proteus XML schemas into .cache/proteus-xsd/ (git-ignored) and verify them against
# scripts/proteus_xsd.lock.json. Pass ARGS="--dir DIR" to use another cache directory.
xsd:
	$(VENV)/python scripts/fetch_proteus_xsd.py $(ARGS)

# Performance benchmark (NFR-PERF-001 to NFR-PERF-003): generates synthetic plants of 50 000 and
# 100 000 plant items into .cache/bench/ (git-ignored), runs the whole pipeline on each and prints
# wall time and peak memory per stage. Exits non-zero when a threshold fails. Not part of `make check`.
bench:
	$(VENV)/python scripts/bench.py $(ARGS)

# Regenerate docs/rules/ from rules/catalogue.yaml (FR-RUL-005); rules-docs-check fails on drift.
rules-docs:
	$(VENV)/python scripts/gen_rule_docs.py

rules-docs-check:
	$(VENV)/python scripts/gen_rule_docs.py --check

# Regenerate tests/rules/baseline/official_examples.json (FR-RUL-011): what every rule does on the 35
# official examples. Needs the XSD cache (make xsd). A change of the file must be reviewed before it
# is committed, and the official_examples entries of rules/catalogue.yaml must be updated with it.
baseline:
	$(VENV)/python scripts/baseline_official_examples.py --write

# Fetch the vendored JavaScript of the graph viewer (Cytoscape.js, the dagre layout extension and the
# licence text of dagre) from the npm registry into src/dexpi_kg/viz/vendor/ and verify it against
# scripts/viz_vendor.lock.json (decision record 0010). A maintainer step; analysis never needs it.
viz-vendor:
	$(VENV)/python scripts/fetch_viz_vendor.py $(ARGS)
