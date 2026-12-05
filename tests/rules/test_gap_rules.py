"""Behaviour of the rules DEXPI-CONF-036 to DEXPI-CONF-038 beyond their fixtures."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from rules_support import ROOT, configuration_for, load_fixture, load_fixture_at

from dexpi_kg.config import ConfigurationError
from dexpi_kg.rules import run_rules

FIXTURES = ROOT / "tests" / "fixtures" / "rules"


def _run(rule_id: str, path: Path, extra: dict[str, Any] | None = None) -> list[Any]:
    files = (
        load_fixture(path)
        if path.is_relative_to(FIXTURES)
        else [load_fixture_at(path, path.parent)]
    )
    findings = run_rules(files, configuration_for(rule_id, extra))
    assert not [f for f in findings if f.rule_id == "internal-error"]
    return [f for f in findings if f.rule_id == rule_id]


def _tolerance(share: object) -> dict[str, Any]:
    return {"rules": {"parameters": {"DEXPI-CONF-036": {"tolerance_share": share}}}}


# ------------------------------------------------------------------------------ DEXPI-CONF-036


def test_a_wider_tolerance_reaches_the_valve_that_the_default_misses() -> None:
    negative = FIXTURES / "DEXPI-CONF-036" / "negative.xml"
    assert _run("DEXPI-CONF-036", negative) == []
    # The sheet diagonal is about 515 units: 0.01 of it is about 5 units, more than the 2-unit gap
    # between the end of S-7 and the box of valve V-10.
    findings = _run("DEXPI-CONF-036", negative, _tolerance(0.01))
    assert [f.evidence["segment"] for f in findings] == ["S-7"]
    assert findings[0].evidence["endTouches"] == "V-10"
    assert findings[0].evidence["endTouchesClass"] == "PipingComponent"


def test_centre_lines_with_their_own_ids_still_fire(tmp_path: Path) -> None:
    """A centre line with an ``ID`` is filed under its segment (a regression test).

    The drawing reader makes a centre line that carries its own ``ID`` the owner of
    its points, so the rule looked them up under the segment and found nothing. The variant is the
    positive fixture with an ``ID`` on every centre line; it must give the same findings.
    """
    positive = FIXTURES / "DEXPI-CONF-036" / "positive.xml"
    text = positive.read_text(encoding="utf-8")
    numbers = iter(range(1, 100))
    text, count = re.subn(r"<CenterLine ", lambda _: f'<CenterLine ID="CL-{next(numbers)}" ', text)
    variant = tmp_path / "positive-with-centre-line-ids.xml"
    variant.write_text(text, encoding="utf-8")
    assert count == 4

    def summary(path: Path) -> list[tuple[str, str, str]]:
        return [
            (f.evidence["segment"], f.evidence["startTouches"], f.evidence["endTouches"])
            for f in _run("DEXPI-CONF-036", path)
        ]

    expected = [("S-1", "N-1", "V-9"), ("S-3", "", "S-4")]
    assert summary(positive) == expected
    assert summary(variant) == expected


@pytest.mark.parametrize("bad", [-0.1, 1.5, True])
def test_a_tolerance_outside_zero_to_one_is_a_configuration_error(bad: object) -> None:
    with pytest.raises(ConfigurationError, match="tolerance_share"):
        configuration_for("DEXPI-CONF-036", _tolerance(bad))


def test_a_segment_without_a_drawn_centre_line_in_a_file_without_graphics_is_silent(
    tmp_path: Path,
) -> None:
    path = tmp_path / "no-graphics.xml"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<PlantModel><PlantInformation SchemaVersion="4.2.0" Units="mm" Application="Dexpi"/>'
        '<Equipment ID="T-1" ComponentClass="Tank"><Nozzle ID="N-1" ComponentClass="Nozzle"/>'
        "</Equipment>"
        '<PipingNetworkSystem ID="PNS-1"><PipingNetworkSegment ID="S-1">'
        '<CenterLine NumPoints="0"/></PipingNetworkSegment></PipingNetworkSystem></PlantModel>',
        encoding="utf-8",
    )
    assert _run("DEXPI-CONF-036", path) == []


# ------------------------------------------------------------------------------ DEXPI-CONF-037


@pytest.mark.parametrize("name", ["positive.xml", "negative.xml"])
def test_the_invisible_elements_agree_with_the_drawing_count(name: str) -> None:
    """The rule and the drawing's "no geometry" count use one test of own geometry."""
    from dexpi_kg.drawing.reader import EMPTY_SYMBOL, read_drawing_file

    path = FIXTURES / "DEXPI-CONF-037" / name
    invisible = sum(f.evidence["invisibleElements"] for f in _run("DEXPI-CONF-037", path))
    assert invisible == dict(read_drawing_file(path).not_drawn).get(EMPTY_SYMBOL, 0)


def test_an_entry_whose_users_all_draw_themselves_is_silent(tmp_path: Path) -> None:
    position = (
        '<Position><Location X="10" Y="10" Z="0"/><Axis X="0" Y="0" Z="1"/>'
        '<Reference X="1" Y="0" Z="0"/></Position>'
    )
    line = '<Line NumPoints="2"><Coordinate X="0" Y="0"/><Coordinate X="5" Y="5"/></Line>'
    body = (
        '<ShapeCatalogue><Equipment ComponentName="BLANK"/></ShapeCatalogue>'
        f'<Equipment ID="E-1" ComponentClass="Tank" ComponentName="BLANK">{position}{line}'
        "</Equipment>"
    )
    path = tmp_path / "self-drawn.xml"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<PlantModel><PlantInformation SchemaVersion="4.2.0" Units="mm" Application="Dexpi"/>'
        f"{body}</PlantModel>",
        encoding="utf-8",
    )
    assert _run("DEXPI-CONF-037", path) == []
    # the same element without its line is invisible
    path.write_text(path.read_text(encoding="utf-8").replace(line, ""), encoding="utf-8")
    findings = _run("DEXPI-CONF-037", path)
    assert [f.evidence["invisibleElements"] for f in findings] == [1]
    assert [f.evidence["selfDrawnElements"] for f in findings] == [0]
