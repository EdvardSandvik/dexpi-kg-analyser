"""One definition of the links between the views of an element or a finding.

Every page that shows an element or a finding (``report.html``, ``graph.html``, ``drawing.html``,
``view.html``, ``source.html``) offers the same links, in the same order and with the same words:
Report, Graph, Drawing, Side by side, XML. Each opens that view on the same element
(``#node=<identifier>``) and, for a finding, on the same finding where the view can show one
(``#finding=<finding identifier>`` on the report and on the XML source page). A view that is not
written (``--no-drawing``, ``--no-source``, no report) is not offered: its address is missing.

The order, the words and the fragment rule are defined here once. The report writes its links in
Python with :func:`fragment` and :func:`links_html`; the four script pages get the same definition
through :func:`navigation_script`, which fills :data:`VIEWS` into ``templates/navigation.js`` (a
small script placed before each page's own script in the same ``<script>`` element). A test runs
both and compares them.
"""

from __future__ import annotations

import html
import json
from collections.abc import Mapping
from importlib import resources

#: ``(key, words, class)`` of each view, in the order they are offered.
VIEWS: tuple[tuple[str, str, str], ...] = (
    ("report", "Report", "report-link"),
    ("graph", "Graph", "graph-link"),
    ("drawing", "Drawing", "drawing-link"),
    ("view", "Side by side", "view-link"),
    ("source", "XML", "source-link"),
)
#: The views that can open on one finding (``#finding=``); the others open on its element.
FINDING_VIEWS = frozenset({"report", "source"})
#: The page file of each view, for the link of a page to itself.
PAGE_FILES = {
    "report": "report.html",
    "graph": "graph.html",
    "drawing": "drawing.html",
    "view": "view.html",
    "source": "source.html",
}


#: The characters JavaScript's ``encodeURIComponent`` leaves as they are.
_UNRESERVED = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()")


def encode_component(text: str) -> str:
    """Percent-encoding of UTF-8 bytes as JavaScript's ``encodeURIComponent`` does it."""
    return "".join(
        chr(byte) if byte in _UNRESERVED else f"%{byte:02X}"
        for byte in text.encode("utf-8", errors="replace")
    )


def fragment(view: str, node: str | None = None, finding: str | None = None) -> str:
    """The address fragment that opens ``view`` on an element or a finding (``""`` for neither).

    ``finding=`` comes first and is given only to the views in :data:`FINDING_VIEWS`; ``node=``
    is given to every view.
    """
    parts = []
    if finding and view in FINDING_VIEWS:
        parts.append("finding=" + encode_component(finding))
    if node:
        parts.append("node=" + encode_component(node))
    return "#" + "&".join(parts) if parts else ""


def links_html(
    pages: Mapping[str, str | None],
    node: str | None = None,
    finding: str | None = None,
    *,
    extra: Mapping[str, str] | None = None,
    current: str | None = None,
) -> str:
    """The links as HTML (``<span class="views">`` with one ``<a>`` per offered view).

    ``pages`` maps a view key to the page address relative to the page that shows the links (used
    as it is: a caller whose paths may hold reserved characters encodes them first); a view that
    is missing, ``None`` or empty is left out. ``extra`` adds text to the fragment of a view
    (for example ``"&line=3-5"`` for the XML view of a finding with known lines). ``current`` is
    the key of the page that shows the links: it is written as text, not as a link.
    """
    added = extra or {}
    items = []
    for key, words, css in VIEWS:
        page = pages.get(key)
        if not page:
            continue
        if finding and not node and key not in FINDING_VIEWS:
            continue  # a finding without an element opens only where a finding can be shown
        if key == current:
            items.append(
                f'<span class="current {css}" aria-current="page">{html.escape(words)}</span>'
            )
            continue
        target = page + fragment(key, node, finding)
        if key in added:
            target += added[key] if "#" in target else "#" + added[key].lstrip("&")
        items.append(
            f'<a class="{css}" href="{html.escape(target, quote=True)}">{html.escape(words)}</a>'
        )
    return '<span class="views">' + " ".join(items) + "</span>" if items else ""


def navigation_script() -> str:
    """The shared script of the four script pages, with :data:`VIEWS` filled in."""
    text = (resources.files("dexpi_kg.viz") / "templates" / "navigation.js").read_text(
        encoding="utf-8"
    )
    views = json.dumps([list(view) for view in VIEWS], separators=(",", ":"))
    finding_views = json.dumps(sorted(FINDING_VIEWS), separators=(",", ":"))
    return text.replace("%%NAV_VIEWS%%", views).replace("%%NAV_FINDING_VIEWS%%", finding_views)
