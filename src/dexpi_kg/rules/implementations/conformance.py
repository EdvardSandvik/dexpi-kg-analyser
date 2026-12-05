"""Category A rules (DEXPI-CONF): conformance to the DEXPI and Proteus specifications.

The first reference rules of the engine (DEXPI-CONF-022 moved to ``conformance_model``): one rule
per layer, chosen because the catalogue states each of them exactly and each needs no table or
reader detail beyond what the context offers.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from dexpi_kg.rules.base import Location, Violation
from dexpi_kg.rules.context import RuleContext
from dexpi_kg.rules.registry import register


@register("DEXPI-CONF-001")
def xml_schema_validity(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``xsd``: one violation per error of the XML schema validation."""
    for error in ctx.xsd.result.violations:
        evidence: dict[str, str | int | bool] = {}
        if ctx.xsd.schema_name is not None:
            evidence["schemaVersion"] = ctx.xsd.schema_name
        if error.domain_code == "OMITTED":
            yield _omitted_marker(error.message, evidence)
            continue
        if error.domain_code is not None:
            evidence["validatorErrorType"] = error.domain_code
        yield Violation(
            message=error.message,
            location=Location(line=error.line, xpath=error.path),
            evidence=evidence,
        )


_OMITTED_COUNT = re.compile(r"^(\d+) further")
_OMITTED_LIMIT = re.compile(r"\(limit (\d+)\)")


def _omitted_marker(reader_message: str, evidence: dict[str, str | int | bool]) -> Violation:
    """The recognisable 'violations omitted' marker.

    The reader appends one last violation when more than ``maxXsdViolations`` errors occurred. The
    finding says that the limit was reached and, where the reader's text gives it, how many
    violations were left out and what the limit was. The evidence key ``violationsOmitted`` is
    always ``true``; ``omittedCount`` and ``maxXsdViolations`` are present when known.
    """
    evidence["violationsOmitted"] = True
    count = _OMITTED_COUNT.match(reader_message)
    limit = _OMITTED_LIMIT.search(reader_message)
    if count is not None:
        evidence["omittedCount"] = int(count.group(1))
    if limit is not None:
        evidence["maxXsdViolations"] = int(limit.group(1))
    how_many = f"{count.group(1)} further" if count is not None else "Further"
    at_limit = f" ({limit.group(1)})" if limit is not None else ""
    return Violation(
        message=(
            f"{how_many} schema violations were left out of this report: the limit "
            f"maxXsdViolations{at_limit} was reached."
        ),
        evidence=evidence,
    )


@register("DEXPI-CONF-010")
def drawing_name_and_type(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml``: every Drawing has a Name and the Type 'PID'."""
    raw = ctx.raw_xml
    for drawing in raw.xpath("//Drawing[not(@Name) or not(@Type) or @Type != 'PID']"):
        problems = []
        if drawing.get("Name") is None:
            problems.append("has no Name attribute")
        type_value = drawing.get("Type")
        if type_value is None:
            problems.append("has no Type attribute (expected 'PID')")
        elif type_value != "PID":
            problems.append(f"has Type '{type_value}' (expected 'PID')")
        evidence: dict[str, str | int | bool] = {}
        if type_value is not None:
            evidence["type"] = type_value
        yield Violation(
            message="The Drawing element " + " and ".join(problems) + ".",
            location=Location(
                line=raw.line_of(drawing),
                xpath=raw.xpath_of(drawing),
                element_id=drawing.get("ID"),
            ),
            evidence=evidence,
        )
