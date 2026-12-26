# 0015. Own rules: a rule file that users write without Python

- Status: proposed (the user approved the design on 2026-12-26; review with the change that builds it)
- Date: 2026-12-26
- Deciders: the project author; user (the request of 2026-12-26: easier for a user to edit the rules, and more modular)

## Context

A new rule needed a catalogue entry and a Python function. Users could only switch rules on or off,
change a severity and set parameters. Many wanted checks are company conventions (tag patterns, piping
classes), which the catalogue leaves out on purpose: a catalogue rule reports what is wrong in every
DEXPI drawing.

People will exchange rule files, so a file from someone else must be safe to use.

## Options considered

- **A. Python plug-ins.** Can express everything, but a shared file is a program with the user's rights, and the user must
  write Python.
- **B. A query language** (SPARQL, Cypher). Powerful, but hard to learn, needs an engine, and one query can run without end.
- **C. A small declarative file.** Expresses less; easy to read, check and explain, and safe to share.

## Decision

Option C.

1. **One YAML file** holds the rules and the changes to built-in rules. The guide is `docs/own-rules.md`.
   All scalars are read as text, so `010` and `no` keep their spelling. Size (256 kB), rules (500), depth (24)
   and parts (50 000) are bounded, and anchors and aliases are refused.
2. **Names are those of DEXPI.** Classes, properties and links are checked against the class tables and the
   knowledge graph schema. An unknown name is a mistake with a suggestion, not a rule that silently
   finds nothing. `custom_property` is the one unchecked name.
3. **The rules join the engine as ordinary rules** (`with_own_rules`) on the knowledge graph layer, so
   error isolation, locations, ordering and the views work as for every other rule. A rule gives at most 1000
   findings per file and then says how many are left out.
4. **Patterns have our own small matcher** (`ownrules/patterns.py`), whose time grows linearly with the
   text. The standard library's `re` backtracks: `(a+)+b` took 6 seconds on 27 letters. The matcher reads
   the common part of the `re` syntax, refuses the rest with a message, and bounds the size of a pattern.
   The first version used `google-re2`. It has no ready-made package for macOS 12, and compiling it
   failed there, so the analyser could not be installed (found by the user on 2026-12-26). Making it optional, with `re` as
   the fallback, was rejected: the same rule file could then behave differently on two computers, and limits
   on length and nesting do not make `re` safe (`(a+)+b` is short and shallow). A rule file cannot set
   the pattern parameters of built-in rules, which use `re`.
5. **Findings are marked `own`**, as category and kind (findings schema 1.5.0). The `own` counts appear only when
   there are such findings, so that a run without a rule file changes in nothing but the schema version. All
   findings of one own rule in files of one originating system form one cause. The effective configuration records the file's name, SHA-256,
   rules and built-in changes, only when a file is used. The packs and `disable_kinds` do not affect own rules.
6. **The app keeps one rule file** in its working folder. The Rules page edits, checks and tries it; each run keeps a copy.
   Saving, trying and removing need the session token and the server's own origin, like uploads.
   A file with mistakes is refused and the earlier one stays.
7. **Precedence:** command line, configuration file, rule file, defaults.

## Consequences

- Users write and exchange rules without Python; what the format cannot express is listed in the guide.
- No new dependency. We maintain about 300 lines of pattern code, tested against `re` on fixed and random patterns.
- The format has a version number. A later version may add keys; `version: 1` files must keep their meaning.
- A rule file with many rules on a very large drawing takes time in proportion to both.
- The names come from the DEXPI 1.3 and 1.4 class tables and the graph schema. A class or property that
  exists only in DEXPI 2.0 can be named only if the graph schema has it.

## Verification

`tests/ownrules/` (format, limits, evaluation, guide examples), `tests/ui/test_rules_page.py`,
`tests/cli/test_own_rules_cli.py`.
