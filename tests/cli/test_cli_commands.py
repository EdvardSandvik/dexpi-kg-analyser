"""The ``dexpi-kg`` command: exit codes, errors, outputs, determinism (FR-CLI-001 to -006)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import dexpi_kg.api as api
from dexpi_kg import __version__
from dexpi_kg.cli import build_parser, main
from dexpi_kg.config import catalogue_rules

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
COMPLETE_PLANT = FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml"
GOLDEN = Path(__file__).parent / "golden"
XSD_CACHE = ROOT / ".cache" / "proteus-xsd"
requires_xsd = pytest.mark.skipif(
    not any(XSD_CACHE.rglob("*.xsd")), reason=f"Proteus schemas not in {XSD_CACHE}; run `make xsd`"
)


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def no_exports(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip the knowledge graph exporters, which are not under test in this module section."""
    monkeypatch.setattr(api, "GRAPH_EXPORTERS", ())


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)


# ----------------------------------------------------------------------------- exit codes


def test_exit_codes_table(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    no_exports: None,
) -> None:
    bad_config = tmp_path / "bad.toml"
    bad_config.write_text("[rules]\nunknown_key = 1\n", encoding="utf-8")
    broken = str(FIXTURES / "broken")
    out = str(tmp_path / "out")
    table: list[tuple[list[str], int]] = [
        (["analyse", broken, "--out", out], 0),  # findings but no threshold
        (["analyse", broken, "--out", out, "--fail-on", "minor"], 1),
        (["analyse", broken, "--out", out, "--fail-on", "critical"], 1),
        (["analyse", str(COMPLETE_PLANT), "--out", out, "--fail-on", "critical"], 0),
        (["analyse", str(tmp_path / "absent"), "--out", out], 2),
        (["analyse", broken, "--out", out, "--config", str(bad_config)], 2),
        (["analyse", broken], 2),  # missing --out
        (["bogus"], 2),
    ]
    for argv, expected in table:
        code, _, err = run(argv, capsys)
        assert code == expected, (argv, err)
        assert "Traceback" not in err

    # An internal error finding gives 3 after the outputs are written.
    def explode(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("boom")

    monkeypatch.setattr(api, "build_from_read_result", explode)
    code, _, err = run(["analyse", str(COMPLETE_PLANT), "--out", out, "--fail-on", "minor"], capsys)
    assert code == 3
    assert "Traceback" not in err
    report = json.loads((Path(out) / "findings.json").read_text(encoding="utf-8"))
    errors = [f for f in report["findings"] if f["ruleId"] == "internal-error"]
    assert len(errors) == 1
    assert errors[0]["evidence"] == {"exception": "RuntimeError", "stage": "build"}
    # without a graph the rules of the later layers cannot run: one layer-skipped finding for the
    # file, and one at run: for the run-scoped rules (schema, run metadata), say so
    skipped = [f for f in report["findings"] if f["ruleId"] == "layer-skipped"]
    assert sorted(f["location"]["file"] for f in skipped) == ["complete-plant.xml", "run:"]
    assert all("kg" in f["evidence"]["layers"] for f in skipped)


def test_parse_findings_do_not_give_exit_code_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], no_exports: None
) -> None:
    code, _, _ = run(["analyse", str(FIXTURES / "broken"), "--out", str(tmp_path)], capsys)
    assert code == 0


@pytest.mark.parametrize(
    "argv",
    [
        ["analyse"],
        ["analyse", "x.xml"],
        ["analyse", "x.xml", "--out", "o", "--rules", "nonsense"],
        ["analyse", "x.xml", "--out", "o", "--fail-on", "nonsense"],
        ["analyse", "x.xml", "--out", "o", "--no-such-option"],
        ["analyse", str(FIXTURES / "nope.xml"), "--out", "o"],
        ["rules"],
        ["rules", "list", "--rules", "nonsense"],
    ],
)
def test_invalid_arguments_give_code_2_and_no_traceback(
    argv: list[str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, _, err = run(argv, capsys)
    assert code == 2
    assert "Traceback" not in err
    assert err.startswith("dexpi-kg: error:")
    assert len(err.strip().splitlines()) == 1
    assert not (tmp_path / "o").exists()


def test_unreadable_configuration_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], no_exports: None
) -> None:
    code, _, err = run(
        ["analyse", str(COMPLETE_PLANT), "--out", str(tmp_path), "--config", str(tmp_path / "x")],
        capsys,
    )
    assert code == 2
    assert "cannot read the configuration file" in err


def test_a_configuration_naming_a_withdrawn_rule_gives_code_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], no_exports: None
) -> None:
    config = tmp_path / "dexpi-kg.toml"
    config.write_text('[rules.overrides."DEXPI-CONF-006"]\nenabled = true\n', encoding="utf-8")
    code, _, err = run(
        ["analyse", str(COMPLETE_PLANT), "--out", str(tmp_path / "o"), "--config", str(config)],
        capsys,
    )
    assert code == 2
    assert "withdrawn rule DEXPI-CONF-006" in err
    assert "Traceback" not in err


def test_no_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run([], capsys)
    assert code == 0
    assert "analyse" in out


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


# ------------------------------------------------------------------------------------ help


def _options(parser: argparse.ArgumentParser) -> list[argparse.Action]:
    actions: list[argparse.Action] = []
    for action in parser._actions:
        actions.append(action)
        if isinstance(action, argparse._SubParsersAction):
            for sub in action.choices.values():
                actions.extend(_options(sub))
    return actions


def test_every_option_and_command_is_documented() -> None:
    for action in _options(build_parser()):
        if isinstance(action, argparse._SubParsersAction):
            assert action.choices
            for choice in action._choices_actions:
                assert choice.help, f"undocumented command: {choice.dest}"
            continue
        assert action.help, f"undocumented: {action.dest}"


def test_help_uses_full_names(capsys: pytest.CaptureFixture[str]) -> None:
    texts = []
    for argv in (
        ["--help"],
        ["analyse", "--help"],
        ["build-kg", "--help"],
        ["rules", "list", "--help"],
        ["serve", "--help"],
    ):
        with pytest.raises(SystemExit):
            main(argv)
        texts.append(capsys.readouterr().out)
    text = "\n".join(texts)
    for abbreviation in (" KG ", " IRI ", " XSD ", " TOML ", " CLI ", " API ", "P&ID"):
        assert abbreviation not in text, abbreviation
    assert "knowledge graph" in text


# ----------------------------------------------------------------------------- commands


def test_rules_list_count_equals_the_catalogue(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(["rules", "list"], capsys)
    assert code == 0
    lines = out.strip().splitlines()
    rule_lines = lines[1:-1]
    assert len(rule_lines) == len(catalogue_rules()) == 100
    assert lines[-1].startswith("100 rule(s)")
    assert rule_lines[0].split("\t")[0] == "DEXPI-CONF-001"
    code, out, _ = run(["rules", "list", "--rules", "conformance"], capsys)
    assert code == 0
    assert out.strip().splitlines()[-1].startswith("100 rule(s), ")


def test_analyse_writes_the_documented_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    code, stdout, _ = run(["analyse", str(COMPLETE_PLANT), "--out", str(out)], capsys)
    assert code == 0
    names = {p.name for p in out.iterdir()}
    assert {"findings.json", "report.html", "kg.ttl", "kg.graphml", "neo4j", "graph.html"} <= names
    assert "Analysed 1 file(s)" in stdout
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert "buildTimestamp" in report  # timestamps are on by default
    assert len(report["configHash"]) == 64


def test_build_kg_writes_only_the_exports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    code, _, _ = run(["build-kg", str(COMPLETE_PLANT), "--out", str(out), "--no-timestamp"], capsys)
    assert code == 0
    names = {p.name for p in out.iterdir()}
    assert names == {"kg.ttl", "kg.graphml", "neo4j", "graph.html"}


def test_build_kg_reports_files_without_a_graph(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = run(
        ["build-kg", str(FIXTURES / "broken" / "empty.xml"), "--out", str(tmp_path)], capsys
    )
    assert code == 0
    assert "gave no knowledge graph" in err


def test_one_graph_per_file_in_folders_and_combined_on_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = FIXTURES / "synthetic" / "dexpi-1.4"
    per_file = tmp_path / "per-file"
    code, _, _ = run(["build-kg", str(source), "--out", str(per_file), "--no-timestamp"], capsys)
    assert code == 0
    graphs = sorted(p.name for p in (per_file / "graphs").iterdir())
    assert graphs == sorted(p.name for p in source.glob("*.xml"))
    assert (per_file / "graphs" / "complete-plant.xml" / "kg.ttl").is_file()
    combined = tmp_path / "combined"
    code, _, _ = run(
        ["build-kg", str(source), "--out", str(combined), "--no-timestamp", "--combined"], capsys
    )
    assert code == 0
    assert (combined / "kg.ttl").is_file()
    assert not (combined / "graphs").exists()


def test_help_documents_layout_and_overwrite_behaviour(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Layout and overwriting are described in the help text."""
    for command in ("analyse", "build-kg"):
        with pytest.raises(SystemExit):
            main([command, "--help"])
        text = " ".join(capsys.readouterr().out.split())
        assert "single graph" in text
        assert "graphs/<file>/" in text
        assert "overwritten" in text
        assert "left in place" in text
        assert "outside the output folder" in text


def _assert_one_line_usage_error(code: int, err: str) -> None:
    assert code == 2, err
    assert err.startswith("dexpi-kg: error:")
    assert len(err.strip().splitlines()) == 1
    assert "Traceback" not in err
    assert "report this defect" not in err


def test_out_that_is_an_existing_file_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An existing file given as the output folder is refused with a usage error."""
    target = tmp_path / "a-file"
    target.write_text("keep", encoding="utf-8")
    code, _, err = run(["analyse", str(COMPLETE_PLANT), "--out", str(target)], capsys)
    _assert_one_line_usage_error(code, err)
    assert "a file" in err
    assert target.read_text(encoding="utf-8") == "keep"


def test_out_below_an_existing_file_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "a-file"
    target.write_text("keep", encoding="utf-8")
    code, _, err = run(["analyse", str(COMPLETE_PLANT), "--out", str(target / "sub")], capsys)
    _assert_one_line_usage_error(code, err)


def test_the_input_file_as_out_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = tmp_path / "plant.xml"
    copy.write_bytes(COMPLETE_PLANT.read_bytes())
    code, _, err = run(["analyse", str(copy), "--out", str(copy)], capsys)
    _assert_one_line_usage_error(code, err)


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="a read-only folder cannot be expressed here (Windows, or the user is root)",
)
def test_out_in_a_read_only_location_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        for out in (locked / "out", locked):
            code, _, err = run(["analyse", str(COMPLETE_PLANT), "--out", str(out)], capsys)
            _assert_one_line_usage_error(code, err)
            assert "permission" in err
    finally:
        locked.chmod(0o700)
    assert list(locked.iterdir()) == []


def test_a_symbolic_link_out_of_the_output_folder_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The reproduction. ``OUT/graphs`` is a link to a sibling folder."""
    out = tmp_path / "out"
    outside = tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    try:
        (out / "graphs").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not available")
    source = FIXTURES / "synthetic" / "dexpi-1.3"
    code, _, err = run(["analyse", str(source), "--out", str(out), "--no-timestamp"], capsys)
    _assert_one_line_usage_error(code, err)
    assert "symbolic link" in err
    assert list(outside.rglob("*")) == []


def test_a_symbolic_link_one_level_deeper_is_refused_before_anything_is_created(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    outside = tmp_path / "outside"
    (out / "graphs").mkdir(parents=True)
    outside.mkdir()
    source = FIXTURES / "synthetic" / "dexpi-1.3"
    first = sorted(source.glob("*.xml"))[0].name
    try:
        (out / "graphs" / first).symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not available")
    code, _, err = run(["build-kg", str(source), "--out", str(out), "--no-timestamp"], capsys)
    _assert_one_line_usage_error(code, err)
    assert list(outside.rglob("*")) == []


def test_a_dangling_symbolic_link_is_not_followed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    outside = tmp_path / "not-yet-there"
    out.mkdir()
    try:
        (out / "graphs").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not available")
    source = FIXTURES / "synthetic" / "dexpi-1.3"
    code, _, err = run(["build-kg", str(source), "--out", str(out), "--no-timestamp"], capsys)
    _assert_one_line_usage_error(code, err)
    assert not outside.exists()


def test_a_symbolic_link_inside_the_output_folder_is_allowed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    (out / "real").mkdir(parents=True)
    try:
        (out / "graphs").symlink_to(out / "real", target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not available")
    source = FIXTURES / "synthetic" / "dexpi-1.3"
    code, _, err = run(["build-kg", str(source), "--out", str(out), "--no-timestamp"], capsys)
    assert code == 0, err
    assert any((out / "real").rglob("kg.ttl"))


def test_an_existing_output_folder_keeps_other_files_and_replaces_its_own(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Decision Q1: files with the same names are overwritten, others stay."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "notes.txt").write_text("mine", encoding="utf-8")
    (out / "kg.ttl").write_text("stale", encoding="utf-8")
    code, _, _ = run(["build-kg", str(COMPLETE_PLANT), "--out", str(out), "--no-timestamp"], capsys)
    assert code == 0
    assert (out / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert (out / "kg.ttl").read_text(encoding="utf-8") != "stale"


def test_internal_error_outranks_fail_on_on_the_command_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision Q5: a reader defect and a finding at the threshold together give exit code 3."""
    from dexpi_kg.readers.proteus.core import ProteusMapper

    def explode(*_args: object, **_kwargs: object) -> object:
        raise KeyError("boom")

    monkeypatch.setattr(ProteusMapper, "run", explode)
    code, _, err = run(
        [
            "analyse",
            str(FIXTURES / "broken"),
            "--out",
            str(tmp_path / "out"),
            "--fail-on",
            "minor",
            "--no-timestamp",
        ],
        capsys,
    )
    assert code == 3, err
    report = json.loads((tmp_path / "out" / "findings.json").read_text(encoding="utf-8"))
    rule_ids = {f["ruleId"] for f in report["findings"]}
    assert {"internal-error", "parse"} <= rule_ids


def test_configuration_file_data_license_and_command_line_override(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "c.toml"
    config.write_text(
        '[export]\ndata_license = "https://creativecommons.org/licenses/by/4.0/"\n'
        "[output]\ntimestamp = false\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    code, _, _ = run(
        ["analyse", str(COMPLETE_PLANT), "--out", str(out), "--config", str(config)], capsys
    )
    assert code == 0
    assert "creativecommons.org/licenses/by/4.0" in (out / "kg.ttl").read_text(encoding="utf-8")
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert "buildTimestamp" not in report
    assert report["configuration"]["export"] == {
        "dataLicense": "https://creativecommons.org/licenses/by/4.0/"
    }


def test_source_date_epoch_is_honoured(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    out = tmp_path / "out"
    assert run(["analyse", str(COMPLETE_PLANT), "--out", str(out)], capsys)[0] == 0
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert report["buildTimestamp"] == "2023-11-14T22:13:20Z"
    assert "2023-11-14T22:13:20Z" in (out / "report.html").read_text(encoding="utf-8")
    assert "2023-11-14T22:13:20Z" in (out / "kg.ttl").read_text(encoding="utf-8")
    # With --no-timestamp the variable is ignored.
    quiet = tmp_path / "quiet"
    assert (
        run(["analyse", str(COMPLETE_PLANT), "--out", str(quiet), "--no-timestamp"], capsys)[0] == 0
    )
    assert "buildTimestamp" not in (quiet / "findings.json").read_text(encoding="utf-8")
    assert "2023-11-14" not in (quiet / "kg.ttl").read_text(encoding="utf-8")


@pytest.mark.parametrize("value", ["abc", "-1", "1.5", "", "99999999999999999999"])
def test_malformed_source_date_epoch_gives_code_2(
    value: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    no_exports: None,
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", value)
    code, _, err = run(["analyse", str(COMPLETE_PLANT), "--out", str(tmp_path / "o")], capsys)
    assert code == 2
    assert "SOURCE_DATE_EPOCH" in err
    assert "Traceback" not in err


# ----------------------------------------------------------------------------- determinism


def tree_hashes(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def run_in_subprocess(args: list[str], seed: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "PYTHONHASHSEED": seed}
    environment.pop("SOURCE_DATE_EPOCH", None)
    code = "import sys; from dexpi_kg.cli import main; sys.exit(main())"
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        env=environment,
    )


@pytest.mark.parametrize("source", ["synthetic", "broken"])
def test_two_runs_give_identical_output_trees(tmp_path: Path, source: str) -> None:
    """NFR-DET-001: different hash seeds and output folders, with --no-timestamp."""
    first, second = tmp_path / "one" / "deeper", tmp_path / "two"
    for out, seed in ((first, "0"), (second, "1234")):
        result = run_in_subprocess(
            ["analyse", str(FIXTURES / source), "--out", str(out), "--no-timestamp"], seed, ROOT
        )
        assert result.returncode == 0, result.stderr
    assert tree_hashes(first) == tree_hashes(second)
    assert tree_hashes(first)  # not vacuous
    diff = subprocess.run(["diff", "-r", str(first), str(second)], capture_output=True, check=False)
    assert diff.returncode == 0


def test_input_in_different_folders_gives_identical_outputs(tmp_path: Path) -> None:
    import shutil

    outputs = []
    for name in ("alpha", "beta/nested"):
        copy = tmp_path / name / "plant"
        shutil.copytree(FIXTURES / "synthetic" / "dexpi-1.4", copy)
        out = tmp_path / ("out-" + name.replace("/", "-"))
        result = run_in_subprocess(
            ["analyse", str(copy), "--out", str(out), "--no-timestamp"], "7", ROOT
        )
        assert result.returncode == 0, result.stderr
        outputs.append(tree_hashes(out))
    assert outputs[0] == outputs[1]


# ------------------------------------------------------------------------------ golden tree


@requires_xsd
def test_golden_output_tree_of_the_synthetic_complete_plant(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert (
        run(["analyse", str(COMPLETE_PLANT), "--out", str(out), "--no-timestamp"], capsys)[0] == 0
    )
    actual = tree_hashes(out)
    manifest = GOLDEN / "complete_plant_tree.json"
    if os.environ.get("DEXPI_KG_UPDATE_GOLDEN") == "1":
        GOLDEN.mkdir(exist_ok=True)
        manifest.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for name in ("findings.json", "report.html"):
            (GOLDEN / name).write_bytes((out / name).read_bytes())
    expected = json.loads(manifest.read_text(encoding="utf-8"))
    assert actual == expected
    for name in ("findings.json", "report.html"):
        assert (out / name).read_bytes() == (GOLDEN / name).read_bytes()
