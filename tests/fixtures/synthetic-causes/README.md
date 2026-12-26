# Synthetic fixtures for finding causes

Two sheets of one invented plant, each as DEXPI 1.3 (Proteus, `dexpi-1.3/`) and as DEXPI 2.0.1 (DEXPI XML,
`dexpi-2.0.1/`), from one invented exporting tool (`Synthetic exporter` 3.1). They are written by
`tests/causes/cause_sheets.py` (`.venv/bin/python tests/causes/cause_sheets.py` rewrites them;
`tests/causes/test_cause_outputs.py::test_fixtures_are_current` checks that they are current). Decision
record 0013 describes the causes; nothing here comes from a real plant.

Each sheet holds the three patterns the causes group:

| Pattern | Findings per sheet | Cause |
|---|---|---|
| `MetaData` with a drawing number but no revision number and no drawing name | 1 META-FAIR-002 | one cause for all sheets of the tool |
| Signal lines without a logical end whose open end lies next to the supply text `A/S` or `HS-70 psig` | 2 DEXPI-CONF-035 | one `expected` cause (recogniser `instrument-supply`, ANSI/ISA-5.1-2009 Table 5.3.2) |
| A signal line without a logical end next to the text `FO`, which is not a supply text | 1 DEXPI-CONF-035 | one `unclassified` cause |
| Piping segments with only a start (2) and with only an end (1) | 3 DEXPI-CONF-031 | two causes, `missingEnd` `end` and `start`, the same for `FromID`/`ToID` and `SourceItem`/`TargetItem` |

The two versions give the same cause identifiers for these patterns. All sheets also give META-FAIR-003 and
META-FAIR-013 findings, and the DEXPI 1.3 sheets give META-FAIR-004 findings, a rule that does not apply to
DEXPI 2.0 files. The sheets are valid against the schemas of their versions, so they give no other findings.
