"""Symbolic link loops, refusal messages, partial output."""

from __future__ import annotations

from pathlib import Path

import pytest

from dexpi_kg.cli import main
from dexpi_kg.export import UnsafePathError, check_output_directory, prepare_output_directory

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "tests" / "fixtures" / "synthetic" / "dexpi-1.3"


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = main(argv)
    return code, capsys.readouterr().err


def link(path: Path, target: Path) -> None:
    try:
        path.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not available")


def assert_usage_error(code: int, err: str) -> None:
    assert code == 2, err
    assert err.startswith("dexpi-kg: error:")
    assert len(err.strip().splitlines()) == 1
    assert "report this defect" not in err


# ------------------------------------------------------------------------------------------ n1


def test_a_symbolic_link_loop_below_out_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    link(out / "graphs", out / "graphs")
    code, err = run(["build-kg", str(SOURCE), "--out", str(out), "--no-timestamp"], capsys)
    assert_usage_error(code, err)
    assert "symbolic link" in err


def test_out_that_is_a_symbolic_link_loop_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    link(out, out)
    code, err = run(["build-kg", str(SOURCE), "--out", str(out), "--no-timestamp"], capsys)
    assert_usage_error(code, err)
    assert "symbolic link" in err


# ------------------------------------------------------------------------------------------ n4


def test_a_link_inside_out_but_outside_the_graph_folder_names_the_graph_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    first = sorted(SOURCE.glob("*.xml"))[0].name
    (out / "elsewhere").mkdir(parents=True)
    (out / "graphs" / first).mkdir(parents=True)
    link(out / "graphs" / first / "neo4j", out / "elsewhere")
    code, err = run(["build-kg", str(SOURCE), "--out", str(out), "--no-timestamp"], capsys)
    assert_usage_error(code, err)
    assert "leaves the output directory" not in err
    assert f"leaves the folder {out.resolve() / 'graphs' / first}" in err


def test_a_dangling_link_is_named_in_the_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    link(out / "graphs", out / "notyet")
    code, err = run(["build-kg", str(SOURCE), "--out", str(out), "--no-timestamp"], capsys)
    assert_usage_error(code, err)
    assert "File exists" not in err
    assert str(out / "graphs") in err
    assert not (out / "notyet").exists()


def test_a_file_level_link_is_refused_with_the_link_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    (out / "archive").mkdir(parents=True)
    (out / "archive" / "kg.ttl").write_text("keep", encoding="utf-8")
    (out / "kg.ttl").symlink_to(out / "archive" / "kg.ttl")
    plant = SOURCE / "complete-plant.xml"
    code, err = run(["build-kg", str(plant), "--out", str(out), "--no-timestamp"], capsys)
    assert_usage_error(code, err)
    assert "symbolic link" in err
    assert (out / "archive" / "kg.ttl").read_text(encoding="utf-8") == "keep"


def test_the_check_functions_raise_the_documented_errors_for_a_loop(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    link(out / "loop", out / "loop")
    with pytest.raises(UnsafePathError):
        prepare_output_directory(out, "loop/inner")
    looped = tmp_path / "looped"
    link(looped, looped)
    with pytest.raises(Exception, match="symbolic link"):
        check_output_directory(looped)


# ------------------------------------------------------------------------------------------ n5


def test_a_refused_graph_folder_leaves_no_reports_behind(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    outside = tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    link(out / "graphs", outside)
    code, err = run(["analyse", str(SOURCE), "--out", str(out), "--no-timestamp"], capsys)
    assert_usage_error(code, err)
    assert list(out.iterdir()) == [out / "graphs"]
    assert list(outside.iterdir()) == []


def test_a_refused_report_name_leaves_no_graphs_behind(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (tmp_path / "report.html").write_text("keep", encoding="utf-8")
    (out / "report.html").symlink_to(tmp_path / "report.html")
    code, err = run(["analyse", str(SOURCE), "--out", str(out), "--no-timestamp"], capsys)
    assert_usage_error(code, err)
    assert sorted(p.name for p in out.iterdir()) == ["report.html"]
