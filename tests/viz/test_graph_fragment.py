"""The fragment option ``hops`` of ``graph.html``.

``#node=<identifier>&hops=<n>`` applies the neighbourhood filter around the node on load, as the
side-by-side page ``view.html`` asks; a plain ``#node=`` still only selects and centres the node.
The parser of the fragment is run with Node.js when it is installed (as in ``test_force_view``);
the wiring is checked in the script text. The behaviour in a browser is checked in part 2 of the
brief.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest
from viz_helpers import ROOT

SCRIPT = (ROOT / "src" / "dexpi_kg" / "viz" / "templates" / "viewer.js").read_text(encoding="utf-8")
NODE = shutil.which("node")


def function_text(name: str) -> str:
    """The text of a top-level function of the viewer script (two-space indented)."""
    match = re.search(rf"\n  function {name}\(.*?\n  }}\n", SCRIPT, re.S)
    assert match is not None, name
    return match.group(0)


def hops_of(fragments: list[str]) -> list[int]:
    assert NODE is not None
    program = (
        "var window = { location: { hash: '' } };\n"
        + function_text("hashValue")
        + function_text("hashHops")
        + "var out = JSON.parse(process.argv[process.argv.length - 1]).map(function (h) {"
        " window.location.hash = h; return hashHops(); });"
        " process.stdout.write(JSON.stringify(out));"
    )
    result = subprocess.run(
        [NODE, "-e", program, "--", json.dumps(fragments)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    values: list[int] = json.loads(result.stdout)
    return values


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_the_hops_value_is_read_from_the_fragment() -> None:
    fragments = {
        "#node=a&hops=2": 2,
        "#hops=1&node=a": 1,
        "#node=a&hops=8": 8,
        "#node=a&hops=99": 8,  # larger numbers count as the largest depth of the page
        "#node=a": 0,
        "#node=a&hops=0": 0,
        "#node=a&hops=-1": 0,
        "#node=a&hops=two": 0,
        "#node=a&hops=": 0,
        "#node=a&hops=1e3": 0,
        "": 0,
    }
    assert hops_of(list(fragments)) == list(fragments.values())


def test_the_neighbourhood_is_applied_on_load_and_on_a_new_fragment() -> None:
    start = SCRIPT[SCRIPT.index("  applyAll();\n  selectTab('selection');") :]
    assert start.index("neighbourhoodFromHash();") < start.index("runLayoutThenSelect();")
    change = SCRIPT[SCRIPT.index("window.addEventListener('hashchange'") :]
    change = change[: change.index("});")]
    assert "var regrouped = neighbourhoodFromHash();" in change
    assert "if (regrouped ||" in change


def test_the_neighbourhood_needs_a_known_node_and_is_applied_once() -> None:
    body = function_text("neighbourhoodFromHash")
    assert (
        "if (!id || !hops || !nodeById[id] || !cy.getElementById(id).length) { return false; }"
        in (body)
    )
    assert "state.neighbourhoodKey === id + '\\n' + hops" in body
    assert "document.getElementById('depth').value = String(hops);" in body
    assert "setNeighbourhood(id, hops);" in body
    # the button and the fragment share one code path
    assert "setNeighbourhood(state.selected, depth);" in function_text("showNeighbourhood")
    assert "state.neighbourhoodKey = null;" in function_text("resetNeighbourhood")


def test_a_plain_node_fragment_still_only_selects_the_node() -> None:
    body = function_text("selectFromHash")
    # keepView is true only in a pane of view.html showing a neighbourhood (#
    # tests/viz/test_pane.py); the stand-alone page centres the node as before
    assert "focusNode(id, keepView);" in body
    assert "var keepView = paneFitsNeighbourhood();" in body
    assert "setNeighbourhood" not in body
    assert "state.neighbourhood" not in body


def test_a_selection_is_announced_to_the_side_by_side_page_but_not_echoed() -> None:
    announce = function_text("announce")
    assert "window.parent.postMessage({ type: 'dexpi-kg-select', node: id }, '*');" in announce
    assert "!state.quiet && window.parent && window.parent !== window" in announce
    show = function_text("showSelection")
    # nodes, and edges with findings (the only edges the drawing page knows), are announced
    assert "if (isNode || (record.findingIds || []).length) { announce(item.id()); }" in show
    select = function_text("selectFromHash")
    assert "state.quiet = true;" in select
    assert "finally { state.quiet = false; }" in select
