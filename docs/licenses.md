# Licenses

## Project

Apache-2.0 (see `LICENSE`).

## Runtime dependencies

Installed in Phase 3 (brief 033; versions in `uv.lock`, licences read from the installed package metadata on 2026-10-08):

| Package | Version | Licence | Notes |
|---|---|---|---|
| lxml | 6.1.3 | BSD-3-Clause | ADR-0008. The wheel bundles libxml2 2.14.6 |
| PyYAML | 6.0.3 | MIT | Needed at runtime by the schema and catalogue loaders (review 025 m12) |
| networkx | 3.6.1 | BSD-3-Clause | ADR-0004 section 7 adopts it. Constraint `>=3.4,<3.7` |
| google-re2 | 1.1.20251105 | BSD-3-Clause | ADR-0014. Patterns of own rules; the wheel bundles RE2 (BSD-3-Clause) and Abseil (Apache-2.0). Added 2026-12-26 |

The configuration format is TOML read with the standard-library `tomllib` (no dependency).

Checked against `pyproject.toml` and `uv.lock` on 2026-10-20 (brief 095): lxml, PyYAML and networkx were the only
runtime dependencies then, at the versions above; google-re2 was added on 2026-12-26. The components of Phase 7 add none: the drawing renderer (`drawing/`) and
the XML source view (`source/`) are our own code, and the local user interface (`ui/`, `dexpi-kg serve`) uses
`http.server` from the Python standard library (record 0012, decision 3; source key `python-http-server`).

## Development dependencies

All of these are dev-only and not redistributed with the package. Licenses were read from the
installed package metadata (`License-Expression` or the trove classifiers) on 2026-10-07. Versions
are pinned in `uv.lock`. The table was checked against every package of `uv.lock` on 2026-10-20 (brief 095), and the
three missing rows (colorama, tomli, types-networkx) were added. MPL-2.0 (hypothesis, pathspec) is file-level copyleft and acceptable for
dev tooling.

| Package | Version | License |
|---|---|---|
| ast-serialize | 0.12.1 | MIT |
| attrs | 26.1.0 | MIT (dependency of jsonschema) |
| beautifulsoup4 | 4.15.0 | MIT (dependency of types-lxml) |
| cfgv | 3.5.0 | MIT |
| colorama | 0.4.6 | BSD-3-Clause (dependency of pytest on Windows only; not installed on other systems. Licence from PyPI JSON metadata and README, read 2026-10-20) |
| coverage | 7.16.2 | Apache-2.0 |
| cssselect | 1.5.0 | BSD-3-Clause (dependency of types-lxml) |
| distlib | 0.4.3 | PSF |
| filelock | 4.0.12 | MIT |
| hatchling (build) | (build-time) | MIT |
| hypothesis | 6.168.5 | MPL-2.0 |
| identify | 2.6.20 | MIT |
| iniconfig | 2.3.1 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT (dependency of jsonschema) |
| librt | 0.16.0 | MIT |
| mypy | 2.4.0 | MIT |
| mypy-extensions | 1.1.0 | MIT |
| nodeenv | 1.11.0 | BSD |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| pathspec | 1.1.1 | MPL-2.0 |
| platformdirs | 4.12.3 | MIT |
| pluggy | 1.6.0 | MIT |
| pre-commit | 4.6.2 | MIT |
| pygments | 2.21.0 | BSD-2-Clause |
| pyparsing | 3.3.3 | MIT (dependency of rdflib) |
| pytest | 9.1.1 | MIT |
| pytest-cov | 7.1.0 | MIT |
| python-discovery | 1.6.1 | MIT |
| rdflib | 7.6.0 | BSD-3-Clause |
| referencing | 0.37.0 | MIT (dependency of jsonschema) |
| rpds-py | 2026.9.1 | MIT (dependency of jsonschema) |
| pyyaml | 6.0.3 | MIT |
| ruff | 0.16.10 | MIT |
| sortedcontainers | 2.4.0 | Apache-2.0 |
| tomli | 2.5.0 | MIT (dependency of coverage on Python 3.11 only; `License-Expression` from PyPI JSON metadata, read 2026-10-20) |
| soupsieve | 2.10 | MIT (dependency of beautifulsoup4) |
| types-html5lib | 1.1.11.20260518 | Apache-2.0 (dependency of types-lxml) |
| types-lxml | 2026.2.16 | Apache-2.0 |
| types-networkx | 3.6.1.20261006 | Apache-2.0 (installed package metadata, read 2026-10-20) |
| types-pyyaml | 6.0.12.20260906 | Apache-2.0 |
| types-webencodings | 0.6.0.20260907 | Apache-2.0 (dependency of types-html5lib) |
| typing-extensions | 4.16.0 | PSF-2.0 |
| virtualenv | 21.14.5 | MIT |

## Dependency decisions (Phase 2) and their installation (Phase 3)

All rows below with scope runtime or dev, except the ones marked not adopted, were installed in Phase 3 (brief 033) and are now in `pyproject.toml` and `uv.lock`; the decisions are in architecture decision records 0004, 0008, 0009 and 0010 (all accepted at the Phase 2 gate). Licences are from PyPI JSON metadata read on 2026-10-07 (the installed versions are listed in the tables above and agree) and, for networkx, from the 3.6.1 wheel metadata. Sources: handoffs 020 and 021. No restrictive-licence dependency is proposed.

| Package | Version | Licence | Scope | Purpose and notes |
|---|---|---|---|---|
| lxml | 6.1.3 | BSD-3-Clause | runtime | Safe parse, line numbers, XPath, XSD validation (ADR-0008) |
| types-lxml | 2026.2.16 | Apache-2.0 | dev | Stubs for `mypy --strict` (alternative `lxml-stubs` 0.5.1, Apache classifier) |
| PyYAML | 6.0.3 | MIT | runtime | Loads the spec YAML, KG schema and rule catalogue (review 025 m12; moved from dev to runtime) |
| jsonschema | 4.26.0 | MIT | dev | Validate findings JSON and SARIF in tests. Dependencies attrs 26.1.0, referencing 0.37.0, rpds-py 2026.9.1, jsonschema-specifications 2025.9.1, all MIT |
| rdflib | 7.6.0 | BSD-3-Clause | dev | Parse generated Turtle in tests (FR-EXP-001); kept out of the runtime (Turtle is hand-written). Dependency pyparsing 3.3.3 (MIT) |
| networkx | `>=3.4,<3.7` (cap below 3.7) | BSD-3-Clause | runtime (ADR-0004 section 7 adopts it for the in-memory KG; review 025 m12) | Version cap: networkx 3.7 needs Python 3.12 or newer, and the project supports an older Python floor (ADR-0009) |

Considered and not adopted: rustworkx 0.18.1 (Apache-2.0; fallback inside `kg/` only if `make bench` fails), xmlschema 4.3.2 and elementpath 5.1.4 (MIT), defusedxml 0.7.1 (PSF), pydexpi 1.2.0 (AGPL-3.0, rejected; open question OQ-7 in `docs/requirements.md`).

SARIF schema (user decision 2026-10-08): the OASIS SARIF JSON schema (`sarif-schema-2.1.0.json`) has unchecked licence terms, so it was to be fetched in tests and not vendored. SARIF output (FR-EXP-006, a "should") is not built in version 1, so the schema is neither fetched nor stored.

### Vendored assets

Vendored JavaScript, inlined into the single-file offline page `graph.html` (decision record 0010, amended 2026-10-11 and, for the force-directed layout fcose, 2026-10-12). Licences from the package metadata of the npm registry and the `LICENSE` file of each tarball, checked 2026-10-11. The files are fetched once by `make viz-vendor` (`scripts/fetch_viz_vendor.py`; versions, tarball integrity values and file hashes are pinned in `scripts/viz_vendor.lock.json`). The test `tests/viz/test_vendor.py` checks that every file in `src/dexpi_kg/viz/vendor/` has a row here and that its SHA-256 matches. Total size of the folder: about 0.8 megabytes.

| File | Package | Version | Licence | Source (npm registry tarball, member) | Use | SHA-256 |
|---|---|---|---|---|---|---|
| `src/dexpi_kg/viz/vendor/cytoscape.min.js` | cytoscape | 3.34.3 | MIT | https://registry.npmjs.org/cytoscape/-/cytoscape-3.34.3.tgz (`dist/cytoscape.min.js`) | minified script, inlined into graph.html | `5f3b5b529546d5af1fc5628590af033b74511a5b6f789f5f4682845863228b91` |
| `src/dexpi_kg/viz/vendor/cytoscape.LICENSE` | cytoscape | 3.34.3 | MIT | https://registry.npmjs.org/cytoscape/-/cytoscape-3.34.3.tgz (`LICENSE`) | licence text | `eb319c6e6f233607f71e8e2f450391751883cfc0eeb3ca7ef574c13d1d9c2203` |
| `src/dexpi_kg/viz/vendor/cytoscape-dagre.min.js` | cytoscape-dagre | 4.0.1 | MIT | https://registry.npmjs.org/cytoscape-dagre/-/cytoscape-dagre-4.0.1.tgz (`dist/cytoscape-dagre.min.js`) | minified script, inlined into graph.html | `ec671a41d2bfcac580352e2997797793949e3489cecaf347fc48670d4bd456b0` |
| `src/dexpi_kg/viz/vendor/cytoscape-dagre.LICENSE` | cytoscape-dagre | 4.0.1 | MIT | https://registry.npmjs.org/cytoscape-dagre/-/cytoscape-dagre-4.0.1.tgz (`LICENSE`) | licence text | `c8f8d9008103872d6686927c1646c9267726c1f1c44a8f625399325b6d190837` |
| `src/dexpi_kg/viz/vendor/dagre.LICENSE` | @dagrejs/dagre | 3.0.0 | MIT | https://registry.npmjs.org/@dagrejs/dagre/-/dagre-3.0.0.tgz (`LICENSE`) | licence text | `6a349742a6cb219d5a2fc8d0844f6d89a6efc62e20c664450d884fc7ff2d6015` |
| `src/dexpi_kg/viz/vendor/cytoscape-fcose.js` | cytoscape-fcose | 2.2.0 | MIT | https://registry.npmjs.org/cytoscape-fcose/-/cytoscape-fcose-2.2.0.tgz (`cytoscape-fcose.js`) | script (not minified upstream), inlined into graph.html | `4b1cab218d74996aa59cd8473f9239cc6398b8c1774d84d7e59ad9a68959cb57` |
| `src/dexpi_kg/viz/vendor/cytoscape-fcose.LICENSE` | cytoscape-fcose | 2.2.0 | MIT | https://registry.npmjs.org/cytoscape-fcose/-/cytoscape-fcose-2.2.0.tgz (`LICENSE`) | licence text | `2837634f403949215760fcdd2fa1ed0c64875d02099ecc8318c704b852f1421d` |
| `src/dexpi_kg/viz/vendor/cose-base.js` | cose-base | 2.2.0 | MIT | https://registry.npmjs.org/cose-base/-/cose-base-2.2.0.tgz (`cose-base.js`) | script (not minified upstream), inlined into graph.html | `7cae9509bd36235a63a85e71c8d9fa2cd0bc1d0c1ecc5b5a737976f39d040ddf` |
| `src/dexpi_kg/viz/vendor/cose-base.LICENSE` | cose-base | 2.2.0 | MIT | https://registry.npmjs.org/cose-base/-/cose-base-2.2.0.tgz (`LICENSE`) | licence text | `5fb3cf4a14c3c5af6e473a192df8bca10c77754e3a0c6492c79fb92a76a5478a` |
| `src/dexpi_kg/viz/vendor/layout-base.js` | layout-base | 2.0.1 | MIT | https://registry.npmjs.org/layout-base/-/layout-base-2.0.1.tgz (`layout-base.js`) | script (not minified upstream), inlined into graph.html | `ec15ab5df9af3f20708f4faab994accf91cda71848cd5bb10a23432cc50b6745` |
| `src/dexpi_kg/viz/vendor/layout-base.LICENSE` | layout-base | 2.0.1 | MIT | https://registry.npmjs.org/layout-base/-/layout-base-2.0.1.tgz (`LICENSE`) | licence text | `eabb762d8a95109a39c9be3247325529a5239a7aca327d909c3ccdc41f3a06bf` |

Notes:

- `cytoscape-dagre` 4.0.1 has no runtime dependency: its distribution file contains a built-in copy of the dagre layout code, and the copy reports its own version as `3.0.0` (read from the vendored file), which is `@dagrejs/dagre` 3.0.0. The separate `dagre` 0.8.5 package that the prototype notebook used is therefore not vendored. The `LICENSE` text of `@dagrejs/dagre` 3.0.0 is kept because the built-in copy is distributed in the page; the page carries all three notices in an HTML comment. (The built-in copy also contains its graph library; that is covered by the same MIT notice, UNVERIFIED for the graph library's own copyright line.)
- **Version banner of `cytoscape-dagre.min.js`.** The comment at the top of the vendored `cytoscape-dagre.min.js` says "cytoscape-dagre 4.0.0", although the file comes from the 4.0.1 tarball (its integrity value and SHA-256 match the lock file, so it is the published 4.0.1 file). The banner is the only place that says 4.0.0; the licence notice in `graph.html` names 4.0.1, the version of the tarball. Probable reason: the build configuration of cytoscape.js-dagre (`rollup.config.mjs`) writes the banner from `package.json` at build time, and in the upstream history the commit "Build for release" (`bb69d27`) comes before the version commit "4.0.1" (`6e8d437`), so the distribution file was built while `package.json` still said 4.0.0 (GitHub repository cytoscape/cytoscape.js-dagre, commit list and `rollup.config.mjs` on `master`, read 2026-10-12; source key `cytoscape-dagre`). That the published 4.0.1 file is byte-identical to the output of `bb69d27` was not checked (UNVERIFIED). The one other string "4.0.1" inside the file is a constant next to the graph library code of the built-in dagre copy, probably that library's own version (UNVERIFIED); it is not the banner. Handoff 065 open question 2 and brief 072 attributed the banner to Cytoscape.js; that is not the case: `cytoscape.min.js` reports its own version as "3.34.3", the tarball version (read from the vendored files, 2026-10-12).
- The tarball integrity values are in the lock file and equal the `dist.integrity` values published by the registry on 2026-10-11 (and, for `cytoscape-fcose`, `cose-base` and `layout-base`, on 2026-10-12).
- `cytoscape-fcose` 2.2.0 depends on `cose-base` ^2.2.0, which depends on `layout-base` ^2.0.0 (npm registry metadata, read 2026-10-12); all three are MIT; their licence files name iVis@Bilkent (iVis-at-Bilkent) as the copyright holder. Their distribution files are not minified (about 324 kilobytes together). They are used only by the clustered (force directed) view of the page (brief 070, amendment 3 of decision record 0010).

The drawing, side-by-side and XML source pages (`drawing.html`, `view.html`, `source.html`) carry no vendored code: their scripts and styles are our own (`src/dexpi_kg/drawing/templates/`, `src/dexpi_kg/source/templates/`, `src/dexpi_kg/viz/templates/navigation.js`). `view.html` shows `graph.html` in a frame, so the notices above apply to it through that page.

Rejected in ADR-0010: pyvis 0.3.2 (BSD), vis-network (Apache-2.0), sigma.js (MIT), graphology (MIT). Graphviz (EPL-2.0) is used only as an optional user-side `dot`, not bundled. There is no new Python runtime dependency for visualisation.

## Exports

User decision 2026-10-08 (FR-EXP-005): an export carries the tool licence (Apache-2.0) on the tool resource. A data licence is stated only when the user sets `export.dataLicense`; the tool does not assign one to the data. Exports built from CC BY 4.0 inputs remain subject to that licence's attribution terms, which is the user's responsibility.

Since Phase 7 the output folder also holds the input's own content in two forms: `drawing.html` and `view.html` draw the file's graphics, and `source.html` holds **a full copy of the input file's text** (record 0009, amendment of 2026-10-19). These pages carry the licence of the input file, not the tool's. Before sharing an output folder, check that the input may be shared, or write it with `--no-source` (and `--no-drawing`).

## Data and examples

| Item | License | Notes |
|---|---|---|
| An earlier, unpublished prototype notebook (another author) | Unknown; reuse of its code needs the author's permission or a stated license | Not in this repository; read as a design reference only, no code copied (decision record 0010, decision 7) |
| DEXPI 1.3 example P&IDs, 35 XML files in `tests/fixtures/public/dexpi-1.3/` | CC BY 4.0 (repo-wide `LICENSE` of gitlab.com/dexpi/TrainingTestCases at commit `a23d61e2`; copy in `LICENSE-CC-BY-4.0.txt`) | Attribution required: "DEXPI e.V., DEXPI TrainingTestCases, CC BY 4.0". No per-file notices; some cases come from contributing companies (BASF, Equinor); treated as covered by the repo-wide license. See `tests/fixtures/public/dexpi-1.3/SOURCE.md` |
| DEXPI 2.0.1 Reference P&ID, `tests/fixtures/public/dexpi-2.0.1/reference_pid.xml` | CC BY 4.0 by the statement on the license page of the DEXPI Specification 2.0.1 PDF; no file-level notice | Residual doubt: the repository has no LICENSE file. See `tests/fixtures/public/dexpi-2.0.1/SOURCE.md`. Accepted by the user at the Phase 1 gate (2026-10-07) with this caveat |
| DEXPI XML Schema 2.0.1, `vendor/dexpi/dexpi-2.0.1/DEXPI_XML_Schema.xsd` | CC BY 4.0 by the same statement (schema of the specification); no file-level notice | Same residual doubt. See `vendor/dexpi/SOURCE.md`. Accepted by the user at the Phase 1 gate (2026-10-07) with this caveat |
| DEXPI Specification PDFs 1.3, 1.4, 2.0.1 (read, not stored in the repo) | CC BY 4.0 (stated on each PDF's license page) | Cited in `docs/research/dexpi-spec-digest.md`; not redistributed |
| Machine-readable extracts of the DEXPI P&ID Specification 1.3 and 1.4 class, attribute, enumeration and unit tables: `src/dexpi_kg/spec/dexpi_1_3.yaml`, `src/dexpi_kg/spec/dexpi_1_4.yaml`, and `docs/research/dexpi-class-tables.md` | CC BY 4.0, derived from the specification PDFs (license page of each: "provided by the DEXPI Initiative [1.4: DEXPI e.V.] under the terms of the Creative Commons Attribution 4.0 International License") | Attribution: "DEXPI Initiative / DEXPI e.V., DEXPI P&ID Specification 1.3 / 1.4, CC BY 4.0". Changes: extracted mechanically, shortened, restructured as YAML; the PDFs are not redistributed. The `proteus_xsd` blocks hold only derived facts (enumeration values, fixed attributes, element names, line numbers) from the Proteus XSDs, whose licence is unclear (next row); by user decision (2026-10-08) these XSD-derived enumeration lists stay in the YAML files; revisit if DEXPI e.V. replies with a licence statement or refuses |
| Reference pictures `C02V03-VER.EX02.svg` and `C03V04-VER.EX02.svg` in `tests/fixtures/public/dexpi-1.3/reference-images/` | CC BY 4.0 (repo-wide `LICENSE` of gitlab.com/dexpi/TrainingTestCases at commit `a23d61e2`, as for the XML files) | Downloaded 2026-10-18 unmodified; used only to compare the renderer's positions in tests. Attribution required: "DEXPI e.V., DEXPI TrainingTestCases, CC BY 4.0, https://gitlab.com/dexpi/TrainingTestCases". See the folder's `SOURCE.md` |
| Screenshots in `docs/images/` that show public example files (the names with `C01V04`, `C02V03`, `E04V01` or `P03V01`, `graph-path.png`, `drawing-no-graphics.png` (E01V02) and `ui-run.png`) | Renderings of CC BY 4.0 example files by this project | Adapted material (rendered by the analyser); the attribution of the example files above applies. The other pictures show synthetic plants or the empty home screen, and hold no third-party content |
| Proteus XSD (ProteusXML/proteusxml: 4.0.1, 4.1, 4.1.1 RC1, 4.2) | **Unclear**: no license file or header; GitHub reports none | Not vendored (user decision 2026-10-08): a fetch script and a lock file retrieve them, and nothing is stored in the repository. A licence statement has been requested from DEXPI e.V. (action for the user; open until a reply arrives) |
| DEXPI 1.2 example P&IDs (TrainingTestCases `dexpi 1.2`) | CC BY 4.0 (repo-wide), same caveats | Not downloaded (about 24 MB, out of scope) |
| pyDEXPI sample data (`data/` of process-intelligence-research/pyDEXPI) | Code AGPL-3.0; the one DEXPI file is credited to DEXPI e.V. (duplicate of TTC `C01V04`) | Not downloaded. pyDEXPI as a dependency: AGPL-3.0 (decision record 0008) |

## Proteus XML schemas (not stored)

The Proteus P&ID schemas 4.1, 4.1.1 release candidate 1 and 4.2 have no stated licence (`docs/sources.md`, `proteus-gh`). They are not committed. `scripts/fetch_proteus_xsd.py` (`make xsd`) downloads them from a pinned commit into the git-ignored `.cache/proteus-xsd/` and verifies each file against the SHA-256 in `scripts/proteus_xsd.lock.json`.

## Prior art read for design only (Phase 7)

The drawing view is our own renderer (record 0012, decision 1). These projects were read for design only; no code
was copied, translated or bundled (`docs/research/proteus-graphics.md`, section 6; `docs/sources.md`):

| Project | Licence | Use |
|---|---|---|
| DEXPI GraphicBuilder (gitlab.com/dexpi/GraphicBuilder) | None stated (all rights reserved) | Design reading only; reuse would not be allowed |
| pyDEXPI `svg_loader.py` (process-intelligence-research/pyDEXPI) | AGPL-3.0 | Design reading only; not a dependency (rejected, open question OQ-7) |
| ProteusXMLDrawing (vegarringdal/ProteusXMLDrawing) | GPL-3.0 | Design reading only |
| The user's earlier review app (unpublished) | None stated | Design reference only, by user decision of 2026-10-18; no code or strings copied |
| An earlier, unpublished prototype notebook (another author) | Unknown (see "Data and examples") | Interaction design of `graph.html` only; its code is not used (`src/dexpi_kg/viz/__init__.py`) |
