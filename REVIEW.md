# Review guidance

For anyone reviewing a pull request here, the automated Claude review included. The analyser reads
DEXPI P&ID files, which may come from someone else, and writes a knowledge graph, findings and HTML
pages. Flag a change only when it breaks one of the points below or is a real bug.

## Vulnerabilities: never in public

Do not describe a suspected vulnerability in a pull request comment, review or issue: no exploit, no
payload, no affected line explained. Write only "possible security issue, maintainer please check
privately" on the line concerned. Details go through private vulnerability reporting, as
[SECURITY.md](SECURITY.md) says.

## What matters

1. **Safe XML parsing (ADR 0008).** Every XML parse goes through the factory in
   `src/dexpi_kg/readers/xmlsafe.py`: `resolve_entities=False`, `no_network=True`, `load_dtd=False`,
   `dtd_validation=False`, `huge_tree=False`. Flag any other `etree.XMLParser`, `etree.parse`,
   `etree.fromstring`, `xml.etree`, `xml.dom` or `xml.sax` use on file content, a parser option
   loosened, XSDs loaded from anywhere but local files, and changes that weaken the guards
   `max_file_bytes` and `max_depth` (`src/dexpi_kg/config/model.py`). Malformed input must give a
   finding, never a crash.
2. **No network access from the analyser.** No HTTP client, socket or URL fetch in `src/`; no
   external script, style or font in a generated page (the viewer libraries are vendored). Downloads
   belong to `scripts/` only (`make xsd`, `make viz-vendor`), each checked against its lock file.
3. **HTML outputs escape file content.** Every name, attribute and text taken from a file goes through
   `html.escape(quote=True)` (or `xml.sax.saxutils.escape`/`quoteattr` in SVG and GraphML); JSON
   embedded in a page escapes `</`. Flag f-strings or concatenation that put file content into HTML
   or SVG unescaped, `innerHTML` with file data in the page scripts, and new inline scripts that the
   Content-Security-Policy hash would not cover.
4. **The local UI server (`src/dexpi_kg/ui/security.py`, ADR 0012).** Bound to `127.0.0.1` only;
   `host_allowed` on every request; every state-changing request needs `token_matches` (constant
   time) and `origin_allowed`; served files only through `split_request_path` and `resolve_inside`;
   the upload size limit stays enforced. A new route or handler that skips one of these is a finding.
   Outputs are written only through `src/dexpi_kg/export/safe_write.py`.
5. **Rules need a cited source and a catalogue version.** A new or changed rule in
   `rules/catalogue.yaml` needs its sources, a positive and a negative fixture, and a bump of the
   rule's `version` and of `catalogue_version`, with a CHANGELOG entry.
6. **Schema versions.** A change to the shape of the knowledge graph schema
   (`src/dexpi_kg/schema/kg_schema.yaml`), `findings.json` or another versioned output needs a
   version bump (SemVer: MAJOR for removed or renamed fields, MINOR for added ones) and a CHANGELOG
   note on what changes for an existing consumer.
7. **Determinism and goldens.** Identical input gives byte-identical output under `--no-timestamp`:
   sorted iteration, no `set` or dict order leaking into output, no wall-clock time, randomness or
   absolute paths. A golden file changed in the diff needs a stated reason in the pull request or
   CHANGELOG.
8. **Types and tests.** `mypy --strict` passes without new `Any`, `cast` or `# type: ignore` that are
   not explained; new behaviour has tests; coverage stays at or above 90 %.
9. **No private or industrial data.** Fixtures are synthetic or from the public DEXPI examples (with
   their licence). Flag a fixture, golden, screenshot or doc that looks like a real plant's P&ID,
   tag list, company name or internal path.
10. **Dependencies.** A new runtime dependency needs an ADR and an entry in `docs/licenses.md`, and
    no AGPL licence. Workflow actions are pinned to full commit SHAs.

## What not to flag

- Formatting, import order, naming style and line length: ruff checks them in CI.
- Type errors that mypy reports: CI runs it.
- Wording of docs, unless it is wrong.
- Byte changes in `tests/fixtures/public/`, `tests/fixtures/broken/` and `vendor/` that the
  pull request says come from upstream; these stay byte-identical to their source.
