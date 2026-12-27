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
from typing import NoReturn, TextIO

from dexpi_kg import __version__
from dexpi_kg.api import (
    EXIT_FINDINGS,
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
    load_configuration,
    rule_enabled,
)
from dexpi_kg.export import OutputDirectoryError, UnsafePathError, check_output_directory
from dexpi_kg.ownrules import OwnRulesError, load_own_rules, starter_text
from dexpi_kg.ownrules.evaluate import with_built_in_changes, with_own_rules
from dexpi_kg.ownrules.names import names
from dexpi_kg.rules import default_rule_set
from dexpi_kg.ui.settings import (
    DEFAULT_MAX_UPLOAD_MB,
    ServerSettings,
    ServerStartError,
    default_work_dir,
)

DESCRIPTION = (
    "Build and analyse knowledge graphs from piping and instrumentation diagram files in the "
    "Data Exchange in the Process Industry (DEXPI) format: versions 1.3 and 1.4 in the Proteus "
    "Extensible Markup Language serialisation, and version 2.0 (2.0 and 2.0.1) in DEXPI XML."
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
    "and says so. In analyse, every input file that gives a graph also gets drawing.html, its "
    "drawing as its Proteus graphics or, for a DEXPI XML file (DEXPI 2.0), its Diagram describe "
    "it, with the element of a finding highlighted, and view.html, "
    "the drawing and the graph page side by side; both are written beside the file's graph.html, "
    "and "
    "with --combined into drawings/<file>/ (one pair per file, linked to the one combined "
    "graph.html). report.html links each finding with a node to the graph, to the drawing and to "
    "the side-by-side view. --no-drawing (or drawing = false in the [output] table of the "
    "configuration file) leaves the two pages out. Beside them (in the same folder) goes "
    "source.html, the file's XML text with line numbers, opened at the lines of an element "
    "(#node=) or at #line=; report.html links each finding with a line to it ('show in XML'). "
    "The page holds a full copy of the input file's text; --no-source (or source = false in the "
    "[output] table) leaves it out. A file that gives no graph is not counted: with "
    "two input "
    "files of which one fails to read, the one graph goes straight into the output folder. "
    "findings.json and report.html are always in the output folder itself. Existing files with "
    "the same names are overwritten; other files already in the output folder are left in place. "
    "Nothing is ever written outside the output folder, and the tool refuses to write through a "
    "symbolic link that leaves the folder it writes to, through a symbolic link that points to "
    "nothing, or through a symbolic link at the name of a file it writes. The report names, "
    "the graph folders, the drawing pages and the XML source pages are checked before the first "
    "write, so a refusal there leaves no new "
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
            "--no-drawing",
            action="store_true",
            help="do not write the drawing page (drawing.html) and the side-by-side page "
            "(view.html) of each file, and leave the links to them out of report.html",
        )
        parser.add_argument(
            "--no-source",
            action="store_true",
            help="do not write the XML source page (source.html, a full copy of each input "
            "file's text with line numbers), and leave the links to it out of the other pages",
        )
        parser.add_argument(
            "--rules",
            choices=PACKS,
            metavar="PACK",
            help=f"rule pack, one of: {', '.join(PACKS)} (default: default)",
        )
        _add_my_rules(parser)
        parser.add_argument(
            "--known-causes",
            type=Path,
            metavar="FILE",
            help="YAML file that classifies causes of findings as defect, expected or "
            "unclassified, with a reason (and a source for expected); it explains and ranks "
            "findings in the report and never removes one (known_causes in the [causes] table "
            "of the configuration file)",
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


def _add_my_rules(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--my-rules",
        type=Path,
        metavar="FILE",
        help="YAML file with your own rules, which run beside the built-in ones; it can also "
        "switch built-in rules on or off (my_rules in the [rules] table of the configuration "
        "file). See docs/own-rules.md",
    )


def _add_own_rule_commands(commands: argparse._SubParsersAction[_Parser]) -> None:
    check = commands.add_parser(
        "check",
        help="check a file with your own rules and try it on drawings",
        description="Check a file with your own rules (docs/own-rules.md) and list every mistake "
        "with its line. With drawings, also show for each rule how many elements it looked at "
        "and what it found. The tests written in the file run as well. Nothing is written.",
        epilog="exit codes: 0 the file is valid and its tests pass; 1 a test failed or a drawing "
        "could not be read; 2 the file has mistakes.",
    )
    check.add_argument("file", type=Path, metavar="FILE", help="the rule file (YAML)")
    check.add_argument(
        "drawings", type=Path, nargs="*", metavar="DRAWING", help="DEXPI files to try the rules on"
    )
    names_parser = commands.add_parser(
        "names",
        help="search the class, property and link names that your own rules may use",
        description="List the names that a rule file may use, or only those that contain TEXT.",
    )
    names_parser.add_argument(
        "text",
        nargs="?",
        default="",
        metavar="TEXT",
        help="a part of the name, in any letter case (default: list every name)",
    )
    new = commands.add_parser(
        "new",
        help="write a commented example file to start your own rules from",
        description="Write a commented example rule file. An existing file is never overwritten.",
    )
    new.add_argument("file", type=Path, metavar="FILE", help="the file to create")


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
        "Neo4j import files), the interactive graph page (graph.html), and the drawing page "
        "(drawing.html), the side-by-side page (view.html) and the XML source page (source.html) "
        "of each file into the output folder. " + LAYOUT_HELP,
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
    rules_parser = commands.add_parser(
        "rules", help="show the rule catalogue, and check your own rules"
    )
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
    _add_my_rules(rules_list)
    _add_own_rule_commands(rules_commands)
    _add_serve(commands)
    return parser


SERVE_HELP = (
    "Start the local user interface: a small web server on this computer only (address "
    "127.0.0.1), with a home screen where you pick DEXPI files, choose the rule pack and see the "
    "report and the graph pages of each run in your browser. The server answers only requests "
    "addressed to 127.0.0.1 or localhost at its own port, changes nothing without the session "
    "token of its home page, serves only files inside the run folders, and sends nothing to "
    "another address. Each run is stored in <working folder>/runs/<date and time>-<random>/, "
    "with the uploaded files in input/, the outputs of the analyse command in out/ and a summary "
    "in run.json. Stop the server with Ctrl+C."
)


def _port(text: str) -> int:
    value = int(text)
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError(f"not a port number (0 to 65535): {text}")
    return value


def _megabytes(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1: {text}")
    return value


def _add_serve(commands: argparse._SubParsersAction[_Parser]) -> None:
    serve_parser = commands.add_parser(
        "serve",
        help="start the local user interface in the browser (a server on 127.0.0.1 only)",
        description=SERVE_HELP,
    )
    serve_parser.add_argument(
        "--port",
        type=_port,
        default=0,
        metavar="N",
        help="port to listen on at 127.0.0.1 (default: a free port chosen by the operating system)",
    )
    serve_parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        metavar="DIRECTORY",
        help="working folder for the runs (default: ~/.dexpi-kg, the folder .dexpi-kg in your "
        "home folder; never the current folder unless you name it here)",
    )
    serve_parser.add_argument(
        "--no-browser",
        action="store_true",
        help="do not open the browser; only print the address of the home screen",
    )
    serve_parser.add_argument(
        "--max-upload-mb",
        type=_megabytes,
        default=DEFAULT_MAX_UPLOAD_MB,
        metavar="N",
        help="largest upload accepted, in megabytes, for all files of one run together "
        f"(default: {DEFAULT_MAX_UPLOAD_MB})",
    )


def _serve(args: argparse.Namespace, *, stdout: TextIO) -> int:
    from dexpi_kg.ui.server import run_server

    settings = ServerSettings(
        work_dir=args.work_dir if args.work_dir is not None else default_work_dir(),
        port=args.port,
        open_browser=not args.no_browser,
        max_upload_bytes=args.max_upload_mb * 1024 * 1024,
    )
    return run_server(settings, stdout=stdout)


def _configuration(args: argparse.Namespace, *, with_rules: bool) -> Configuration:
    overrides = CommandLineOverrides(
        pack=getattr(args, "rules", None) if with_rules else None,
        fail_on=getattr(args, "fail_on", None),
        timestamp=False if getattr(args, "no_timestamp", False) else None,
        combined=True if getattr(args, "combined", False) else None,
        drawing=False if getattr(args, "no_drawing", False) else None,
        source=False if getattr(args, "no_source", False) else None,
        known_causes=getattr(args, "known_causes", None),
        my_rules=getattr(args, "my_rules", None),
    )
    return load_configuration(args.config, overrides)


def _run_analysis(args: argparse.Namespace, *, full: bool, stdout: TextIO, stderr: TextIO) -> int:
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
        f"{len(written)} output file(s) written to {args.out}.",
        file=stdout,
    )
    causes = result.report.get("causes", [])
    if full and causes:
        counts = dict.fromkeys(("defect", "unclassified", "expected"), 0)
        for cause in causes:
            counts[cause["classification"]] += 1
        print(
            f"The findings have {len(causes)} cause(s): defect {counts['defect']}, "
            f"unclassified {counts['unclassified']}, expected {counts['expected']} "
            "(see Causes in report.html).",
            file=stdout,
        )
    if not full:
        unread = sum(1 for f in result.files if f.graph is None)
        if unread:
            print(
                f"{unread} file(s) gave no knowledge graph; run analyse to see why.",
                file=stderr,
            )
    return result.exit_code(apply_fail_on=full)


def _rules_list(args: argparse.Namespace) -> int:
    config = load_configuration(
        args.config, CommandLineOverrides(pack=args.rules, my_rules=args.my_rules)
    )
    rule_set = default_rule_set()
    if config.rules.my_rules is not None:
        own = load_own_rules(config.rules.my_rules)
        config = with_built_in_changes(config, own)
        rule_set = with_own_rules(rule_set, own)
    rules = rule_set.catalogue
    implemented = rule_set.registry.ids()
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


def _rules_check(args: argparse.Namespace, *, stdout: TextIO) -> int:
    from dexpi_kg.ownrules.trial import run_tests, try_on

    def say(text: str) -> None:
        print(text, file=stdout)

    try:
        own = load_own_rules(args.file)
    except OwnRulesError as error:
        say(f"{args.file}: {len(error.problems)} mistake(s)")
        for problem in error.problems:
            say(f"  {problem}")
        return EXIT_USAGE
    say(
        f"{args.file}: valid; {len(own.rules)} own rule(s), "
        f"{len(own.built_in)} change(s) to built-in rules."
    )
    failed = False
    for drawing in args.drawings:
        trial = try_on(own.rules, drawing)
        say(f"\n{drawing}")
        if trial.problem is not None:
            failed = True
            say(f"  {trial.problem}")
        for rule in trial.rules:
            say(
                f"  {rule.rule.id} {rule.rule.title}: looked at {rule.looked_at}, "
                f"{rule.findings} finding(s)"
            )
            for note in rule.notes:
                say(f"    note: {note}")
            for message, line in rule.shown:
                say(f"    {'' if line is None else f'line {line}: '}{message}")
            if rule.findings > len(rule.shown):
                say(f"    and {rule.findings - len(rule.shown)} more")
    results = run_tests(own, args.file.resolve().parent)
    if results:
        say("\nTests in the file")
    for result in results:
        outcome = "passed" if result.passed else "FAILED"
        detail = result.problem or f"expected {result.expected}, found {result.found}"
        say(f"  {outcome}: {result.rule_id} on {result.file}: {detail}")
        failed = failed or not result.passed
    return EXIT_FINDINGS if failed else 0


def _rules_names(text: str, *, stdout: TextIO) -> int:
    known = names()
    wanted = text.lower()
    for heading, group in (
        ("Classes (for_each, to)", known.classes),
        ("Properties (property, unique)", dict.fromkeys(known.properties, "")),
        ("Links (link)", known.links),
    ):
        found = {name: note for name, note in group.items() if wanted in name.lower()}
        print(f"{heading}: {len(found)}", file=stdout)
        for name, note in found.items():
            print(f"  {name}{f'  {note}' if note else ''}", file=stdout)
    return 0


def _rules_new(path: Path, *, stdout: TextIO) -> int:
    try:
        with path.open("x", encoding="utf-8", newline="\n") as target:
            target.write(starter_text())
    except FileExistsError:
        raise ConfigurationError(f"{path} exists already; choose another name") from None
    except OSError as error:
        raise ConfigurationError(f"cannot write {path}: {error.strerror or error}") from error
    print(f"Wrote {path}. Edit it, then run: dexpi-kg rules check {path}", file=stdout)
    return 0


def _rules(args: argparse.Namespace, *, stdout: TextIO) -> int:
    if args.rules_command == "check":
        return _rules_check(args, stdout=stdout)
    if args.rules_command == "names":
        return _rules_names(args.text, stdout=stdout)
    if args.rules_command == "new":
        return _rules_new(args.file, stdout=stdout)
    return _rules_list(args)


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Run the command line and return the exit code.

    ``stdout`` and ``stderr`` replace the standard streams for the messages of the commands (the
    local user interface runs ``analyse`` through this function and keeps its messages per run);
    ``--help`` and ``--version`` still print to the standard output.
    """
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.command is None:
            parser.print_help()
            return 0
        if args.command == "rules":
            return _rules(args, stdout=out)
        if args.command == "serve":
            return _serve(args, stdout=out)
        return _run_analysis(args, full=args.command == "analyse", stdout=out, stderr=err)
    except UsageError as error:
        print(f"dexpi-kg: error: {error}", file=err)
        return EXIT_USAGE
    except (
        ConfigurationError,
        FileNotFoundError,
        NotADirectoryError,
        OutputDirectoryError,
        UnsafePathError,
        ServerStartError,
    ) as error:
        print(f"dexpi-kg: error: {error}", file=err)
        return EXIT_USAGE
    except Exception as error:
        print(
            f"dexpi-kg: internal error: {type(error).__name__}: {error}. "
            "Please report this defect.",
            file=err,
        )
        return EXIT_INTERNAL
