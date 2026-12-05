"""Safe file writing for every exporter (decision record 0009, section 1 rule 7; FR-EXP-007).

Files are created only below the output directory. A path that is absolute, contains a ``..``
step, or leaves the directory through a symbolic link is refused. The content is written as UTF-8
bytes, so that no platform changes the line endings, to a temporary name in the same directory and
then renamed over the target, so that a reader never sees a half-written file.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path, PurePosixPath


class UnsafePathError(ValueError):
    """The relative name would place a file outside the output directory."""


class OutputDirectoryError(Exception):
    """The output folder cannot be used: it is a file, or it cannot be written to."""


def _checked_parts(relative_name: str) -> tuple[str, ...]:
    if not relative_name or "\x00" in relative_name or "\\" in relative_name:
        raise UnsafePathError(f"not a usable relative name: {relative_name!r}")
    path = PurePosixPath(relative_name)
    if path.is_absolute() or (len(relative_name) > 1 and relative_name[1] == ":"):
        raise UnsafePathError(f"absolute path refused: {relative_name!r}")
    if any(part == ".." for part in path.parts):
        raise UnsafePathError(f"path with '..' refused: {relative_name!r}")
    parts = tuple(part for part in path.parts if part != ".")
    if not parts:
        raise UnsafePathError(f"empty path refused: {relative_name!r}")
    return parts


def _inside(root: Path, path: Path) -> bool:
    return path == root or root in path.parents


def _resolve(path: Path) -> Path:
    """Resolve ``path``; a symbolic link loop is an unusable output path, not a defect.

    Python 3.11 raises ``RuntimeError`` for a loop and later versions raise ``OSError``.
    """
    try:
        return path.resolve()
    except (RuntimeError, OSError) as error:
        raise UnsafePathError(
            f"cannot follow the symbolic links of {path}: they form a loop or cannot be read"
        ) from error


def _check_no_escape(root: Path, parts: tuple[str, ...], relative_name: str) -> None:
    """Refuse the name when any existing step of it, or a dangling link, leaves ``root``.

    Every prefix is resolved on its own, so a symbolic link at any level is found before a single
    folder is created. Steps that do not exist yet cannot lead anywhere.
    """
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink() or current.exists():
            resolved = _resolve(current)
            if not _inside(root, resolved):
                raise UnsafePathError(
                    f"path leaves the folder {root} through a symbolic link: {relative_name!r}"
                )
            if current.is_symlink() and not current.exists():
                raise UnsafePathError(
                    f"the symbolic link {current} points to nothing, so {relative_name!r} "
                    "cannot be written"
                )
        else:
            break


def check_output_directory(out_dir: Path) -> None:
    """Refuse an output folder that is a file or cannot be written, without creating anything.

    Raises :class:`OutputDirectoryError` with a one-line reason. The nearest existing parent is
    tested when the folder does not exist yet.
    """
    try:
        probe = _resolve(out_dir)
    except UnsafePathError as error:
        raise OutputDirectoryError(str(error)) from error
    if probe.exists() and not probe.is_dir():
        raise OutputDirectoryError(f"the output path is a file, not a folder: {out_dir}")
    while not probe.exists():
        if probe == probe.parent:
            break
        probe = probe.parent
    if not probe.is_dir():
        raise OutputDirectoryError(f"a part of the output path is a file, not a folder: {out_dir}")
    if not os.access(probe, os.W_OK | os.X_OK):
        raise OutputDirectoryError(f"no permission to write to the output folder: {out_dir}")


def _checked_target(out_dir: Path, relative_name: str) -> tuple[Path, tuple[str, ...]]:
    check_output_directory(out_dir)
    root = _resolve(out_dir)
    parts = _checked_parts(relative_name) if relative_name else ()
    _check_no_escape(root, parts, relative_name)
    return root, parts


def check_output_path(out_dir: Path, relative_name: str, *, is_file: bool = False) -> None:
    """Refuse, without creating anything, a name that :func:`safe_write_text` or
    :func:`prepare_output_directory` would refuse for a reason found by looking at the file system.

    ``is_file`` also refuses the name when the last step is a symbolic link (the tool never writes
    through a file-level link). This lets a run check every target before the first write.
    """
    root, parts = _checked_target(out_dir, relative_name)
    if is_file and root.joinpath(*parts).is_symlink():
        raise UnsafePathError(f"refusing to write through a symbolic link: {relative_name!r}")


def prepare_output_directory(out_dir: Path, relative_name: str = "") -> Path:
    """Create ``out_dir`` and, below it, the folders of ``relative_name``; return the folder.

    The output folder is resolved once and every step below it is checked for a symbolic link
    that leaves it before any folder is created (decision record 0009, section 1, rule 7).
    Raises :class:`UnsafePathError` or :class:`OutputDirectoryError`.
    """
    root, parts = _checked_target(out_dir, relative_name)
    folder = root.joinpath(*parts)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise OutputDirectoryError(
            f"cannot create the output folder {out_dir}: {error.strerror or error}"
        ) from error
    return out_dir.joinpath(*parts)


def safe_write_text(out_dir: Path, relative_name: str, text: str) -> Path:
    """Write ``text`` to ``out_dir / relative_name`` and return the path written.

    Raises :class:`UnsafePathError` when the target would lie outside ``out_dir``. Containment is
    checked before any folder is created.
    """
    parts = _checked_parts(relative_name)
    root = _resolve(out_dir)
    _check_no_escape(root, parts, relative_name)
    target = root.joinpath(*parts)
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    resolved_parent = _resolve(parent)
    if not _inside(root, resolved_parent):
        raise UnsafePathError(f"path leaves the folder {root}: {relative_name!r}")
    if target.is_symlink():
        raise UnsafePathError(
            f"refusing to write through the symbolic link {target}: {relative_name!r}"
        )
    data = text.encode("utf-8")
    handle, temporary = tempfile.mkstemp(prefix=".tmp-", dir=resolved_parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return out_dir.joinpath(*parts)
