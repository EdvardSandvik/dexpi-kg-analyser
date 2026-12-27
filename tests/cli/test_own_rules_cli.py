"""The commands for own rules: ``rules new``, ``check``, ``names``, ``list`` and ``--my-rules``."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from dexpi_kg.cli import main

C01 = (
    Path(__file__).resolve().parents[1]
    / "fixtures" / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"
)  # fmt: skip


def call(*argv: object) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main([str(a) for a in argv], stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture
def rule_file(tmp_path: Path) -> Path:
    path = tmp_path / "my-rules.yaml"
    assert call("rules", "new", path)[0] == 0
    return path


def test_new_never_overwrites(rule_file: Path) -> None:
    code, _, err = call("rules", "new", rule_file)
    assert (code, "exists already" in err) == (2, True)
    assert call("rules", "new", rule_file / "x" / "y.yaml")[0] == 2


def test_check_shows_what_the_rules_do(rule_file: Path) -> None:
    code, out, _ = call("rules", "check", rule_file, C01)
    assert code == 0
    assert "MYCO-002 Every nozzle is connected: looked at 19, 2 finding(s)" in out
    assert "line 4997: Nozzle N3 on T4750" in out


def test_check_lists_every_mistake(rule_file: Path) -> None:
    text = rule_file.read_text(encoding="utf-8")
    rule_file.write_text(text.replace("Pump ", "Pmp ").replace("Nozzle\n", "Nozle\n"))
    code, out, _ = call("rules", "check", rule_file)
    assert (code, "2 mistake(s)" in out) == (2, True)


def test_check_runs_the_tests_of_the_file(tmp_path: Path) -> None:
    (tmp_path / "a.xml").write_bytes(C01.read_bytes())
    path = tmp_path / "r.yaml"
    text = (
        "version: 1\nprefix: ACME\nrules:\n- {id: ACME-1, title: t, message: m, for_each: Pump,"
        " require: {link: HAS_NOZZLE}, tests: [{file: a.xml, findings: %d}]}\n"
    )
    path.write_text(text % 0)
    assert call("rules", "check", path)[0] == 0
    path.write_text(text % 5)
    code, out, _ = call("rules", "check", path)
    assert (code, "FAILED: ACME-1 on a.xml: expected 5, found 0" in out) == (1, True)


def test_check_reports_a_drawing_problem(rule_file: Path, tmp_path: Path) -> None:
    broken = tmp_path / "b.xml"
    broken.write_text("no xml")
    assert call("rules", "check", rule_file, broken)[0] == 1
    assert call("rules", "check", rule_file, tmp_path / "none.xml")[0] == 2


def test_names_are_searched() -> None:
    code, out, _ = call("rules", "names", "NOZZLE")
    assert code == 0
    assert "  Nozzle  " in out
    assert "  HAS_NOZZLE  " in out


def test_list_includes_the_own_rules(rule_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert call("rules", "list", "--my-rules", rule_file)[0] == 0
    assert "MYCO-001\town\town\timportant\tyes\tyes\t" in capsys.readouterr().out


def test_analyse_uses_the_file_and_says_so_in_the_report(rule_file: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    code, _, err = call("analyse", C01, "--out", out, "--my-rules", rule_file, "--no-drawing")
    assert (code, err) == (0, "")
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert report["summary"]["byCategory"]["own"] == 2
    page = (out / "report.html").read_text(encoding="utf-8")
    assert "<h2 id='own-rules'>Own rules</h2>" in page
    assert "own: rules from your own rule file" in page


def test_analyse_refuses_a_file_with_mistakes_in_one_line(tmp_path: Path) -> None:
    path = tmp_path / "r.yaml"
    path.write_text("version: 3")
    code, _, err = call("analyse", C01, "--out", tmp_path / "out", "--my-rules", path)
    assert code == 2
    assert err.count("\n") == 1
    assert "Traceback" not in err
    assert not (tmp_path / "out").exists()
