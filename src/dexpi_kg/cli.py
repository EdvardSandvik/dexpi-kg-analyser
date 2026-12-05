"""The ``dexpi-kg`` command-line tool (requirements FR-CLI-001 to FR-CLI-006).

Exit codes: 0 success; 1 findings at or above ``--fail-on``; 2 usage or configuration error,
including a malformed ``SOURCE_DATE_EPOCH``; 3 any ``internal-error`` finding, after all outputs are
written. A user error prints one line to the standard error stream and never a traceback.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from dexpi_kg import __version__
from dexpi_kg.api import (
    EXIT_INTERNAL,
    EXIT_USAGE,
    AnalysisResult,
    analyse,
    write_outputs,
)
from dexpi_kg.config import (
    DEFAULT_GRAPH_NODE_LIMIT,
    PACKS,
    SEVERITY_ORDER,
    CommandLineOverrides,
    Configuration,
    ConfigurationError,
    catalogue_rules,
    load_configuration,
    rule_enabled,
)
from dexpi_kg.export import OutputDirectoryError, UnsafePathError, check_output_directory
from dexpi_kg.rules import default_rule_set

DESCRIPTION = (
    "Build and analyse knowledge graphs from piping and instrumentation diagram files in the "
    "Data Exchange in the Process Industry (DEXPI) format, versions 1.3 and 1.4 "
    "(Proteus Extensible Markup Language serialisation)."
)
EXIT_CODES_HELP = (
    "exit codes: 0 success; 1 findings at or above the --fail-on severity; "
    "2 usage or configuration error (including a malformed SOURCE_DATE_EPOCH); "
    "3 an internal error finding, reported after all outputs are written; it takes "
    "precedence over 1."
)


LAYOUT_HELP = (
    "Output layout: it follows the number of graphs built, not the number of input files. A single "
    "graph (one graph built, or --combined) is written straight into the output folder; several "
    "graphs are written into graphs/<file>/, one folder per input file, named by the file's path "
    "relative to the input folder. Each graph folder holds the knowledge graph exports and "
    "graph.html, the interactive graph page that works offline; with --combined there is one "
    "graph.html for the combined graph, showing the findings of all files. In analyse the page "
    "highlights the findings and report.html links each finding with a node to that node; "
    "build-kg writes the page without findings. Above "
    f"{DEFAULT_GRAPH_NODE_LIMIT} nodes (the setting graph_node_limit in the [output] table of "
    "the configuration file) the page shows only the nodes with findings and their neighbours, "
    "and says so. A file that gives no graph is not counted: with two input "
    "files of which one fails to read, the one graph goes straight into the output folder. "
    "findings.json and report.html are always in the output folder itself. Existing files with "
    "the same names are overwritten; other files already in the output folder are left in place. "
    "Nothing is ever written outside the output folder, and the tool refuses to write through a "
    "symbolic link that leaves the folder it writes to, through a symbolic link that points to "
    "nothing, or through a symbolic link at the name of a file it writes. The report names and "
    "the graph folders are checked before the first write, so a refusal there leaves no new "
    "output; a refusal at a file inside a graph folder can leave the reports and earlier graphs "
    "already written."
)

BUILD_EXIT_CODES_HELP = (
    "exit codes: 0 success; 2 usage or configuration error (including a malformed "
    "SOURCE_DATE_EPOCH); 3 an internal error finding."
)


class UsageError(Exception):
    """An invalid command line (exit code 2)."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def _add_common(parser: argparse.ArgumentParser, *, with_rules: bool) -> None:
    parser.add_argument(
        "path",
        type=Path,
        help="a DEXPI file, or a folder searched for .xml files (any letter case)",
    )
    parser.add_argument(
        "--out", type=Path, required=True, metavar="DIRECTORY", help="folder for the output files"
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help="Tom's Obvious Minimal Language (TOML) configuration file; command-line options "
        "override it, and it overrides the defaults",
    )
    if with_rules:
        parser.add_argument(
            "--rules",
            choices=PACKS,
            metavar="PACK",
            help=f"rule pack, one of: {', '.join(PACKS)} (default: default)",
        )
        parser.add_argument(
            "--fail-on",
            choices=SEVERITY_ORDER,
            metavar="SEVERITY",
            help="exit with code 1 when a finding has this severity or a more severe one "
            f"({', '.join(SEVERITY_ORDER)}); by default findings do not change the exit code",
        )
    parser.add_argument(
        "--no-timestamp",
        action="store_true",
        help="leave the build timestamp out of every output, so that repeated runs give "
        "identical files",
    )
    parser.add_argument(
        "--combined",
        action="store_true",
        help="build one combined knowledge graph for all files instead of one graph per file",
    )


def build_parser() -> argparse.ArgumentParser:
    """The argument parser; its help text uses full names."""
    parser = _Parser(prog="dexpi-kg", description=DESCRIPTION, epilog=EXIT_CODES_HELP)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", parser_class=_Parser)
    analyse_parser = commands.add_parser(
        "analyse",
        help="read the files, build the knowledge graphs and write the findings and the exports",
        description="Read DEXPI files, build one knowledge graph per file, and write the findings "
        "(findings.json, report.html) and the knowledge graph exports (Turtle, GraphML and "
        "Neo4j import files) and the interactive graph page (graph.html) into the output folder. "
        + LAYOUT_HELP,
        epilog=EXIT_CODES_HELP,
    )
    _add_common(analyse_parser, with_rules=True)
    build_parser_ = commands.add_parser(
        "build-kg",
        help="build the knowledge graphs and write only the knowledge graph exports and the "
        "graph pages",
        description="Read DEXPI files and write only the knowledge graph exports (Turtle, "
        "GraphML and Neo4j import files) and the graph page (graph.html, without findings) into "
        "the output folder. " + LAYOUT_HELP,
        epilog=BUILD_EXIT_CODES_HELP,
    )
    _add_common(build_parser_, with_rules=False)
    rules_parser = commands.add_parser("rules", help="show the rule catalogue")
    rules_commands = rules_parser.add_subparsers(
        dest="rules_command", metavar="RULES_COMMAND", parser_class=_Parser, required=True
    )
    rules_list = rules_commands.add_parser(
        "list",
        help="list every rule of the catalogue with its category, kind, severity and whether "
        "it is implemented",
        description="List the rule catalogue. The column 'selected' shows whether the "
        "configuration selects the rule; the column 'implemented' shows whether the analyser has "
        "an implementation of it. Only rules that are both selected and implemented run.",
    )
    rules_list.add_argument("--config", type=Path, metavar="FILE", help="configuration file")
    rules_list.add_argument(
        "--rules", choices=PACKS, metavar="PACK", help=f"rule pack, one of: {', '.join(PACKS)}"
    )
    return parser


def _configuration(args: argparse.Namespace, *, with_rules: bool) -> Configuration:
    overrides = CommandLineOverrides(
        pack=getattr(args, "rules", None) if with_rules else None,
        fail_on=getattr(args, "fail_on", None),
        timestamp=False if getattr(args, "no_timestamp", False) else None,
        combined=True if getattr(args, "combined", False) else None,
    )
    return load_configuration(args.config, overrides)


def _run_analysis(args: argparse.Namespace, *, full: bool) -> int:
    config = _configuration(args, with_rules=full)
    check_output_directory(args.out)
    result: AnalysisResult = analyse(args.path, config, with_rules=full)
    try:
        written = write_outputs(result, args.out, reports=full)
    except OSError as error:
        raise OutputDirectoryError(
            f"cannot write below the output folder {args.out}: {error.strerror or error}"
        ) from error
    summary = result.report["summary"]
    print(
        f"Analysed {len(result.files)} file(s): {summary['total']} finding(s) "
        f"(critical {summary['bySeverity']['critical']}, "
        f"important {summary['bySeverity']['important']}, minor {summary['bySeverity']['minor']}); "
        f"{len(written)} output file(s) written to {args.out}."
    )
    if not full:
        unread = sum(1 for f in result.files if f.graph is None)
        if unread:
            print(
                f"{unread} file(s) gave no knowledge graph; run analyse to see why.",
                file=sys.stderr,
            )
    return result.exit_code(apply_fail_on=full)


def _rules_list(args: argparse.Namespace) -> int:
    config = load_configuration(args.config, CommandLineOverrides(pack=args.rules))
    rules = catalogue_rules()
    implemented = default_rule_set().registry.ids()
    print("id\tcategory\tkind\tseverity\tselected\timplemented\ttitle")
    selected = 0
    for rule in rules:
        on = rule_enabled(rule, config)
        selected += on
        print(
            f"{rule['id']}\t{rule['category']}\t{rule['kind']}\t{rule['severity']}\t"
            f"{'yes' if on else 'no'}\t{'yes' if rule['id'] in implemented else 'no'}\t"
            f"{rule['title']}"
        )
    print(
        f"{len(rules)} rule(s), {selected} selected, {len(implemented)} implemented "
        f"({sum(1 for rule in rules if rule_enabled(rule, config) and rule['id'] in implemented)} "
        "selected and implemented: these run)."
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return the exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.command is None:
            parser.print_help()
            return 0
        if args.command == "rules":
            return _rules_list(args)
        return _run_analysis(args, full=args.command == "analyse")
    except UsageError as error:
        print(f"dexpi-kg: error: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (
        ConfigurationError,
        FileNotFoundError,
        NotADirectoryError,
        OutputDirectoryError,
        UnsafePathError,
    ) as error:
        print(f"dexpi-kg: error: {error}", file=sys.stderr)
        return EXIT_USAGE
    except Exception as error:
        print(
            f"dexpi-kg: internal error: {type(error).__name__}: {error}. "
            "Please report this defect.",
            file=sys.stderr,
        )
        return EXIT_INTERNAL
