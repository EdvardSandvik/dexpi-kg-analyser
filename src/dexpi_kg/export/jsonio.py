"""The canonical JSON writer (decision record 0009, section 1, rule 2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dexpi_kg.export.safe_write import safe_write_text


def canonical_json(data: Any) -> str:
    """Deterministic JSON text: sorted keys, two-space indent, UTF-8 characters, final newline."""
    return (
        json.dumps(
            data,
            sort_keys=True,
            indent=2,
            ensure_ascii=False,
            separators=(",", ": "),
            allow_nan=False,
        )
        + "\n"
    )


def write_json(out_dir: Path, relative_name: str, data: Any) -> Path:
    """Write ``data`` as canonical JSON below ``out_dir`` through the safe writer."""
    return safe_write_text(out_dir, relative_name, canonical_json(data))
