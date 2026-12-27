"""The runs of the local user interface: one folder per analysis in the working folder.

A run lives in ``<working folder>/runs/<date>-<time>-<8 hexadecimal digits>/`` (architecture
decision record 0012, decision 10)::

    input/      the uploaded DEXPI files, under cleaned names
    out/        the outputs of the analyse command (decision record 0009 and ``api.write_outputs``)
    rules/      the user's own rule file, when the run used one (decision record 0015)
    run.json    files, rule pack, start and end time, analyser version, exit status, counts

The analysis runs the ``analyse`` command itself (:func:`dexpi_kg.cli.main`), so a run gives the
same files, messages and exit status as ``dexpi-kg analyse <run>/input --out <run>/out --rules
<pack>`` on the command line. One analysis runs at a time, in a worker thread.
"""

from __future__ import annotations

import io
import json
import re
import secrets
import shutil
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dexpi_kg import __version__
from dexpi_kg.config import PACKS
from dexpi_kg.export.safe_write import safe_write_text

__all__ = [
    "MAX_FILES_PER_RUN",
    "RUN_FILE",
    "Analyst",
    "BusyError",
    "RunNotFoundError",
    "RunStore",
    "UploadError",
    "output_pages",
    "safe_upload_name",
]

RUN_FILE = "run.json"
MAX_FILES_PER_RUN = 100
_RUN_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}$")
_UNSAFE_NAME_CHARACTERS = re.compile(r"[^A-Za-z0-9._ ()+-]")
_ACTIVE = ("uploading", "running")
#: The pages listed first on the run page, in this order; any other ``.html`` page follows. The
#: side-by-side view comes before the drawing and the graph alone, since it shows both; the XML
#: source page comes last.
_PAGE_ORDER = ("report.html", "view.html", "drawing.html", "graph.html", "source.html")


class UploadError(ValueError):
    """The upload cannot be accepted: a bad name, a bad size or too many files."""


class RunNotFoundError(LookupError):
    """No run of that name exists in the working folder."""


class BusyError(RuntimeError):
    """Another analysis is running, or the run is still in use."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def safe_upload_name(name: str) -> str:
    """The file name an upload is stored under: the last step only, with unusual characters
    replaced by ``_``. Raises :class:`UploadError` for a name that is not a ``.xml`` file.
    """
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    cleaned = _UNSAFE_NAME_CHARACTERS.sub("_", base)
    if (
        not cleaned.lower().endswith(".xml")
        or len(cleaned) <= len(".xml")
        or cleaned.startswith(".")
        or len(cleaned) > 200
    ):
        raise UploadError(f"not a DEXPI file name ending in .xml: {name!r}")
    return cleaned


def _unique_names(names: Iterable[str]) -> list[str]:
    """Clean every name and make them distinct without regard to letter case."""
    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        cleaned = safe_upload_name(name)
        stem, suffix = cleaned[: -len(".xml")], cleaned[-len(".xml") :]
        candidate, number = cleaned, 1
        while candidate.lower() in seen:
            number += 1
            candidate = f"{stem}-{number}{suffix}"
        seen.add(candidate.lower())
        result.append(candidate)
    return result


def output_pages(out_dir: Path) -> list[str]:
    """The ``.html`` pages below ``out_dir`` as relative paths: known pages first, then the rest.

    The run page links to whatever pages the output folder holds, so pages that later briefs add
    (``drawing.html``, ``view.html``, ``source.html``) appear without a change to the server.
    Hidden names and symbolic links are skipped.
    """
    if not out_dir.is_dir() or out_dir.is_symlink():
        return []
    pages: list[str] = []
    for path in out_dir.rglob("*.html"):
        relative = path.relative_to(out_dir)
        if any(part.startswith(".") for part in relative.parts) or path.is_symlink():
            continue
        if path.is_file():
            pages.append(relative.as_posix())

    def order(page: str) -> tuple[int, int, str]:
        name = page.rsplit("/", 1)[-1]
        rank = _PAGE_ORDER.index(name) if name in _PAGE_ORDER else len(_PAGE_ORDER)
        return (page.count("/"), rank, page)

    return sorted(pages, key=order)


def output_files(out_dir: Path) -> list[str]:
    """Every regular file below ``out_dir`` that is not a page, as sorted relative paths."""
    if not out_dir.is_dir() or out_dir.is_symlink():
        return []
    files = []
    for path in out_dir.rglob("*"):
        relative = path.relative_to(out_dir)
        if any(part.startswith(".") for part in relative.parts) or path.is_symlink():
            continue
        if path.is_file() and path.suffix.lower() != ".html":
            files.append(relative.as_posix())
    return sorted(files)


class RunStore:
    """The run folders of one working folder."""

    def __init__(self, work_dir: Path) -> None:
        self.work_dir = work_dir
        self.runs_dir = work_dir / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ folders and records

    def run_dir(self, run_id: str) -> Path:
        """The folder of ``run_id``; refuses a malformed name and a symbolic link."""
        if not _RUN_ID.match(run_id):
            raise RunNotFoundError(run_id)
        folder = self.runs_dir / run_id
        if folder.is_symlink() or not folder.is_dir():
            raise RunNotFoundError(run_id)
        return folder

    def read(self, run_id: str) -> dict[str, Any]:
        """The run record, with the pages and other output files found in ``out/``."""
        folder = self.run_dir(run_id)
        try:
            record = json.loads((folder / RUN_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = {"id": run_id, "status": "unreadable", "files": []}
        if not isinstance(record, dict):
            record = {"id": run_id, "status": "unreadable", "files": []}
        record["id"] = run_id
        record["pages"] = output_pages(folder / "out")
        record["outputs"] = output_files(folder / "out")
        return record

    def write(self, run_id: str, record: dict[str, Any]) -> None:
        stored = {k: v for k, v in record.items() if k not in ("pages", "outputs")}
        text = json.dumps(stored, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        with self._lock:
            safe_write_text(self.run_dir(run_id), RUN_FILE, text)

    def all_runs(self, active: str | None = None) -> list[dict[str, Any]]:
        """Every run, newest first. A run left uploading or running by an earlier server, or
        by an analysis that is not ``active``, is shown as ``interrupted``.
        """
        records = []
        for folder in sorted(self.runs_dir.iterdir(), reverse=True):
            if not _RUN_ID.match(folder.name) or folder.is_symlink() or not folder.is_dir():
                continue
            record = self.read(folder.name)
            if record.get("status") in _ACTIVE and folder.name != active:
                record["status"] = "interrupted"
            records.append(record)
        return records

    # ------------------------------------------------------------------ creating and deleting

    def create(
        self,
        names: list[str],
        pack: str,
        *,
        before_create: Callable[[str], None] | None = None,
        my_rules: tuple[str, str] | None = None,
    ) -> tuple[str, list[str]]:
        """A new run folder with an empty ``input/``; returns the run name and the stored names.

        ``before_create`` is called with the new run name before the folder exists; the server
        uses it to mark the run busy, so that no request can delete a run whose upload or
        analysis has not ended. ``my_rules`` is the name and the text of the user's rule file;
        the run keeps a copy.
        """
        if pack not in PACKS:
            raise UploadError(f"unknown rule pack {pack!r}; one of: {', '.join(PACKS)}")
        if not names:
            raise UploadError("no file chosen")
        if len(names) > MAX_FILES_PER_RUN:
            raise UploadError(f"at most {MAX_FILES_PER_RUN} files per run")
        stored = _unique_names(names)
        now = datetime.now(UTC)
        run_id = f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(4)}"
        folder = self.runs_dir / run_id
        if before_create is not None:
            before_create(run_id)
        (folder / "input").mkdir(parents=True, mode=0o700)
        record = {
            "id": run_id,
            "files": stored,
            "originalNames": list(names),
            "pack": pack,
            "status": "uploading",
            "created": _now(),
            "analyserVersion": __version__,
        }
        if my_rules is not None:
            name, text = my_rules
            (folder / "rules").mkdir(mode=0o700)
            safe_write_text(folder / "rules", name, text)
            record["myRules"] = name
        self.write(run_id, record)
        return run_id, stored

    def delete(self, run_id: str) -> None:
        """Remove the run folder and everything in it (symbolic links are removed, not followed)."""
        folder = self.run_dir(run_id)
        shutil.rmtree(folder)


def _counts(out_dir: Path) -> dict[str, int] | None:
    try:
        report = json.loads((out_dir / "findings.json").read_text(encoding="utf-8"))
        summary = report["summary"]
        counts = {"total": int(summary["total"])}
        counts.update({k: int(v) for k, v in summary["bySeverity"].items()})
        return counts
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


class Analyst:
    """Runs one analysis at a time, each in its own worker thread.

    Two locks: ``_busy`` is the single analysis slot, held from the upload until the end of the
    analysis; ``_state`` guards ``active``, and is held by the worker while it writes the final
    run record and frees the slot, and by :meth:`unless_active` while a run is deleted. So a run
    whose record says ``finished`` is never seen as active by a deletion, and a deletion never
    removes a folder the worker still writes to.
    """

    def __init__(self, store: RunStore) -> None:
        self.store = store
        self._busy = threading.Lock()
        self._state = threading.Lock()
        self.active: str | None = None
        self._thread: threading.Thread | None = None

    def reserve(self) -> None:
        """Take the single analysis slot, or raise :class:`BusyError`."""
        if not self._busy.acquire(blocking=False):
            raise BusyError("another analysis is running; wait until it has finished")

    def claim(self, run_id: str) -> None:
        """Mark ``run_id`` as the run of the reserved slot, from its creation until the end of
        its analysis (or until :meth:`release`); :meth:`is_active` is then true for it.
        """
        with self._state:
            self.active = run_id

    def is_active(self, run_id: str) -> bool:
        """Whether ``run_id`` is being uploaded or analysed, so must not be deleted."""
        return self.active is not None and self.active == run_id

    @contextmanager
    def unless_active(self, run_id: str) -> Iterator[bool]:
        """Whether ``run_id`` is active, held steady for the body of the ``with`` statement.

        The server deletes a run inside this block. A worker that has written the final record
        of ``run_id`` but not yet freed the slot ends first, so the block sees the run as not
        active (and its folder no longer written to) as soon as its record says ``finished``.
        """
        with self._state:
            yield self.is_active(run_id)

    def release(self) -> None:
        with self._state:
            self._free()

    def _free(self) -> None:
        self.active = None
        self._busy.release()

    @contextmanager
    def _ending(self, run_id: str) -> Iterator[None]:
        """The final record of ``run_id`` is written in this block; the slot is freed with it."""
        with self._state:
            try:
                yield
            finally:
                if self.active == run_id:
                    self._free()

    def start(self, run_id: str, on_done: Callable[[str], None] | None = None) -> None:
        """Run the analysis of ``run_id`` in a worker thread; the slot must be reserved."""
        self.claim(run_id)
        self._thread = threading.Thread(
            target=self._work, args=(run_id, on_done), name=f"analysis-{run_id}", daemon=True
        )
        self._thread.start()

    def wait(self, timeout: float | None = None) -> None:
        """Wait for the current worker thread (used by the tests and on shutdown)."""
        if self._thread is not None:
            self._thread.join(timeout)

    def _work(self, run_id: str, on_done: Callable[[str], None] | None) -> None:
        try:
            analyse_run(self.store, run_id, ending=lambda: self._ending(run_id))
        finally:
            with self._state:
                if self.active == run_id:  # the analysis ended before its final record
                    self._free()
            if on_done is not None:
                on_done(run_id)


def analyse_run(
    store: RunStore,
    run_id: str,
    *,
    ending: Callable[[], AbstractContextManager[object]] | None = None,
) -> dict[str, Any]:
    """Run the ``analyse`` command on the run's input and record the outcome in ``run.json``.

    The final record is written, and read back, inside ``ending()``: the worker passes a block
    that frees the analysis slot together with that write, so that no request sees the record
    ``finished`` while the run still counts as active.
    """
    from dexpi_kg.cli import main  # the command-line module imports this package

    folder = store.run_dir(run_id)
    record = store.read(run_id)
    record.update(status="running", started=_now())
    store.write(run_id, record)
    out, err = io.StringIO(), io.StringIO()
    argv = [
        "analyse",
        str(folder / "input"),
        "--out",
        str(folder / "out"),
        "--rules",
        str(record.get("pack", "default")),
    ]
    if record.get("myRules"):
        argv += ["--my-rules", str(folder / "rules" / str(record["myRules"]))]
    try:
        code = main(argv, stdout=out, stderr=err)
    except Exception as error:  # main never raises; this keeps the server alive regardless
        code = 3
        err.write(f"dexpi-kg: internal error: {type(error).__name__}: {error}\n")
    record = store.read(run_id)
    record.update(
        status="finished",
        finished=_now(),
        exitCode=code,
        messages=out.getvalue(),
        errors=err.getvalue(),
        counts=_counts(folder / "out"),
    )
    with ending() if ending is not None else nullcontext():
        store.write(run_id, record)
        return store.read(run_id)
