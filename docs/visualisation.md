# The graph page (graph.html)

`dexpi-kg analyse` and `dexpi-kg build-kg` write `graph.html` next to the knowledge graph exports
(requirements FR-VIZ-001 to FR-VIZ-005, FR-CLI-001). It is one self-contained file: Cytoscape.js, the
dagre layout and the fcose layout (with its base libraries layout-base and cose-base) are inlined,
nothing is loaded from the network, and it works with the network off.
Design and library choice: `docs/adr/0010-visualisation-library.md` (with amendments 1 to 3). The design of the
interaction (layout switcher, relationship type toggles, search, information panel, path finder,
neighbourhood filter, connected-only view, component statistics, colour by class) comes from the
prototype notebook, as reviewed in `docs/research/notebook-review.md` section 6; the code is new.

## Opening it

Open `graph.html` in a current browser (double-click, or `open out/graph.html`). With one graph it is
in the output folder; with several graphs it is `graphs/<file>/graph.html` (one per input file); with
`--combined` there is one page for the combined graph, showing the findings of all files. In
`report.html`, each finding that has a node shows a "show in graph" link that opens the page with that
node selected (the address ends in `#node=<node identifier>`). `build-kg` writes the page without findings.
The address fragment `#layout=force` opens the page in the clustered view; it combines with a node, as
`#layout=force&node=<node identifier>`.

## What you see

- **Node colour** is the class of the node (the legend on the left lists each class with its count;
  the colours are the Okabe-Ito palette, which is distinguishable under common colour blindness; the
  next seven classes take the same colours in a lighter tint and the seven after those in a darker
  shade, so no colour repeats for up to 21 classes; a graph with more than 21 classes repeats the
  colours in order, so for those the colour key and the selection panel, which always name the class,
  are what to rely on).
- **Border and shape** show the worst active finding on the node, so severity never rests on colour alone:

  | Severity | Shape | Border |
  |---|---|---|
  | none | circle | thin grey |
  | minor | square | thick, light red |
  | important | diamond | thick, red |
  | critical | octagon | thick, dark red |

  A dashed border means every active finding on the node is a heuristic (an observation about the
  file, not a proven violation). Findings are also labelled "heuristic" in the panels.
- **Edges**: an arrow is drawn only for directed relationship types (for example flows to); undirected
  types (for example connected to) have no arrow. A dashed line is an inferred relationship.
- **Nodes with an active finding are drawn larger than the others and stand out at any zoom.** Their
  size grows as you zoom out (at least about 16 pixels across on the screen when the marks are few; down
  to about 5 pixels when very many nodes have findings, so that they do not cover each other), each has a
  soft halo in the colour of its worst severity, and, when the marks are far enough apart, each carries
  its name at a constant size, whatever the zoom.
- Findings are attached to a node through the finding's node identifier, which the rule engine fills
  (see "Which nodes a finding is drawn on"). A finding that has no node (a finding about the file as a
  whole, or about an element the graph does not hold) is listed in the Findings tab as "not drawn".
- The selection panel shows the generic attributes of a node as a small table (name, value, unit).

## Filtering and exploring

- **Search** by name, tag, class or identifier; Enter selects the first match.
- **Layout**: two arrangements.
  - **Layered (dagre, left to right)**. A layered drawing of a star-shaped or very branching
    graph is one tall column; the viewer therefore cuts such a drawing into equal strips that stand side
    by side (the order inside a strip is kept) and stretches the short side by at most a factor of 2.5, so
    that the drawing fills the window. The result depends only on the positions and the window size.
  - **Clustered (force directed)**, the default (user decision of 2026-10-12), like the default view of the prototype notebook: a force-directed
    layout (fcose) in which the composition relationships, owner to part, are drawn as ordinary edges and
    pull each part close to its owner, so the graph falls into groups: equipment with its nozzles and
    chambers, piping network systems with their segments and the items and pipes in them, instrumentation
    functions with their parts, plant sections with what they contain. The relationship types that pull
    are every composition of the schema whose owner is a plant object (contains, has nozzle, has chamber,
    has sub equipment, has segment, has item, has pipe, has node, has actuating function, has signal
    generating function, has signal conveying function, has signal connector, has system component, has
    connector reference). They are short, stiff springs; every other relationship is a longer, softer
    one. The four header relationships (has model, has metadata, has drawing, has plant item) would tie
    every group to the model node: in this view they are drawn faintly and do not take part in the
    layout. Each connected part of the graph is arranged on its own and the parts are packed in rows
    that fill the window. The start is pseudo-random but seeded (a fixed seed, nodes in sorted order,
    each part starting next to its owner), so the same page always gives the same picture for the same
    window size; "Arrange again" gives the same picture too.
  The breadth first, concentric, circle, grid and old force-directed arrangements were removed in brief 070,
  because they did not help on real-sized graphs.
- **Findings overlay**: tick severities, rules and heuristics on or off; "only nodes with findings and
  their neighbours" narrows the view.
- **Classes and relationship types**: switch each on or off.
- **Focus**: connected nodes only; the neighbourhood of the selected node to a chosen depth.
- **Path finder**: choose a start and an end node in the panel on the right and find the shortest
  path, in either direction or following the arrows.
- **Component statistics** for what is visible.
- Clicking a node or edge shows its class, name, tag, identifier, attached findings, properties and
  provenance.

## Large graphs (FR-VIZ-004)

Above `graph_node_limit` nodes (default 5 000; setting `graph_node_limit` in the `[output]` table of
the configuration file) the data holds only the nodes with findings and their direct neighbours, and a
yellow notice at the top gives the counts. If there are no findings, or none is attached to a node, the
most connected nodes are kept. The limit is soft: nodes with findings are always kept, and their
neighbours are added only up to the limit, so the view can hold more nodes than the limit when very
many nodes have findings. The notice in the viewer says the same. Raise the limit to see everything;
the browser then needs to draw more. At about 20 000 nodes the output file is under 25 MB.

The page always opens on the whole of what it holds (no "only nodes with findings" filter is switched
on). When it holds more than 100 nodes (`LARGE_GRAPH_NODES` in `src/dexpi_kg/viz/render.py`), a hint
says how to explore it (review 066, V3; `bars()` in the same file):

- Page not filtered, and at least one node or edge carries a finding: a hint bar says: zoom with the
  mouse wheel, search by name or tag, or show only the nodes with findings and their neighbours; the
  bar has a button for the last. Ticking that filter (or pressing the button) arranges the remaining
  nodes again.
- Page not filtered, and no node or edge carries a finding (for example when every finding is about
  the file as a whole): the hint bar says only to zoom or search, and has no button, because the filter
  would hide every node.
- Page already filtered (above the node limit): one bar only, the yellow notice, with the hint to zoom
  or search added at its end and no button. The data is then already the nodes with findings and their
  neighbours, or, when no node carries a finding, the most connected nodes.

## Layout on large graphs

The clustered view arranges each connected part of the graph on its own, so its time grows with the size of
the largest connected part. Measured with headless Chrome (layout step only, brief 070): 0.2 to 0.4 seconds for
the public example C01V04 (253 nodes), about 3 seconds for a synthetic plant of 5 012 nodes shown in full, and
about 6 seconds for the filtered view (5 000 of 72 722 nodes) of the 50 000-item benchmark plant.

The layered layout uses the `network-simplex` ranker, which gives the tidiest result. When more than
1 500 nodes are visible (the constant `RANKER_SWITCH_NODES` in `src/dexpi_kg/viz/render.py`, which the
page receives in its style data) the viewer switches the ranker to `longest-path`, which is much faster
and still deterministic but a little less compact. The switch is made when a layout is run, so
filtering the view down below the threshold and choosing the layout again uses `network-simplex`.

## Which nodes a finding is drawn on (FR-REP-007)

The rule engine sets `location.iri` of a finding once, in the mapping from violation to finding
(decision record 0011, section 9, amendment 3), from the file's knowledge graph:

1. the node whose `sourceElementId` equals the finding's `elementId`, provided that the identifier
   names one node only and that node's `sourceXpath` is the finding's `xpath` or an ancestor of it (a
   duplicated identifier, or an identifier that disagrees with the XPath, attaches nothing);
2. failing that, the node whose `sourceXpath` equals the finding's `xpath`; failing that, the node of
   the nearest ancestor XPath (the match must be unique);
3. failing that, a finding whose XPath lies in the `PlantInformation` subtree is drawn on the file's
   `DexpiModel` node.

Findings about the file as a whole, about parts of the file that the graph does not hold, and
run-scoped findings have no node: the panel counts them as not drawn. Findings are attached to nodes
only, not to edges.

## Screenshots

### Clustered (force directed) view

Public example C01V04-VER.EX01 (253 nodes) in the clustered view (`graph.html#layout=force`): the pump P4711 with
its nozzles, chambers and impeller (top), the instrumentation functions with their parts (small stars, for example
upper right), and the piping network systems with their segments, items and connection nodes (the dense right part:
the piping connects most of the drawing, so these groups touch each other). The model, metadata and source document
nodes stand apart (bottom left) and the drawing node (top right); the faint lines are the header relationships:

![Public example C01V04 in the clustered view](images/graph-C01V04-clustered.png)

Public example C02V03-VER.EX02 (114 nodes) in the clustered view:

![Public example C02V03 in the clustered view](images/graph-C02V03-clustered.png)

The synthetic complete plant (DEXPI 1.4) in the clustered view: the pump P-101 and the vessel V-101 each with their
nozzles and the piping nodes of the nozzles, the piping network segment with its items, and the instrumentation
function with its signal generating, actuating and signal conveying functions:

![The synthetic complete plant in the clustered view](images/graph-complete-plant-clustered.png)

A small synthetic benchmark plant (`scripts/gen_bench_plant.py --elements 100`, 142 nodes): every unit of the
generator (a vessel and a pump with their nozzles, a piping network system, the instrumentation) is one group, and
the plant sections without parts stand in a row below:

![A small synthetic plant in the clustered view](images/graph-synthetic-clustered.png)

### Layered (dagre) view

The synthetic complete plant (`tests/fixtures/synthetic/dexpi-1.4/complete-plant.xml`):

![The synthetic complete plant](images/graph-complete-plant.png)

Public example P03V01-VER.EX01 (DEXPI 1.3 official examples):

![Public example P03V01](images/graph-P03V01.png)

Public example E04V01-VER.EX01:

![Public example E04V01](images/graph-E04V01.png)

Public example C01V04-VER.EX01, the largest of the public examples (253 nodes, 515 edges; nine findings, drawn on six nodes: four piping network segments, the drawing node and the model node, which carries the header findings). It opens on the whole graph;
the nodes with findings stand out and carry their names, and the hint bar tells how to explore:

![Public example C01V04, 253 nodes](images/graph-C01V04.png)

### Large files and every style (clustered view, the default)

A filtered large plant with **placed** findings: the benchmark generator's plant of 14 500 items (seed 1,
21 092 nodes) with 18 illustrative findings placed by a test script on three nodes each of six classes
(equipment, nozzle, pipe, piping network segment, process instrumentation function, piping network
system), severities in turn and every fifth one heuristic. They are not rule output; the picture shows
how marks look when there are few. The page holds the 88 nodes that have findings or are their
neighbours, so it has the notice bar but no hint (at most 100 nodes); every marked node sits in its own
small group with its parts and neighbours, labelled with its name:

![A filtered large synthetic plant with 18 placed findings](images/graph-filtered-large.png)

What a real large file gives with the real rules (review 066, V4): the 50 000-item benchmark plant
(`.cache/bench/bench-50000-seed1.xml`, made by `scripts/gen_bench_plant.py`, seed 1; 72 722 nodes, 134 065
edges), analysed with `dexpi-kg analyse` and the full rule pack on 2026-10-12, after brief 071 and before the
rule freeze. The rules give 4 547 findings (all minor): 2 273 of DEXPI-CONF-020, 2 272 of
DEXPI-CONF-033, one of META-FAIR-013 and one of META-FAIR-003; 4 546 of them are drawn on 4 545 nodes (2 272 measuring system
components, 2 272 plant structure items and the metadata node). The page holds 5 000 nodes: the 4 545
marked nodes and the first 455 of their neighbours (the limit is soft, so the marked nodes always come
first), with only 455 edges between them. The picture is therefore an **overview, not something to read
node by node**: one notice bar (with the advice to zoom or search, no second bar), a grid of thousands
of small, unlabelled marks (labels are left out when marks are crowded), and a few small groups above it.
The way to work with such a file is the findings report (`report.html`, whose links open the page at
one node), the search box, the rule and severity filters in the left panel, and zooming in. The page
file is 8.0 megabytes and the browser needs some seconds to arrange it. If the rules change again, the
counts change; the shape of the page does not:

![The 50 000-item benchmark plant with the real rules: 5 000 of 72 722 nodes](images/graph-rules-large.png)

Every style once (a test fixture, `styles_sample` in `tests/viz/viz_helpers.py`): critical (octagon),
important (diamond), minor (square), a heuristic finding (dashed border, here the model node), a node
with a critical and an important finding (the worst is drawn), and an inferred edge (dashed line with an arrow, here
from the nozzle `N2` of the vessel `V-101` to the piping node `V-101-N2-Piping...` up and to its left):

![Every style of the page](images/graph-styles.png)

## Notes for maintainers

- Refresh the vendored scripts with `make viz-vendor` (network; pinned in `scripts/viz_vendor.lock.json`).
  The page reads the versions of the six vendored packages from `src/dexpi_kg/viz/vendor/versions.json`
  (one place); a test checks that it agrees with the lock file and with `docs/licenses.md`. The fetch
  script writes `versions.json` from the lock file after every successful run, so the lock file is the
  one place to edit by hand.
- The page text is written through `textContent`; embedded JSON escapes `<`, `>`, `&` and the line
  separators. The output is byte-identical for the same input.
- The labels of nodes with findings are HTML elements over the canvas, not Cytoscape.js labels: a
  Cytoscape.js label whose font size is changed with the zoom is cut off at its edges (seen with
  Cytoscape.js 3.34.3 in headless Chrome), and a constant size on the screen needs the font size to change.
- The clustered view replaces `Math.random` by a seeded generator while the layout runs and restores it
  afterwards, because the layout libraries call it in a few places; the time the last arrangement took is
  written to the `data-arrange-ms` attribute of the page body (used to measure it in headless Chrome).
- Findings that have an element identifier or an XPath are attached to a node by the rule engine. A rule
  that gives its own `location.iri` keeps it.
