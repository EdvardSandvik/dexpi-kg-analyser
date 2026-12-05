"""The security checks of the local server (architecture decision record 0012, decision 11).

Every check here is a pure function, so that each one is tested on its own:

- :func:`host_allowed`: the ``Host`` header must name the server itself, ``127.0.0.1:<port>`` or
  ``localhost:<port>``. A page on another site that makes its own name resolve to ``127.0.0.1``
  (DNS rebinding) sends its own name in ``Host`` and is refused.
- :func:`origin_allowed` and :func:`token_matches`: a request that changes state (an upload, a
  delete) must carry the random session token that the home page hands out, and its ``Origin``,
  when the browser sends one, must be the server's own.
- :func:`resolve_inside`: the read-side equivalent of ``export/safe_write.py``. A requested path
  is refused when it is empty, absolute, holds a ``..`` step, a backslash, a NUL character, a
  hidden name, a percent sign left after one decoding (a doubly encoded path), or when it leads
  out of the folder through a symbolic link.
- :func:`content_security_policy`: the ``Content-Security-Policy`` of a page allows only its own
  inline scripts (by their SHA-256 hash) and resources from the server itself.

Source: Python documentation of ``http.server``, "Security considerations"
(https://docs.python.org/3/library/http.server.html).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

__all__ = [
    "ALLOWED_HOST_NAMES",
    "UnsafeRequestPathError",
    "content_security_policy",
    "host_allowed",
    "inline_script_hashes",
    "origin_allowed",
    "resolve_inside",
    "split_request_path",
    "style_hash",
    "token_matches",
]

#: The names under which the server answers; ``[::1]`` is not offered because the server binds
#: to the IPv4 loopback address only.
ALLOWED_HOST_NAMES = ("127.0.0.1", "localhost")

_SCRIPT = re.compile(r"<script(?:\s[^>]*)?>(.*?)</script\s*>", re.IGNORECASE | re.DOTALL)
_SCRIPT_WITH_SOURCE = re.compile(r"<script\s[^>]*\bsrc\s*=", re.IGNORECASE)


class UnsafeRequestPathError(ValueError):
    """The requested path could lead outside the folder it names, or is malformed."""


def host_allowed(host: str | None, port: int) -> bool:
    """Whether the ``Host`` header names this server: ``127.0.0.1:<port>`` or ``localhost:<port>``.

    The port must be given and equal to the server's port; the name is compared without regard
    to letter case, as host names are.
    """
    if not host:
        return False
    name, separator, given_port = host.strip().rpartition(":")
    if not separator or given_port != str(port):
        return False
    return name.lower() in ALLOWED_HOST_NAMES


def origin_allowed(origin: str | None, host: str) -> bool:
    """Whether an ``Origin`` header is the server's own; a missing header is allowed.

    ``host`` is the already checked ``Host`` header, so the origin must be ``http://`` followed by
    exactly that host and port. Browsers send ``Origin`` with every ``fetch`` that changes state,
    so the session token is the main defence and this check is the second one.
    """
    if origin is None:
        return True
    return origin.strip().lower() == f"http://{host.strip().lower()}"


def token_matches(given: str | None, expected: str) -> bool:
    """Compare the session token in constant time."""
    if not given:
        return False
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def split_request_path(raw_path: str) -> tuple[str, ...]:
    """The decoded steps of a request path (without query), refusing anything unusual.

    The path is decoded once. A ``%`` left after the decoding (a doubly encoded name such as
    ``%252e%252e``), a backslash, a NUL character, a ``..`` or ``.`` step, an empty step inside
    the path, and a name starting with a dot are refused with :class:`UnsafeRequestPathError`.
    A trailing slash is allowed and gives no extra step.
    """
    path = raw_path.split("?", 1)[0].split("#", 1)[0]
    if not path.startswith("/"):
        raise UnsafeRequestPathError(f"not an absolute request path: {raw_path!r}")
    try:
        decoded = unquote(path, errors="strict")
    except UnicodeDecodeError as error:
        raise UnsafeRequestPathError(f"the path is not UTF-8: {raw_path!r}") from error
    if "%" in decoded or "\\" in decoded or "\x00" in decoded:
        raise UnsafeRequestPathError(f"encoded or unusual characters in the path: {raw_path!r}")
    inner = decoded[1:]
    if inner.endswith("/"):
        inner = inner[:-1]
    if not inner:
        return ()
    parts = tuple(inner.split("/"))
    for part in parts:
        if part in ("", ".", "..") or part.startswith("."):
            raise UnsafeRequestPathError(f"path step refused: {raw_path!r}")
    return parts


def _inside(root: Path, path: Path) -> bool:
    return path == root or root in path.parents


def resolve_inside(root: Path, parts: tuple[str, ...]) -> Path:
    """The existing regular file ``root/parts`` after resolving every symbolic link.

    Raises :class:`UnsafeRequestPathError` when a step is unusable, when the file or a folder on
    the way is a symbolic link leading out of ``root``, and :class:`FileNotFoundError` when the
    file does not exist or is not a regular file. ``root`` itself is resolved first.
    """
    if not parts:
        raise UnsafeRequestPathError("no file named")
    relative = PurePosixPath(*parts)
    if relative.is_absolute() or any(p in ("", ".", "..") or "/" in p for p in parts):
        raise UnsafeRequestPathError(f"path refused: {relative}")
    try:
        resolved_root = root.resolve(strict=True)
        candidate = resolved_root.joinpath(*parts).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise FileNotFoundError(str(relative)) from error
    if not _inside(resolved_root, candidate):
        raise UnsafeRequestPathError(f"path leaves the folder: {relative}")
    if not candidate.is_file():
        raise FileNotFoundError(str(relative))
    return candidate


def inline_script_hashes(page: str) -> tuple[str, ...]:
    """The ``'sha256-…'`` sources of every inline script of ``page``, in document order.

    A script with a ``src`` attribute is not inline and gets no hash; it is allowed only by
    ``'self'`` when it comes from the server.
    """
    hashes: list[str] = []
    for match in _SCRIPT.finditer(page):
        if _SCRIPT_WITH_SOURCE.match(match.group(0)):
            continue
        digest = hashlib.sha256(match.group(1).encode("utf-8")).digest()
        source = f"'sha256-{base64.b64encode(digest).decode('ascii')}'"
        if source not in hashes:
            hashes.append(source)
    return tuple(hashes)


def content_security_policy(
    script_hashes: tuple[str, ...] = (),
    *,
    style_hashes: tuple[str, ...] | None = None,
    frame_ancestors: str = "'self'",
) -> str:
    """A ``Content-Security-Policy`` that allows the page's own inline scripts and the server.

    Scripts run only when their hash is listed (no ``'unsafe-inline'``, no ``'unsafe-eval'``).
    For an output page the caller lists the hash of every inline script the page holds, so there
    the defence against injected script is the escaping of the page, not this policy (README,
    "Known limitations"). Styles are restricted to the given hashes when
    ``style_hashes`` is given; the analyser's own output pages set ``style`` attributes and so get
    inline styles. Nothing may be loaded from or sent to another address.
    """
    scripts = " ".join(("'self'", *script_hashes))
    styles = (
        " ".join(("'self'", *style_hashes))
        if style_hashes is not None
        else "'self' 'unsafe-inline'"
    )
    return (
        "default-src 'none'; "
        f"script-src {scripts}; "
        f"style-src {styles}; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "frame-src 'self'; "
        f"frame-ancestors {frame_ancestors}; "
        "base-uri 'none'; "
        "form-action 'self'"
    )


def style_hash(css: str) -> str:
    """The ``'sha256-…'`` source of an inline ``<style>`` block's content."""
    digest = hashlib.sha256(css.encode("utf-8")).digest()
    return f"'sha256-{base64.b64encode(digest).decode('ascii')}'"
