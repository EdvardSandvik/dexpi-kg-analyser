# 0013. Finding causes: grouping, classification and a stable cause identifier

- Status: proposed (the author's design, for the user's review with the change that builds it)
- Date: 2026-12-22
- Deciders: the project author; user (the request of 2026-12-22 and its requirement that grouping works alike for DEXPI 1.3, 1.4 and 2.0)

## Context

A reviewer reads the findings one by one, but many findings share one cause. On converted
industrial P&IDs (not distributed with the project) one export defect produced one finding per sheet,
signal lines that end at an instrument supply gave one finding per line although ISA-5.1 draws them
so, and one-ended segments fell into a few patterns: a handful of causes behind many findings. The
public examples show the same shape: 94 findings on the 36 public files, 36 of them from
one rule that reports one missing item per file.

The user asked on 2026-12-22 for the causes first in the report, each with a count, an explanation
and a classification, and the findings under it; and that the grouping works the same for DEXPI 1.3,
1.4 and 2.0 files and for runs that mix them.

Constraints from the earlier records:

- Record 0009: the findings JSON is an interface with a versioned schema; `findingId` is stable and
  hashed from the rule and the location; the outputs are byte-identical for the same input.
- Record 0011: findings are deterministic and come only from the catalogue rules and the reserved
  identifiers; rule implementations are frozen unless a later change is justified.
- Record 0012: the drawing model (`src/dexpi_kg/drawing/model.py`) is filled by both the Proteus
  graphics reader and, since its amendment of 2026-12-20, the DEXPI 2.0 Diagram reader; the drawing
  unit of a file cannot be trusted.
- The evidence of a rule names the pattern (which end is missing) but often also one element (an
  identifier, an IRI, a tag), and a few evidence values depend on the serialisation: DEXPI-CONF-031
  names the missing end `FromID` or `ToID` in Proteus and `SourceItem` or `TargetItem` in DEXPI XML,
  and DEXPI-CONF-035 records `drawnConnection`, which only Proteus has.

## Options considered

**Grouping key**

- A. The rule alone. Too coarse: "missing start" and "missing end" become one cause, and so do two
  exporting tools.
- B. The rule and the whole evidence. Too fine: an evidence field that names one element makes every
  finding its own cause (DEXPI-CONF-031 `value`, META-FAIR-013 `datasets`).
- C. The rule, the originating system of the file, and the evidence fields the rule declares as its
  pattern, normalised to version-neutral values, plus what a recogniser found. **Chosen.**
- D. A cause across rules (one defect that two rules see). Not chosen now: it needs knowledge of how
  rules relate that the catalogue does not hold; see Consequences.

**Where the pattern is declared**

- A. In `rules/catalogue.yaml`, a `cause` block per rule. The catalogue is the source of truth for what
  a rule checks; a change to it bumps the catalogue version, and a second branch is changing the rules
  for DEXPI 2.0 at the same time.
- B. In code, a table per rule. Hidden from the documentation and the reviewers of rules.
- C. In a companion file `rules/causes.yaml` with its own schema, read beside the catalogue. **Chosen**
  (decision 3).

**How "expected" is known**

- A. Only from the user (a known-causes file). Every user must rediscover what a public standard says.
- B. Only built-in recognisers. A project convention can never be stated.
- C. Both; the user's entry wins. **Chosen.**

**What a classification does to the finding**

- A. An expected cause suppresses its findings. Rejected: the analyser would hide findings on the
  strength of a heuristic, and the user asked that findings stay.
- B. A classification explains and ranks; every finding stays, with its severity, in the findings list
  and in every count. **Chosen.**

## Decision

1. **Signature.** The cause of a finding is identified by its signature, a JSON object with exactly
   four members:
   - `ruleId`: the finding's rule (a cause never spans rules);
   - `origin`: the originating system of the finding's file, `system`, `vendor` and `version`, from
     the DEXPI model header of the canonical model (absent values left out; `{}` at `run:` and for a
     file without a model);
   - `evidence`: the evidence fields the rule's declaration lists, after its `rename` table (a field
     that the other serialisation names otherwise fills one signature field), each value mapped
     through the declaration's `normalise` table (element by element in a list); all evidence fields
     when the rule is not declared;
   - `recognised`: what a built-in recogniser found about the finding, for example
     `{"openEnd": "instrument-supply"}`; `{}` when nothing was recognised.

   The three grouping keys the user named are cases of this one rule: the same rule and the same
   evidence pattern; the same rule across files whose condition is file-level (a rule with emission
   `per-file`, or one finding per header element), from the same tool, which the origin member
   separates; and the declared cause pattern (decision 3). The signature never holds the file path,
   the DEXPI version, the rule version, the severity or a finding identifier. Two exporting tools, or
   two versions of one tool, give two causes: they are two places to fix.
2. **Version coverage.** Signatures are built from the version-neutral finding and canonical model:
   the origin comes from `DexpiModel` (Proteus `PlantInformation@OriginatingSystem…`, DEXPI XML
   `OriginatingSystemName`, `…VendorName`, `…Version`), and a recogniser that needs the drawing uses
   the shared drawing model. Where a rule's evidence differs by serialisation the declaration
   normalises it (DEXPI-CONF-031 and -022/-023: `FromID`/`SourceItem` to `start`, `ToID`/`TargetItem`
   to `end`), renames it (DEXPI-CONF-030: `referenceAttribute` in Proteus and `property` in DEXPI
   XML both fill `reference`) or leaves the field out (DEXPI-CONF-035 `drawnConnection`,
   DEXPI-CONF-020 `proteusName`). A DEXPI 1.3 or 1.4 file and its DEXPI 2.0 conversion therefore give the same cause
   for the same pattern, and a run that mixes them puts both into one cause. A rule that applies to
   one version only gives causes for that version only. Tested on one synthetic sheet pair written
   in both formats (`tests/fixtures/synthetic-causes/`) and on a mixed run.
3. **Declarations.** `rules/causes.yaml` (schema `rules/causes.schema.json`, packaged like the
   catalogue) lists, per rule, `signature` (evidence field names), optional `rename` and `normalise`
   tables and optional `recognisers`, and defines the built-in recognisers with their
   classification, reason and source. A field is left out of a signature when it names one element
   or depends on the serialisation, and so is a count or size of one element or one file (a degree,
   a component count, a ratio), unless the count is the pattern itself (no CONNECTED_TO link, no
   plant item, no label). Every rule named is a catalogue rule or a reserved identifier (test). A
   test runs the positive fixture of every rule and fails when a rule whose evidence names or counts
   one element (a field of a fixed list of such names, or a value that is a `#id`, the finding's
   element identifier or an instance IRI) has no declaration, or keeps such a field in its
   signature. The file
   describes the report, not what a rule checks: changing it changes no finding, no `findingId` and
   no catalogue version. It can be folded into the catalogue later (Consequences).
4. **Cause identifier.** `causeId` is `C-` followed by the first 16 hexadecimal characters of the
   SHA-256 digest of the UTF-8 text of the signature as canonical JSON (keys sorted, separators `,`
   and `:` without spaces, non-ASCII characters as they are). It is the same in every run, in every
   file and in every DEXPI version for the same pattern from the same tool, so a cause can be
   tracked across runs, compared between sheets, and named in a known-causes file. A change to a
   rule's declaration changes the identifiers of that rule's causes; such a change is recorded in
   the changelog.
5. **Classification.** A cause is `defect` (an export or model defect), `expected` (an allowed or
   explained situation, always with a reason and a cited source) or `unclassified` (the default).
   The first matching entry of the user's known-causes file decides; else a built-in recogniser that
   found the situation; else `unclassified`. The known-causes file is YAML (schema
   `src/dexpi_kg/schemas/known-causes.schema.json`), given with `--known-causes FILE` or
   `known_causes` in the `[causes]` table of the configuration file. An entry gives `cause_id` or
   `rule`, optionally `evidence`, `origin` and `recognised` members that must equal the signature's,
   a `classification`, a `reason`, and a `source` (required for `expected`); `supply_texts` adds
   texts to the recogniser of decision 6. A value matches only a value of the same type (`true` is
   not `1`); a decimal number is refused, because no evidence holds one. A malformed file is a configuration error (exit code 2).
   Its path (redacted) and the SHA-256 of its bytes enter the effective configuration and so
   `configHash`; without the file the configuration and its hash are unchanged.
6. **Built-in recogniser `instrument-supply`.** ISA-5.1 draws the power supply of an instrument as a
   line that ends at the instrument, marked with the supply's abbreviation; its source is not on the
   P&ID (ANSI/ISA-5.1-2009, clause 5.3.3 note 1 and Table 5.3.2 rows 1 to 3: IA, which may be replaced
   by PA, NS or GS; ES; HS; the supply pressure or voltage may follow, `HS-70 psig`). Such a line has
   no logical start or end, so DEXPI-CONF-035 reports it. The recogniser, declared for DEXPI-CONF-035,
   takes the end points of the line's drawn polylines that only one polyline has, and every text of
   the drawing; an end is next to a supply text when its distance to the text's box is at most twice
   the text's height (relative, because the drawing unit cannot be trusted). A text is a supply text
   when its first word, upper-cased, without `/` and `.`, is one of IA, PA, NS, GS, ES, HS, or AS, SS,
   WS, the forms of the 1984 edition (`isa-51-1984`, section 6.2), so `A/S` and `AS` count and
   `I/P` does not. When it finds one, the signature gets `recognised.openEnd = instrument-supply`, so
   these findings form their own cause, classified `expected` with the source. It reads the drawing
   only of files with such a finding, and only through the shared drawing model; it never changes a
   finding. Other supply spellings (`HYD/S`) are the user's to add (`supply_texts`): no public source
   for them was found. A user's text matches a drawn text as a whole (upper case, without `/` and
   `.`, words separated by one space), not by its first word. The supply texts and lines of a
   drawing are read once, and an end is compared only with the supply texts in its cell of a grid,
   so the recogniser takes linear time in the drawing.

   Narrowed in the review of 2026-12-26, because an `expected` cause ranks last and must not hold a
   real gap:
   - The first word alone is not enough. A built-in abbreviation counts when it is the whole text or
     is followed by a supply level, a number with a unit of pressure or voltage (`IA-7 barg`,
     `HS-70 psig`, `ES 24 V DC`). `AS BUILT`, `SS 316` and the tag `HS-101` do not count. A level
     without a unit (`AS-100`) looks like a tag and does not count either; a project that writes it so
     lists it in `supply_texts`.
   - A text that belongs to a `ProcessInstrumentationFunction` is the tag in its bubble (`HS` is a hand
     switch) and counts only when the user lists it.
   - Only the end that the finding names as missing is looked at: the open first point of the drawn
     line for the logical start, the open last point for the logical end. In the four public files with
     drawn signal lines, this order holds for the 13 of 17 lines whose ends can be told apart by the
     position of the connected objects. (Superseded below for lines whose connected object is drawn.)
   - A line that lacks both ends is not recognised: the instrument it supplies is missing too.

   Amended later on 2026-12-26: the connected object tells the drawn ends apart, not the drawing
   order. The missing end is the open end away from the object at the line's other logical end, when
   that object has geometry of its own and one drawn end is at most half as far from it as the other.
   Otherwise the drawing order decides, as before.
   - Why: the drawing order holds for every signal line of the public 1.3 and 2.0 files that can be
     judged, but not for every exporting tool. In the DEXPI 1.2 examples of `gl-ttc`, exported from
     several CAD tools, 60 drawn lines have a connected object with geometry of its own; 13 of them
     (6 different lines, repeated in several exports) are drawn from their logical end to their
     start. All 13 are Smart P&ID exports, 13 of the 42 judged there; none of the 18 others is
     reversed.
   - Limits: none of these files holds a supply text, so the effect on real supply lines is not
     measured. For an object without geometry of its own (an actuating function is shown at its
     parent), the drawing order still decides, and a line drawn backwards is then judged at the wrong
     end.
7. **Output.** The findings JSON gets the section `causes` and each kept finding the member
   `causeId` (findings schema 1.4.0, a MINOR change: both are optional in the schema and always
   written by this version). A cause holds `causeId`, `ruleId`, `title`, `signature`,
   `classification`, `classifiedBy` (`knownCauses` or `recogniser`, absent when unclassified),
   `reason`, `source`, `knownCauseEntry`, `recogniser`, `explanation` (a sentence built from the
   signature), `severity` (of the most severe member), `count`, `files` and `findingIds` (in the
   order of the findings list). Causes are ordered by classification (`defect`, `unclassified`,
   `expected`), severity, count (most first), rule and identifier. `report.html` shows a Causes
   section after the summary and before the files and the flat list, which stays as it was: per cause
   the count, a classification badge and the explanation, and, when expanded, the reason, the source
   and its findings with the same links as in the list (Report, Graph, Drawing, Side by side, XML).
   Each finding in the list names its cause. `graph.html` shows the cause of a finding in the node
   panel. The Turtle, GraphML and Neo4j exports carry no findings (record 0009), so they do not change.
8. **Interaction.** Severity, the `--fail-on` threshold, the exit code, the rule packs, the per-rule
   overrides, the summary counts and the order of the findings do not depend on causes. Suppressed
   findings (record 0011, section 9) belong to no cause. There are no baselines of findings in the
   project; the stable `causeId` is the handle a later baseline would use. In a multi-file run a cause
   spans files; with `--combined` nothing changes, because causes are computed from the findings,
   not from a graph.

## Consequences

- A reviewer reads a handful of causes instead of a hundred findings, and the expected ones come last
  with their reason and source; nothing is hidden, and the counts stay those of the findings.
- The declarations are a second file that a rule author must keep in step: a new rule whose evidence
  names an element should be declared, or every finding becomes its own cause. A test checks that
  every declared rule exists; it cannot check that a new rule is declared. After the DEXPI 2.0 rule
  branch is merged, the declarations could move into the catalogue as an optional `cause` block.
- The recogniser is a heuristic on the drawing: a supply text that happens to lie next to another
  open line would explain that line too. It only classifies and ranks, the threshold is relative to
  the text, and the user can overrule any cause by its identifier.
- The drawing of a file with a DEXPI-CONF-035 finding is read once more for the recogniser.
- Causes across rules (option D) and a list of known-causes entries that matched nothing are left for
  later.

## Sources

- [isa-51-2009]: ANSI/ISA-5.1-2009, clause 5.3.3 note (1), Table 5.3.2 rows 1 to 3, p. 46 (in
  `docs/sources.md`).
- [isa-51-1984]: ISA-5.1-1984 (R1992), section 6.2, p. 28, the supply abbreviations AS, SS and WS,
  read on 2026-12-26 (in `docs/sources.md`). The 2009 Table 5.3.2 does not list them, and
  Table 5.2.2 of that edition uses `WS` for "weigh scale", so a `WS` text next to an open line end
  can mean something else.
- Records 0009 (output formats), 0011 (rule engine), 0012 (drawing view; amendment of 2026-12-20).
- `rules/README.md` (the DEXPI 2.0 audit of the rules); `rules/causes.yaml`.
