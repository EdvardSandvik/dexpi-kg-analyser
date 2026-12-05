# 0010. Visualisation library

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author

## Context

The tool must produce an interactive HTML graph of the KG with nodes coloured by class and findings
highlighted by severity (FR-VIZ-001), a node detail panel (FR-VIZ-002), no network access or CDN at view
time (FR-VIZ-003), a filtered subgraph above a node limit (FR-VIZ-004, provisional 5 000 nodes, 25 MB
output at 20 000 nodes), and byte-identical outputs for identical input (NFR-DET-001). The analysis
itself performs no network access (NFR-SEC-001).

An earlier, unpublished prototype notebook contains a Cytoscape.js viewer. Its
review (`docs/research/notebook-review.md`, section 6.4) classes the interaction design as reusable:
layout switcher, edge-type toggles, search, node-info panel, path finder, neighbourhood filter,
connected-only view, component statistics, colour-by-type. The prototype loads Cytoscape.js, dagre and
cytoscape-dagre from a CDN, which FR-VIZ-003 and FR-VIZ-005 forbid. The notebook's own licence is
unknown (`docs/licenses.md`).

P&ID topology is a sparse, mostly layered flow graph (equipment, nozzles, piping segments, valves)
with containment edges directed from owner to part and undirected association edges (FR-KG-011, as amended by amendment 2). The viewer shows this topology for
exploration (queries, neighbourhoods, paths); it is not a source of findings. The P&ID topology rule
category (B) was dropped by the user on 2026-10-08, so every finding overlaid on the graph comes from
the catalogue categories A, C, D and E or from a reserved ID (ADR-0009 §2). Findings carry a rule ID, a
severity and, for some, no node location (FR-VIZ-001 counts only findings with a node location).

## Options considered

Licences were read from the GitHub licence API or the package registry on 2026-10-07.

| Criterion | A. Cytoscape.js (vendored) | B. pyvis / vis-network | C. Sigma.js / graphology | D. Static: Graphviz / matplotlib |
|---|---|---|---|---|
| Licence | MIT (cytoscape 3.34.3); dagre MIT (0.8.5); cytoscape-dagre MIT (4.0.1) | pyvis 0.3.2: BSD (PyPI); vis-network: Apache-2.0 | sigma.js: MIT; graphology: MIT | Graphviz: EPL-2.0; matplotlib: not verified in this task (UNVERIFIED) |
| Offline single HTML | Yes: inline the minified JS and licence notices into one template; no CDN | pyvis `cdn_resources` default is not verified (UNVERIFIED); local mode writes a `lib/` folder, so single-file needs extra work | Yes in principle (inline bundle); needs a WebGL context | Yes (SVG or PNG), but not interactive |
| Size at the node limit | Canvas renderer; comfortable to a few thousand nodes with a preset layout, which matches the 5 000 limit; the FR-VIZ-004 filter keeps larger graphs usable | Physics layout slows noticeably above a few thousand nodes (not benchmarked here, UNVERIFIED) | WebGL; scales best (tens of thousands) | Graphviz `dot` is slow and unreadable above a few hundred nodes |
| P&ID-suited layouts | dagre (layered, directional) via extension; built-in breadth-first, concentric, grid; `preset` for supplied positions | Force-directed and hierarchical; weaker for custom positions | No built-in layered layout; positions are computed separately | `dot` is layered and good for small figures |
| Findings overlay and filter by rule | Style selectors on data attributes (severity class), edge/node classes, scriptable filter and neighbourhood extraction | Possible via node options; filtering is manual | Possible via reducers; more custom code | Static colours only; no filter |
| Deterministic output | Output HTML is a template plus sorted JSON: byte-stable. Layout is computed at view time; use `preset` positions computed in Python (stable) or dagre, which is deterministic for a fixed input order. Avoid randomised layouts (`randomize: false`) | pyvis serialises via `jsonpickle` and physics is random-seeded by default | Layout external; the HTML would be stable if positions are pre-computed | Graphviz output is stable for a fixed version, but varies across versions (golden tests would be version-sensitive) |
| Accessibility | Full control of palette, shapes and labels; node shape can encode severity in addition to colour | Limited styling per element | Full control, more code | Full control |
| Consumes KG | A plain dict (nodes, edges, findings) built by Python (see below) | networkx graph or pyvis API | graphology JSON | networkx or a DOT string |
| Python dependency added | None (vendored assets plus a Jinja-free `string.Template` or `json` embedding) | pyvis + jinja2 + jsonpickle + ipython + networkx | None | graphviz binary (system) or matplotlib |

Findings per option:

- **A.** Matches every FR-VIZ requirement, reuses the reviewed design, and needs no new Python
  dependency.
- **B.** The least code to start, but adds four Python dependencies (NFR-LIC-002 review burden), a
  heavy transitive tree (`ipython`), and weaker control of determinism and of single-file output.
- **C.** Better raw scale than the limit requires, but there is no layered layout, no built-in
  neighbourhood or path features, and more custom code. The 5 000 node limit with filtering makes the
  extra scale unnecessary. Revisit if the limit is raised substantially.
- **D.** Not interactive, so it cannot satisfy FR-VIZ-001 on its own. Useful as a fallback for
  screenshots and docs.

## Decision

1. **Primary: Cytoscape.js with dagre and cytoscape-dagre**, vendored as minified files under
   `src/dexpi_kg/viz/vendor/` and inlined into a single HTML file from a template in
   `src/dexpi_kg/viz/templates/`. No CDN, no external `src`/`href` at view time (FR-VIZ-003). The
   vendor directory contains each package's `LICENSE` text; the generated HTML carries the three MIT
   notices in an HTML comment block (MIT requires the notice to be kept with copies).
2. **Fallback for static images (optional, not required for v1.0): Graphviz DOT export** written as
   text by the exporter, not a Python dependency. Rendering to SVG is left to the user's own `dot`.
   matplotlib is not adopted.
3. **Input contract** (design from notebook review 6.4, item 1; field names reconciled with the KG
   schema and ADR-0009 in brief 026, review 025 M3). The viz module has one pure function
   `build_view_data(view: GraphView, schema, report) -> dict` that turns the KG wrapper's sorted
   `GraphView` (ADR-0004 §2) and the findings report (ADR-0009 §2) into a plain data structure; the
   HTML renderer and the optional DOT writer read only that structure. Every key is a schema or
   ADR-0009 name in ADR-0006 camelCase; no key is renamed on the way:

   | Key | Content |
   |---|---|
   | `meta` | `kgSchemaVersion`, `analyserVersion`, `dexpiVersions`, `buildTimestamp` (only when timestamps are enabled, ADR-0007 §2), `filtered` and the counts of FR-VIZ-004 |
   | `nodes[]` | `iri`; `label` (the KG class name, as in ADR-0004 §2); `displayName` (ADR-0006); `dexpiClass`, `dexpiClassUri` (when present); `properties` (the node's schema properties other than provenance, keyed by schema name); `provenance` (the fields of `KnowledgeGraph.provenance(iri)`, ADR-0007 §1); `findingIds` (sorted) |
   | `edges[]` | `iri`; `source`, `target` (node IRIs, in stored orientation); `type` (the relationship type); `directed` (from the schema's relationship entry); `origin` (FR-KG-011); `properties`; `provenance` |
   | `findings[]` | the finding objects of `findings.json` restricted to `findingId`, `ruleId`, `category`, `severity`, `kind` (absent on reserved findings), `title`, `message` and `location`; a finding is attached to a node or edge through `location.iri`, and one without `location.iri` is listed but not drawn |

   The text shown on a node is `displayName`; the colour key is `label`. All strings are escaped when
   embedded (FR-VIZ-005); JSON is embedded in `<script type="application/json">` with `<`, `>`, `&`
   and U+2028/2029 escaped, never via string concatenation into HTML or JS.
4. **Determinism (NFR-DET-001).** Nodes, edges and findings are sorted by ID; JSON is written with
   `sort_keys=True` and fixed separators; colour assignment is by a sorted class list and a fixed
   palette, not by iteration order; the only timestamp is `meta.buildTimestamp`, present only when
   timestamps are enabled (ADR-0007 §2). Positions: a deterministic
   layered layout is selected in the viewer (dagre, fixed input order, `randomize: false` for any
   force layout). Option for a later phase: pre-compute positions in Python and use `preset`, and
   use DEXPI drawing coordinates (`Position` and `Extent`) as an optional layout, noting that
   FR-KG-011 excludes geometry-inferred connectivity but not geometry used for layout only. Golden
   tests compare the embedded JSON and the full HTML bytes, never browser rendering.
5. **Findings overlay.** Severity is shown by border colour and node shape, not by colour alone
   (colour-blind safety); the palette is the Okabe-Ito set (Okabe and Ito 2008) for classes and a
   sequential, shape-backed scheme for severity. A filter by rule ID and by severity toggles
   highlighting. Heuristic findings display their kind (FR-RUL-003). Inferred edges are drawn dashed.
6. **Limits (FR-VIZ-004).** Above the configured node limit the exporter selects nodes with findings
   plus their 1-hop neighbours, embeds a visible "filtered" notice and the counts, and keeps the
   output under the size limit; the test uses a synthetic 20 000-node graph.
7. **Notebook-code reuse position.** The notebook's licence is unknown. The design ideas
   (features, interaction model, input contract) are treated as reusable, as the review classified
   them. **The notebook's code is not copied.** The viewer is re-implemented from the feature list
   and from Cytoscape.js's public documentation. No notebook cell is pasted. The module docstrings
   and this ADR credit the notebook as the origin of the design. If the user obtains the author's
   written permission, a later ADR can allow reuse of specific code. Until then FR-VIZ-005 is read as
   "design reused, code re-implemented".
8. Viz tests use public fixtures and synthetic graphs
   only (NFR-TEST-004).

## Consequences

- No new Python runtime dependency. Three vendored JS assets are added; `docs/licenses.md` gains a
  "Vendored assets" section (package, version, licence, source URL, SHA-256) and the licence test
  of NFR-LIC-002 must cover it.
- The vendored files need a refresh process (a script that pins the version and records the hash).
  Downloading them is a network step done by the maintainer, checked against the lock file before the
  files are used, and is not part of analysis (NFR-SEC-001).
- Browser behaviour is not covered by unit tests. Tests cover the data-preparation step (neighbourhood
  extraction, palette, escaping, JSON shape, no `http(s)` script URLs) and an HTML smoke test for the
  presence of data blocks. An optional browser test is out of scope for v1.0.
- Two rendering paths (interactive HTML and optional DOT) must read one input contract, so both stay
  in sync by construction.
- Pre-computed layout in Python would add a layout algorithm to maintain; it is deferred until the
  view-time dagre layout proves non-reproducible in practice.

### Open issues

- ~~ADR-0004 (KG data model) dependency~~ and ~~findings model~~: reconciled in decision 3 (brief 026,
  review 025 M3); the contract uses the schema and ADR-0009 names.
- ~~**dagre package.**~~ Resolved by amendment 1 (2026-10-11): the cytoscape-dagre bundle contains its
  own copy of dagre; no separate dagre package is vendored.
- Whether pyvis defaults to a CDN, and the licence of the vis-network files bundled in pyvis, were not
  verified; they do not affect the decision.
- matplotlib licence is not verified, as it is not adopted.
- The 5 000 node limit and 25 MB size are provisional (FR-VIZ-004). Amendment 1 records the sizes
  measured in brief 062.

## Amendment 1 (2026-10-11, brief 062): the dagre build, and what was vendored

Status: accepted with the brief 062 review. This resolves the open issue "dagre package" above.

**Finding.** `cytoscape-dagre` 4.0.1 (npm registry, MIT) declares no runtime dependency (only
`cytoscape` ^3.2.22 as a peer dependency), and its distribution file `dist/cytoscape-dagre.min.js`
(45 649 bytes) contains a built-in copy of the dagre layout code and of its graph library. The copy
reports its version as `3.0.0` (the string `version:"3.0.0"` in the vendored file), which is the
`@dagrejs/dagre` 3.0.0 line that the package lists as a development dependency (`^3.0.0`). The file
registers itself on `window.cytoscape` when it is loaded after Cytoscape.js. The old `dagre` 0.8.5
package that the prototype notebook used (a 283 803-byte bundle with `lodash` and `graphlib`) is
**not needed and not vendored**; loading it as well would add 284 kilobytes and a second layout
library that nothing calls.

**What is vendored** (`src/dexpi_kg/viz/vendor/`, about 0.5 megabytes in total; versions, tarball
integrity values and file hashes in `scripts/viz_vendor.lock.json` and in `docs/licenses.md`, section
"Vendored assets"):

| File | Package and version | Size (bytes) |
|---|---|---|
| `cytoscape.min.js` | cytoscape 3.34.3 | 435 503 |
| `cytoscape-dagre.min.js` | cytoscape-dagre 4.0.1 (with its built-in dagre 3.0.0) | 45 649 |
| `cytoscape.LICENSE`, `cytoscape-dagre.LICENSE`, `dagre.LICENSE` | the MIT licence texts of the three code bases; `dagre.LICENSE` is from `@dagrejs/dagre` 3.0.0 | about 1 100 each |

The three notices are written into an HTML comment of every `graph.html`, as decision 1 requires. The
exact copyright line of the graph library inside the built-in copy is not separately shown in the
vendored file; `@dagrejs/dagre` carries one licence text for both (UNVERIFIED for the library as a
separate package).

**Other decisions of the same brief.**

- The combined graph (`--combined`) gets one `graph.html` (it is one graph, decision of the output
  layout of record 0009), which shows the findings of all files. A per-file graph shows the findings
  whose node it contains and those of its file that have no node.
- The node limit is the setting `graph_node_limit` of the `[output]` table of the configuration
  file (default 5 000). It appears in the effective configuration (`output.graphNodeLimit`) only when it
  differs from the default, so that the findings file and its hash do not change for existing runs.
- Above the limit, the nodes with findings (and the end points of edges with findings) are always kept;
  their one-hop neighbours are added in IRI order until the limit is reached. With no finding at all,
  the nodes with most edges are kept so that the page is not empty. The notice is written by the
  server into the page, so it also shows without JavaScript.
- `build_view_data` takes a fourth argument, a `VizOptions` record (node limit, timestamp switch,
  file, title, report link), so that the function stays pure; the keys of the result are exactly the
  four of decision 3. Node properties that are lifted to their own key (`displayName`, `dexpiClass`,
  `dexpiClassUri`) are not repeated in `properties`; `findingIds` is on edges too.
- Findings attach through `location.iri` only, as decision 3 says. Findings that have only an
  `elementId` or an `xpath` are listed in the Findings tab and marked "not drawn".

**Measured** on the reference machine of the benchmark; the measurements are in an unpublished process record.

## Amendment 2 (2026-10-11, brief 065): the conditions of review 064 and the user's decisions

Status: accepted with the brief 065 review. Where this amendment differs from the text above, it applies.

1. **Containment is directed from owner to part (review 064 M1, user decision).** The context section's
   "undirected containment" is replaced: every containment (composition) relationship type of the schema
   is directed from the owner (domain) to the part (range), because the DEXPI model defines the
   composition direction and the cycle and multiple-parent checks rely on it; the associations without a
   defined direction (`CONNECTED_TO`) stay undirected. Requirement FR-KG-011 says the same. The viewer
   draws an arrow on exactly the directed types, as decision 3 says (`directed` comes from the schema).
   No output changes. The test is `test_containment_relationship_types_are_directed_from_owner_to_part`.
2. **The full graph opens, with stronger marks (review 064 M2, user decision).** The page opens on all the
   data it holds. A node with an active finding is drawn larger (42 graph units against 26 for a plain
   node, and never smaller on the screen than about 20 pixels when the marks are few, about 7 pixels when
   very many nodes have findings), with a soft halo and its name always shown at a constant size when the
   marks are spaced at least 70 pixels apart. The names are HTML elements over the canvas, because a
   Cytoscape.js label whose font size follows the zoom is cut off at its edges (3.34.3, headless Chrome).
   Above 100 shown nodes (`LARGE_GRAPH_NODES`) a hint bar says to zoom, search, or show only the nodes with
   findings, with a button for the last. The layered layout is cut into equal strips and stretched by at
   most 2.5 so that it fills the window (no narrow band, no single column). Checked with headless Chrome on
   C01V04 (253 nodes) and on a filtered plant of 21 092 nodes; screenshots in `docs/images/`.
3. **Colours (review 064 m1).** The class palette has 21 fills (Okabe-Ito, the same mixed 45 per cent with
   white, the same mixed 35 per cent with black); a graph with more classes repeats them in order.
4. **Vendored versions in one place (m7).** The page's notices read the versions from
   `src/dexpi_kg/viz/vendor/versions.json`; a test compares that file with the lock file and
   `docs/licenses.md`. The banner inside the vendored `cytoscape-dagre.min.js` says "cytoscape-dagre 4.0.0"
   although the tarball is 4.0.1 (upstream; integrity checked).
5. **Named constants (m11).** The ranker switch (`RANKER_SWITCH_NODES`, 1 500 visible nodes) and the hint
   threshold are constants in `viz/render.py`; the page receives the first in its style data.
6. **Generic attributes (m9)** are shown in the selection panel as a table (name, value, unit).

## Amendment 3 (2026-10-12, brief 070): the clustered (force directed) view and the fcose layout

Status: proposed with brief 070; to be accepted with its review.

**User decisions.** The user found that only the layered (dagre) arrangement makes sense on real-sized graphs and
asked for a view like the default view of the prototype notebook: a force-directed arrangement in which parts settle
around their owner. Nested boxes (compound nodes) were tried first and rejected by the user ("do it like the view in
the notebook"). The layout menu now has two entries: "Layered (dagre, left to right)", still the default and
unchanged, and "Clustered (force directed)", selected also by the address fragment `#layout=force` (it combines with
`node=<identifier>` as `#layout=force&node=...`). Breadth first, concentric, circle, grid and the old force layout
with a fixed circular start are removed (author decision; each is one line to restore).

**What pulls a part to its owner.** Every composition relationship of the schema whose owner (domain) is a plant
object (`ConceptualObject` or a subclass): `CONTAINS`, `HAS_NOZZLE`, `HAS_CHAMBER`, `HAS_SUB_EQUIPMENT`, `HAS_SEGMENT`,
`HAS_ITEM`, `HAS_PIPE`, `HAS_NODE`, `HAS_ACTUATING_FUNCTION`, `HAS_SIGNAL_GENERATING_FUNCTION`,
`HAS_SIGNAL_CONVEYING_FUNCTION`, `HAS_SIGNAL_CONNECTOR`, `HAS_SYSTEM_COMPONENT` and `HAS_CONNECTOR_REFERENCE`. They are
drawn as ordinary edges (as in the notebook) and act as short, stiff springs; every other edge is a longer, softer
spring. The four header-level compositions (`HAS_MODEL`, `HAS_METADATA`, `HAS_DRAWING`, `HAS_PLANT_ITEM`) are drawn
faintly in this view and take no part in the layout, because they tie every cluster to the model node. The two lists
are computed from the schema by `force_layout_types()` in `viz/render.py` and written into the page's style data; the
view data contract (decision 3) is unchanged.

**Library.** `cytoscape-fcose` 2.2.0 with its dependencies `cose-base` 2.2.0 and `layout-base` 2.0.1, all MIT
(npm registry metadata and the `LICENSE` file of each tarball, read 2026-10-12), is vendored like the others
(`scripts/viz_vendor.lock.json`, hash-checked, rows in `docs/licenses.md`, notices in the page). The comparison with the
built-in `cose` layout of Cytoscape.js (the notebook's choice) is in handoff 070: similar clusters on the public
examples, but `fcose` was five to seven times faster on them (C01V04, 253 nodes: 0.35 s against 2.6 s), about twice
as fast on a 5 000-node synthetic plant arranged component by component, and `cose` visits every pair of nodes of a
component in each iteration, so it grows with the square of the component size (all 5 000 nodes at once did not
finish within 200 s). The vendored folder grows to about 0.8 megabytes and every `graph.html` by about 0.33 megabytes.

**Determinism (decision 4).** The notebook used `randomize: true`. The viewer starts from seeded pseudo-random
positions instead: a fixed seed, a small generator (mulberry32), node identifiers in sorted order, and a part placed
near the top owner of its cluster; then `fcose` runs with `randomize: false` (so its spectral start, which uses
`Math.random`, is not run). `cose-base` and Cytoscape.js call `Math.random` in a few other places (for example to
separate two nodes on the same point); during the run `Math.random` is replaced by a seeded generator and restored
afterwards. Components are arranged separately, largest first (ties by smallest node identifier), and packed in rows
to the window's shape; a single component is turned a quarter turn when that fits the window better. The page bytes
stay deterministic (the golden tests), and the same page gives the same picture for the same window size.

## Amendment 4 (2026-10-12, brief 072): the bars above the graph, and one place for the versions

1. **Bars (review 066, V3).** The hint of amendment 2 item 2 is refined (`bars()` in `viz/render.py`): a page
   whose data is already filtered (requirement FR-VIZ-004) shows one bar, the notice, with the advice to zoom or
   search added and without the button "Show only nodes with findings"; a large page that is not filtered keeps
   the hint bar, but without that button when no node or edge of the page carries a finding (the filter would
   hide every node). Pages of at most 100 nodes are byte-identical to before.
2. **Versions (amendment 2 item 4).** `scripts/fetch_viz_vendor.py` writes `src/dexpi_kg/viz/vendor/versions.json`
   from the lock file after every successful run, so the lock file is the only place to edit by hand. The
   "4.0.0" banner of `cytoscape-dagre.min.js` (4.0.1 release) is explained in `docs/licenses.md`.

## Sources

- Cytoscape.js, MIT (GitHub licence API; npm `cytoscape` 3.34.3). https://github.com/cytoscape/cytoscape.js (key `cytoscapejs`)
- dagre, MIT (GitHub licence API; npm `dagre` 0.8.5). https://github.com/dagrejs/dagre (key `dagre`)
- `@dagrejs/dagre` 3.0.0, MIT (npm tarball `LICENSE`, read 2026-10-11). https://www.npmjs.com/package/@dagrejs/dagre (key `dagrejs-dagre`; amendments 1 and 2)
- cytoscape.js-dagre, MIT (npm `cytoscape-dagre` 4.0.1). https://github.com/cytoscape/cytoscape.js-dagre (key `cytoscape-dagre`; its commit list and `rollup.config.mjs`, read 2026-10-12, for the version banner, amendment 4)
- vis-network, Apache-2.0 (GitHub licence API). https://github.com/visjs/vis-network
- pyvis 0.3.2, BSD (PyPI metadata). https://pypi.org/project/pyvis/
- sigma.js, MIT, and graphology, MIT (GitHub licence API). https://github.com/jacomyal/sigma.js ; https://github.com/graphology/graphology
- Graphviz licence, EPL-2.0. https://graphviz.org/license/
- M. Okabe and K. Ito, "Color Universal Design (CUD): How to make figures and presentations that are
  friendly to colorblind people", 2008 (palette recommendation, from memory; URL not fetched,
  UNVERIFIED). https://jfly.uni-koeln.de/color/
- Review 025 (M3, m4) and brief 026; ADR-0004, ADR-0006, ADR-0007, ADR-0009.
- `docs/research/notebook-review.md` section 6; `docs/requirements.md` FR-VIZ-001 to 005, FR-KG-011,
  NFR-DET-001, NFR-SEC-001, NFR-LIC-002; `docs/licenses.md`.
- cytoscape.js-fcose 2.2.0, MIT (npm tarball `LICENSE`, read 2026-10-12). https://github.com/iVis-at-Bilkent/cytoscape.js-fcose (amendment 3)
- cose-base 2.2.0 and layout-base 2.0.1, MIT (npm tarball `LICENSE`, read 2026-10-12). https://github.com/iVis-at-Bilkent/cose-base ; https://github.com/iVis-at-Bilkent/layout-base (amendment 3)
- npm registry metadata, read 2026-10-12: `cytoscape-fcose` 2.2.0, `cose-base` 2.2.0, `layout-base` 2.0.1 (versions, dependencies, `dist.integrity`). https://registry.npmjs.org/ (amendment 3)
- npm registry metadata, read 2026-10-11: `cytoscape` 3.34.3, `cytoscape-dagre` 4.0.1,
  `@dagrejs/dagre` 3.0.0 and 3.1.1, `dagre` 0.8.5 (https://registry.npmjs.org/). Amendment 1.

**Follow-up (user decisions of 2026-10-12, after amendment 3).** "Clustered (force directed)" is the default
arrangement (first in the menu; `#layout=dagre` selects the layered view). Its spacing was widened because groups with
many parts were too crowded: part-of edges 75 graph units long (was 40), other edges 160 (was 120), node repulsion
70 000 (was 20 000). The finding marks are three quarters of their earlier size (base 31.5 graph units, 5.25 to 16.5
pixels on the screen, at most 195 graph units; the starting halo 15).
