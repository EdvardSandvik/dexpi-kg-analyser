"""Shared pytest policy: a test that needs the Proteus XML schema cache must not skip silently.

Several tests need the schemas in ``.cache/proteus-xsd/`` (``make xsd``). Without them the tests
used to skip and ``make check`` still passed. Now such a skip counts as a
failure, unless the environment variable ``ALLOW_MISSING_XSD=1`` is set. Every skip reason that
tells the user to run ``make xsd`` is covered, so a new schema-dependent test needs no extra code.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from typing import Any

import pytest

OPT_OUT = "ALLOW_MISSING_XSD"
MARKER = "make xsd"


def missing_xsd_allowed() -> bool:
    """Whether the environment explicitly allows tests to skip for lack of the schema cache."""
    return os.environ.get(OPT_OUT, "") not in ("", "0")


def reason_of(report: pytest.TestReport) -> str:
    """The skip reason of a report, or an empty text."""
    longrepr = report.longrepr
    if isinstance(longrepr, tuple) and len(longrepr) == 3:
        return str(longrepr[2])
    return str(longrepr or "")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, Any, pytest.TestReport]:
    report: pytest.TestReport = yield
    if report.skipped and MARKER in reason_of(report) and not missing_xsd_allowed():
        reason = reason_of(report)
        report.outcome = "failed"
        report.longrepr = (
            f"The Proteus XML schema cache is missing, so this test cannot run ({reason}).\n"
            f"Run `make xsd` (continuous integration does), or set {OPT_OUT}=1 to allow the skip."
        )
    return report


def pytest_report_header(config: pytest.Config) -> str:
    if missing_xsd_allowed():
        return f"{OPT_OUT} is set: tests that need the Proteus XML schema cache may skip."
    return (
        "Tests that need the Proteus XML schema cache fail when it is missing "
        f"({OPT_OUT}=1 allows it)."
    )
