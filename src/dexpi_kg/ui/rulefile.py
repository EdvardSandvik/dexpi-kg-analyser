"""The user's rule file in the local user interface (decision record 0015, decision 6).

The working folder holds one rule file at a time, ``rules/active.json`` with its name and its text.
A run gets its own copy, so that an old run still shows the rules it used.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.ownrules import OwnRulesError, parse_own_rules
from dexpi_kg.ownrules.names import names
from dexpi_kg.ui.runs import UploadError

__all__ = ["RuleFileStore", "StoredRuleFile", "names_json", "safe_rule_file_name"]

_FOLDER = "rules"
_ACTIVE = "active.json"
_UNSAFE_NAME_CHARACTERS = re.compile(r"[^A-Za-z0-9._ ()+-]")


def safe_rule_file_name(name: str) -> str:
    """The name a rule file is kept under: the last step only, unusual characters replaced."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    cleaned = _UNSAFE_NAME_CHARACTERS.sub("_", base)
    if (
        not cleaned.lower().endswith((".yaml", ".yml"))
        or cleaned.startswith(".")
        or len(cleaned) > 200
    ):
        raise UploadError(f"not a rule file name ending in .yaml or .yml: {name!r}")
    return cleaned


@dataclass(frozen=True, slots=True)
class StoredRuleFile:
    """The active rule file: its name and its text."""

    name: str
    text: str

    def to_json(self) -> dict[str, Any]:
        """The file and what it holds; ``problems`` lists its mistakes, normally none."""
        result: dict[str, Any] = {"file": self.name, "text": self.text, "problems": []}
        try:
            own = parse_own_rules(self.text.encode("utf-8"), self.name)
        except OwnRulesError as error:  # valid when stored, but written for another version
            result["problems"] = list(error.problems)
            return result
        result["name"] = own.name
        result["rules"] = [
            {"id": r.id, "title": r.title, "severity": r.severity, "enabled": r.enabled}
            for r in own.rules
        ]
        result["builtIn"] = {
            rule_id: {
                key: value
                for key, value in (("enabled", change.enabled), ("severity", change.severity))
                if value is not None
            }
            for rule_id, change in own.built_in.items()
        }
        return result


class RuleFileStore:
    """Keeps the active rule file of one working folder."""

    def __init__(self, work_dir: Path) -> None:
        self._folder = work_dir / _FOLDER
        self._lock = threading.Lock()

    def read(self) -> StoredRuleFile | None:
        """The active rule file, or ``None``."""
        path = self._folder / _ACTIVE
        if path.is_symlink():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return StoredRuleFile(name=safe_rule_file_name(data["name"]), text=str(data["text"]))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def save(self, name: str, raw: bytes) -> StoredRuleFile:
        """Check and keep a rule file; one with mistakes raises and the earlier file stays."""
        cleaned = safe_rule_file_name(name)
        parse_own_rules(raw, cleaned)
        stored = StoredRuleFile(name=cleaned, text=raw.decode("utf-8-sig"))
        text = json.dumps({"name": stored.name, "text": stored.text}, ensure_ascii=False) + "\n"
        with self._lock:
            self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            safe_write_text(self._folder, _ACTIVE, text)
        return stored

    def delete(self) -> None:
        """Forget the active rule file; the runs keep their copies."""
        with self._lock:
            (self._folder / _ACTIVE).unlink(missing_ok=True)


def names_json() -> dict[str, dict[str, str]]:
    """The names a rule may use, with a short text for each class and link."""
    known = names()
    return {
        "classes": dict(known.classes),
        "properties": dict.fromkeys(known.properties, ""),
        "links": dict(known.links),
    }
