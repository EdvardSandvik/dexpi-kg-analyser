import tomllib
from pathlib import Path

import pytest

from dexpi_kg import __version__
from dexpi_kg.cli import main


def test_version_is_semver() -> None:
    assert len(__version__.split(".")) == 3


def test_the_package_version_agrees_with_pyproject() -> None:
    """The version in every output (provenance, reports) is the release version."""
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
    assert declared == __version__


def test_cli_runs_without_arguments() -> None:
    assert main([]) == 0


def test_cli_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_every_output_reports_the_same_version() -> None:
    """The graph provenance and the reports use one version source."""
    from dexpi_kg.kg.builder import analyser_version

    assert analyser_version() == __version__
