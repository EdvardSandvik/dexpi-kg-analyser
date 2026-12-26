# The graph page (graph.html)

`dexpi-kg analyse` and `dexpi-kg build-kg` write `graph.html` next to the knowledge graph exports
(requirements FR-VIZ-001 to FR-VIZ-005, FR-CLI-001). It is one self-contained file: Cytoscape.js, the
dagre layout and the fcose layout (with its base libraries layout-base and cose-base) are inlined,
nothing is loaded from the network, and it works with the network off.
This document describes the four pages that show a file: the graph page (`graph.html`), the drawing view
(`drawing.html`), the side-by-side view (`view.html`) and the XML source view (`source.html`), and the links between
them (last section). The findings report `report.html` links to all four.

Design and library choice: `docs/adr/0010-visualisation-library.md` (with amendments 1 to 4). The design of the
interaction (layout switcher, relationship type toggles, search, information panel, path finder,
neighbourhood filter, connected-only view, component statistics, colour by class) comes from the
prototype notebook, as reviewed in `docs/research/notebook-review.md` section 6; the code is new.

## Opening it

Open `graph.html` in a current browser (double-click, or `open out/graph.html`). With one graph it is
in the output folder; with several graphs it is `graphs/<file>/graph.html` (one per input file); with
`--combined` there is one page for the combined graph, showing the findings of all files. In
`report.html`, each finding that has a node offers the link "Graph" (one of the links between the views, see
"Links between the views" below) that opens the page with that node selected (the address ends in
`#node=<node identifier>`). `build-kg` writes the page without findings.
The address fragment `#layout=force` opens the page in the clustered view; it combines with a node, as
`#layout=force&node=<node identifier>`. `#node=<node identifier>&hops=<n>` (n from 1 to 8; a larger number
counts as 8, anything else is ignored) also applies the neighbourhood filter of "Show neighbourhood" around the
node, at that depth, then arranges the remaining nodes and centres the node; the side-by-side view uses it with
`hops=2`. A plain `#node=` only selects and centres, as before. The parameters may come in any order.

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
- **Path finder** (made visible in brief 091): select a node and press "Path starts here" in the panel on
  the right, then another and press "Path ends here". Each press shows at once what happened: the node gets an
  outline (bluish green for the start, reddish purple for the end) and a small label "start" or "end" above it,
  the "Path finder" section opens and names both ends, the status line and the node panel say what is set and
  what to do next ("Path start: P4711. Now select another node and press "Path ends here"."). As soon as both
  ends are set the shortest path is found and shown (the rest of the graph fades, the path is drawn in black and
  fitted to the window, its steps are listed). "Find shortest path" stays, to search again after ticking "Follow
  the direction of directed edges"; "Clear" removes the marks and the path. The search runs over the visible
  graph; when a neighbourhood filter hides the way, the result says that "Show everything" searches the whole
  graph. The search does not follow the four header relationships (has model, has metadata, has drawing, has
  plant item; brief 093), because through the model node they would join almost any two nodes in a few steps
  and hide the plant's own connections; the path finder section says so. A node that is reached only through
  them, such as the model node itself, therefore has no path. In the graph pane of `view.html` the path is also shown on the drawing (see "Side-by-side view").
- **Piping route** (briefs 098, 101): select a node on a piping connection (an equipment item, a nozzle, a valve, a
  tee, a pipe or an off page connector) and press "Route starts here", then another and press "Route ends here" (the
  two buttons are in the node panel of such nodes; any other node says "No route possible: this element is not on a
  piping connection in this file."). The route is
  drawn as the path is (the route is drawn in black and fitted to the window; since brief 105 the rest of the graph is not faded), the two ends get
  the outline and the words "start" and "end", and the "Piping route" section lists it in route order (see
  "Piping route between two elements" in the drawing view section). "Clear route" removes it. The generic
  path finder above is unchanged; the two show one result at a time. The route is searched in the route data of
  the page, which covers the whole graph, so a filter or the node limit does not hide a way; nodes of the route that
  the page does not show are counted under the section heading, and the list is complete. **A route stays in the graph pane** (brief 105): while a route is set, every node of the
  route that no filter hides stays visible, whatever is selected. Selecting an element (in the drawing, through the
  fragment of the graph frame, or in the graph pane) then adds its neighbourhood, at the depth of the pane (`hops`,
  default 2), to what is shown instead of replacing it; the route and the earlier additions stay, and "Showing the
  route and the nodes within 2 step(s) of the elements selected since" says so. The new nodes are placed next to a
  node they hang on; the nodes already shown do not move. **Layout of a route** (brief 106): the route's nodes lie on
  one straight horizontal line in route order, start on the left, 100 pixels apart, so the route edges cannot cross
  (several relationships between two consecutive nodes are drawn as a slight bundle). Every other shown node lies
  above or below the line, never on it: segments and systems above, everything else below, at the x position of the
  route node it hangs on (the middle of several), one row farther out for each step from the route; nodes of a row are
  80 pixels apart, a crowded row sends a node to the next row outward, a node that hangs on a node placed on one side
  stays on that side, and a node joined to nothing shown goes in an outer band below. A click adds nodes into the bands
  on free places and moves nothing; the layout is a preset one computed by the script (the vendored layouts cannot keep
  positions fixed through their packing and folding steps). The line is not wrapped: a long route is one line, and the
  view is always fitted to the whole route and everything added, at any zoom; the route nodes and the clicked elements
  keep their labels (the minimum font size for drawing a label is lifted for them, and their font grows to about ten
  screen pixels, at most 16 units), other nodes may lose theirs when the view is far out. **A selection while a route is
  set** adds the element, its shortest connection in the whole graph to the nearest node already shown (the header
  relationships are not followed), and its direct neighbours (one step, not the pane depth), so that nothing is detached;
  the added nodes hang in the bands at the x position of the route node they connect to, outward from what is there. A
  node joined to nothing shown (only when the graph has no connection) goes in the outer band. Setting the route (both ends, a route found) starts the pane from the route alone, dropping the
  neighbourhood of the click made before it, and runs the placement once; without a route the layouts (dagre, clustered) are used as before, and "Clear route"
  returns to them. "Reset" under the neighbourhood
  returns to the route alone. "Clear route" restores the old behaviour: the next selection replaces what is shown.
  Without a route nothing changes. Nodes outside the route are not faded either; the route keeps its black thick
  line and its start and end marks.
- **Component statistics** for what is visible.
- Clicking a node or edge shows its class, name, tag, identifier, attached findings, properties and
  provenance. Under the node's name, and under each finding, are the links to the same element or finding in
  the other views (Report, Graph, Drawing, Side by side, XML; see "Links between the views").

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
nodes stand apart in a row with the drawing node (bottom left); the faint lines are the header relationships:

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

Public example C01V04-VER.EX01, the largest of the public examples (253 nodes, 515 edges; with the default rule pack six findings, five of them drawn on five nodes: four piping network segments and the drawing node; the sixth, META-FAIR-013, belongs to the file and has no node). It opens on the whole graph;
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

# Drawing view (drawing.html)

The drawing view shows the piping and instrumentation diagram (P&ID) itself, drawn from the Proteus graphics in
the DEXPI file by our own renderer (architecture decision record 0012; no third-party renderer and no code from
other renderers). The library writes it with `dexpi_kg.drawing.write_drawing_page(out_dir, drawing, graph, report,
options=PageOptions(title=..., report_href=..., graph_href=...))`: `drawing` is the drawing model or the path of the
DEXPI file, `graph` the knowledge graph of the same file, `report` the findings report object (as for
`graph.html`). The page is written through the safe writer. `dexpi-kg analyse` writes it for every file that gave a
knowledge graph, with the side-by-side page `view.html` beside it (layout below and in decision record 0009,
amendment of 2026-10-19); `--no-drawing` leaves both out, and `build-kg` writes neither (requirement FR-VIZ-006).

Like `graph.html`, it is one self-contained file: the SVG of the drawing, the CSS and a small script are inline,
nothing is loaded from the network, and the page holds no web address except the knowledge graph node identifiers
in its data block. The script uses no `eval`, no `new Function` and no event handler attributes, so it runs under a
Content-Security-Policy that allows the inline script by its hash. The same input always gives the same bytes.

## What is drawn

The rules are those of the research note `docs/research/proteus-graphics.md`, sections 2, 3 and 7. "Specification"
marks a rule from the DEXPI specification or the Proteus schema; "practice" marks a rule that the specification
does not state and that we took from the public examples, the reference pictures or the research note's checks.

| Construct | How it is drawn | Basis |
|---|---|---|
| Sheet | `Drawing/Extent`, y axis flipped (`y_svg = Max.Y − y`); without an extent the box of the content plus a margin, else A3 (420 × 297); background from `Drawing/Presentation` | y up: specification 1.4 section 13.1.2; origin at the lower left and the flip: practice (52 of 52 placements checked against the DEXPI 2.0.1 drawing of the same plant) |
| Units | the declared unit is ignored; a sheet whose larger side is under 100 units is scaled up by a power of ten (C02V03 and C03V04 by 1000) | practice (two of the three files declare millimetres but are drawn in metres) |
| `PolyLine`, `Line`, `CenterLine` | open polylines | specification 1.4 section 13.62 |
| `Shape` | closed polygon; `Filled="Solid"` filled in the line colour; `Hatch` as a light tint | specification 1.4 sections 13.25 and 13.63; the tint for `Hatch` is practice |
| `Circle`, `Ellipse` | circle; ellipse with its primary axis along `Reference` | specification 1.4 section 13.20.3 |
| `TrimmedCurve` | arc of its circle or ellipse, anti-clockwise from `StartAngle` to `EndAngle`, measured from the curve's `Reference` | specification 1.4 section 13.21.3 |
| Colour, line weight | `#rrggbb` from `round(255 × R/G/B)`; the line weight in drawing units, not scaled with a symbol | specification 1.4 sections 13.1.3 and 13.62.3 |
| `LineType` | dash patterns in multiples of the line width: `0` solid, `1` dot, `2` dash `[5, 7]`, `4` long dash short dash; `3`, `5`, `6`, `7` guessed; unknown values solid | `2` = `[5, 7]` from specification 1.4 section 13.17.2; the other patterns are practice (`UNVERIFIED`) |
| Placed symbol (`ComponentName`) | the catalogue entry with the same `ComponentName`, placed by: mirror (local x negated when `Axis Z < 0`), `Scale` (default 1, may differ in x and y), rotation to `Reference` (anti-clockwise), translation to `Location` | order of the operations, the mirror axis and the default scale: practice (checked against the DEXPI 2.0.1 drawing); only catalogue primitives are relative, everything else is absolute: practice |
| `Text` | at `Location`, horizontal half of `Justification` as start, middle or end; the baseline one text height below the anchor for `Top`, half a height for `Center`, on the anchor for `Bottom`; `TextAngle` turns the text anti-clockwise around the anchor; font size = `Height` | the nine justifications and the default `LeftBottom`: Proteus 4.1.1 schema; the baseline rule, the font size and the rotation: practice (the rule of the two reference pictures, see below) |
| Font | Calibri, then Carlito, Liberation Sans, Arial, sans-serif | practice |

**Not drawn**, counted and listed on the page under "Not drawn or drawn simplified" (there is no public sample
of any of them): `BsplineCurve`, `CompositeCurve`, surfaces (`Surface`, `BsplineSurface`, `CurveBoundedSurface`,
`Plane`), multi-line text (`String` children), a `Text` without `String`, a centre line with fewer than two points,
a `TrimmedCurve` without its curve. Drawn but simplified, also listed: a line break inside `String` (one line),
`SlantAngle` (not applied), `Hatch` (a tint), a `ComponentName` with no catalogue entry (a magenta cross at its
`Location` when the element has no drawing primitives of its own; see "The magenta cross" below). On the three public graphics files nothing is in
the list. DEXPI 2.0 diagrams (DEXPI XML) are drawn by a second reader, `src/dexpi_kg/drawing/dexpi_xml.py`, into the
same drawing model: y-down coordinates and clockwise angles are flipped, `ShapeUsage` is placed as a Proteus symbol,
each primitive belongs to the object its `RepresentationGroup` represents, and its own reasons for "not drawn" are
listed the same way (decision record 0012, amendment of 2026-12-20, G-01 to G-15).

Two further counts (brief 093):

- **"symbol in the shape catalogue has no geometry"**: an element is placed with a `ComponentName` whose catalogue
  entry has no drawable primitive, and the element has no drawing primitive of its own (the test of the magenta
  cross below; brief 094). Nothing is drawn for it, so before brief 093 it was neither visible nor counted.
  It is now counted once per such placed element, and it gets an empty box of the magenta cross's size at its
  `Location` (`class="symbol empty"`, a `rect class="empty-box"` without stroke and with `pointer-events="all"`):
  the box can be clicked, it locates the element ("own" position, grown to the minimum box), so the focus marks of
  brief 091 (dashed box, lines to the edges, wide outline) show where it is, and it is drawn dotted only while the
  element is in focus (focus colour), a neighbour (black) or on a path (amber). In a stand-alone `.svg` file the
  box is invisible. The legend explains it ("Small dotted box"). An element that uses such an entry but draws its
  own lines or texts is drawn by them, located by them, and gets neither the box nor the count (brief 094). Rule
  DEXPI-CONF-037 uses the same test.
- **"texts with a literal \n instead of a line break (drawn as written)"**: a `Text` whose `String` holds the two
  characters backslash and n (not a line break). The text is drawn exactly as written (user decision 2026-10-20);
  only the count is added. A real line break is still counted as "Text with a line break (drawn on one line)".

A text inside a catalogue entry is counted once per entry, not once per placement, like the other counts.

**The magenta cross** (brief 088) is drawn only when an element names a `ComponentName` that is not in the shape
catalogue **and** has no drawing primitives of its own. An element that carries its own lines and texts (for
example a `Label` with `Line` and `Text` children, as drawing tools write them) is drawn by those, without a cross,
and counted separately as "symbol name not in the shape catalogue; the element's own lines and texts are drawn". A
primitive is the element's own when it is reached without passing through another element with an `ID` or a
`ComponentName` (the nozzles of an equipment or a nested label do not count for the equipment), and only a
primitive that can be drawn counts (a `Text` without `String` does not). On the three public graphics files both
counts are 0.

**Legend.** "What the marks mean" (collapsed, in "About this drawing") explains every mark the page can show: the
magenta cross, the small dotted box of a symbol without geometry (brief 093), the dashed focus box with its pulse and
the fading lines to the sheet edges, the wide outline of the element in focus (brief 091), the element in focus in its
colour, the neighbours (a sky blue halo behind their own colours; the rest of the sheet not faded), the amber path from the graph pane or the piping route (brief 098), and the severity colours
(critical, important, minor, and blue for no finding).

**Compared with the reference pictures.** `tests/drawing/test_drawing_reference.py` compares our rendering of
C02V03 and C03V04 with the two stored reference pictures (`tests/fixtures/public/dexpi-1.3/reference-images/`,
y down, drawing units × 5000). Positions are compared, not pixels, within 0.5 reference units (0.1 millimetre on
these sheets): every one of the 47 placed symbols is at the same place with the same rotation and scale, and every
one of the 75 texts has the same string, anchor, size and rotation. The references put the baseline of a `Center`
text half a text height below the anchor and of a `Top` text one height below it, for every one of the 60 upright
texts. The first version of the renderer used `dominant-baseline` (`central`, `text-before-edge`), which puts the
middle or the top of the font's em box on the anchor, so these texts sat visibly higher than in the references;
the renderer now writes that baseline itself (`geometry.baseline_drop`), which also behaves the same in every
SVG renderer. For a turned text the references apply the drop along the sheet's y axis rather than across the
text; we apply it across the text (the 15 turned texts of C02V03 are compared by their anchors only). Font size =
`Height` matches the references, so no size factor is needed. Golden SVGs of C01V04, C02V03 and C03V04 are in `tests/drawing/golden/`
(regenerate with `UPDATE_GOLDEN=1`).

## Piping route between two elements (briefs 098, 101, 107)

When the element in focus is on a piping connection, its panel offers **Route starts here** and **Route ends here**.
Once both are set, the route between them is drawn in amber (class `onpath`, as a path from the graph pane), the
view fits it, the start is outlined in bluish green and the end in reddish purple, each with its word, and the
list is shown in the panel "Piping route". **Clear route** removes it. The page works on its own; inside
`view.html` the route is also shown in the graph pane (see "Side-by-side view").

**What a route is.** An end is any element that is a node of the route data and has a piping connection: an
equipment item (the route starts or ends at any of its nozzles with a piping connection), a nozzle with a piping
connection, a pipe off page connector, or any other piping item (valve, tee, pipe and other components). A nozzle,
component, pipe or connector end starts or ends at that node itself. A route follows the `CONNECTED_TO` links
between piping items (nozzles, pipes, components, off page connectors) and the links between an equipment item and
its nozzles; no other relationship (piping system membership, instrumentation, associations, header relationships).
It may pass through an equipment item that is not an end (brief 107): in by one of its nozzles and out by another.
Such a pass counts as two steps, into the equipment item and out of it, and both have no stated flow (the links between
an equipment item and its nozzles carry none), so they count as "flow unknown". A nozzle of an equipment item that is
not an end is entered only to pass through its equipment item, or left only after passing through it; a route does
not go from one piping link to another through such a nozzle. A nozzle end may pass through its own equipment item
(from Nozzle N1 of a pump through the pump and out by Nozzle N2). A route never passes through an equipment item that
is itself an end, and never through an off page connector, because a route covers one file; a connector may be an
end. The same element as start and end gives "The start and the end are the same element." and an end that lies on
the other (a nozzle and its own equipment item) gives "No route: Nozzle N1 is a nozzle of Pump P-101, so one end lies
on the other." without a search. A nozzle end is named with its equipment item ("Nozzle N1 of Pump P-101") in the
route header, in the "From … to …" line, in the "Start:" and "End:" entries and in the "no route" sentences, because
many nozzles share the name "Nozzle N1"; other elements keep their class and tag, or "(untagged)".

**Which route.** The route follows the flow: the route with the fewest steps against the flow the file states
(`FLOWS_TO`) is taken first, then among those the one with the fewest passes through equipment, then the one with
the fewest steps (a step is one `CONNECTED_TO` link, or the step into or out of an equipment item); among routes
alike in all three, the one with the lowest identifiers. A step whose flow is unknown, both ways (dual flow) or
contradictory counts as along the flow. So a route from an equipment item leaves it by a nozzle the flow leaves it
by (from tank T4750 of public example C01V04 only by Nozzle N2, into segment S1 towards ButterflyValve C1), and a
route against the flow is shown only when no route along it joins the two ends; the comments then say "No route
along the flow joins the two ends, so this route takes the fewest steps against the flow the file states." Among
routes alike in flow, a route that stays in the piping is preferred, even when a route through an equipment item
would be shorter.
The search is a shortest-path search (Dijkstra) on the cost "steps against the flow, then passes, then steps", from the end side, followed by a
walk from the start side that takes the move to the lowest identifier at each step. The comments (see below) say
"This is the shortest route found; longer routes may exist." or, when another route alike in passes and steps
exists, "This is the shortest of several routes with the same number of steps (the one with the lowest identifiers
is shown); longer routes may exist."

**The list.** It opens with one head line, "Route from A to B: 64 steps in 18 segments, through 1 equipment item."
(the last part only when the route passes through equipment), then the warning about contradicted links when there
is one (see below), then the list itself. For an equipment end: the equipment item, its nozzle, and at the other end
the last nozzle and the equipment item; a nozzle end is listed alone ("Start: Nozzle N1 of Pump P-101"). An end that
is a component, a pipe or an off page connector is listed inside its own segment, in the group with that segment's
heading, with the word "Start: " or "End: " on it (it is never listed outside the segments). When the end item's own
segment is not the segment of the adjacent link, it opens a group of its own, with that segment's heading, as a
junction component does. In between, for every segment entered a heading "Segment 3 of 18, line tag S1" ("Segment
3 of 18" when the segment has no line tag, "Segment 3 of 18: not identified" when the file does not say which segment
produced the link), then the components passed in that segment (class and tag, or "(untagged)"; pipes are listed as
components too), then the end as above. The line tag is the DEXPI segment number (`segmentNumber`); when that is
missing and the segment has a generic attribute `PipelineTag` (written by some exporters, not a DEXPI attribute), its
value is used. The heading no longer names the source of the line tag, the piping system line number or the order
evidence, and no sentence stands under a segment heading (brief 107). Each component carries the flow direction of the
step into it: "with the flow", "against the flow", "both ways (dual flow)", "direction contradictory in the file" or
"flow unknown", read from `FLOWS_TO` and its `directionEvidence` (a step has a direction only where the file states
the orientation of the segment or says dual flow). "Both ways (dual flow)" is shown only when the evidence is
`dualFlow`; when flow relationships exist in both directions for any other reason (the file's orientations
contradict each other, as in a `contradicted` segment) the step says "direction contradictory in the file" and the
flow line counts it separately. Pressing an entry selects that element.

**A pass through an equipment item** is its own entry between the two segments, "Passes through equipment item
Vessel V1 (in by Nozzle N1, out by Nozzle N3)", and, like every entry, a button that selects the equipment item. The
nozzle the route enters by is the last entry of the segment before, with the flow of the link into it; the nozzle it
leaves by is the first entry of the segment after, without a flow. The pass takes the place of the line "The route
passes from segment 2 into segment 3". `iris()` holds the equipment item in its place between the two nozzles, so the
drawing draws it in amber and the graph pane puts it on the route line; in the graph pane the two `HAS_NOZZLE` edges
of the pass are drawn as route edges.

**About this route.** Below the list one closed `<details>` element, "About this route", holds the general comments:
the shortest-route sentence, a sentence on the passes through equipment (when there are any), the number of segments
for each kind of order evidence ("Order evidence of the 18 segments on the route: 12 stated by the file, 6 taken from
the file order."), one sentence that explains the order evidence words, the flow line for the whole route ("with the
route on every step", "against the route on every step", "both ways on every step", "contradictory on every step",
"not stated on any step", or "mixed" with the counts), the one-file note and, when the route has a pipe, the note that
the place of the pipe pieces between components follows the file order. The element is built with `createElement` and
`textContent`. It keeps its open or closed state when the same route is shown again in the same page (for example when
a message from the other pane repeats it); a new route starts closed. Both `drawing.html` and `graph.html` use the
same list.

**Which segment a component is listed under.** A link of a route belongs to the segment that produced it, but a
component belongs to the segment that holds it (`HAS_ITEM`, `HAS_PIPE`; the route data lists them per item). When a
segment ends on an item of the next segment (end-to-end segments, a branch ending on a tee), the route enters that
item by a link of the first segment; the item is listed under its own segment, and a segment the route passes without
a component of its own says "The route passes this segment without a component of its own." Several segments often
share one line tag, so the segments are told apart by their number along the route: the headings read "Segment 1 of 7,
line tag …" (the full tag stays in each heading), the list says "The route passes from segment 1 into segment 2
(same line tag)." between two segments (with "(same line tag)" when they share it, instead of repeating it), and a component that belongs to another segment says "also an item of segment 3 of the
route" or "an item of segment 3 of the route", or "an item of a segment not on this route".

**A link the file does not support.** A step over a link that comes from a `contradicted` segment is kept in the
route and marked ("MARKED: this step uses a link of a contradicted segment"); the header then carries a warning
("This route uses a link the file does not support: …") with the number of marked steps; the warning stays above the
list, outside "About this route". Check them on the drawing.

**Elements that cannot be a route end.** The two buttons are offered only on an element that is on a piping
connection in the file: an equipment item with a nozzle that has a piping connection, or a node with a
`CONNECTED_TO` link. On an equipment item without such a nozzle (such as an impeller, a tube bundle or a displacer,
which have no nozzles) the panel says "No route possible: this equipment item has no nozzle with a piping
connection."; on any other element that has a node in the knowledge graph but is not in the route data
(instruments, signal lines, piping systems, a piping item without a `CONNECTED_TO` link, a nozzle without a piping
connection) it says "No route possible: this element is not on a piping connection in this file." Both in
`drawing.html` and in `graph.html`. An element without a node in the knowledge graph gets neither buttons nor note.
The route data holds every equipment item, nozzle and piped item; it is built whenever the file has at least one
`CONNECTED_TO` link, also without equipment (a file of piping only has route buttons on its components), and is
empty (`{}`) only when there is neither equipment nor a link.

**The meaning of each order evidence value** (`orderEvidence` of the segment in the knowledge graph; a description
of the file, not a finding):

Since brief 107 the list no longer carries these sentences under each segment; one sentence in "About this route"
says what each word of the order evidence count means (in the words of the second column).

| Value | Meaning | When |
|---|---|---|
| `stated` | Order stated by the file: the segment's connection names both ends, and at most one component lies between them. | The connection names a resolved source item and a resolved target item, and at most one piping item that is not a pipe (centre line) in the segment's own chain is neither of them. |
| `fileOrder` | Order taken from the order of the elements in the file. DEXPI 1.3 does not state it explicitly; check it on the drawing. | Both ends are stated and resolved, and two or more such items lie between them (pipes are not counted: the place of a pipe piece between components follows the file order). |
| `unknown` | Order unknown: the file does not state where this segment starts or ends. | No connection, or the source item or the target item is missing or unresolved. |
| `contradicted` | Order not reliable: a stated end of the segment lies inside it. | A stated end is an item (not a pipe) of the segment's own chain but not at the matching end of it. Tested first, so it wins over `unknown` and `fileOrder`. The chain is built as before and then holds an edge the file does not support. |

The chain can hold a link that the file does not support in other cases too, not only in `contradicted` segments. When a
pipe stands before a stated end in the file (chain: pipe, V1; stated start V1), the order evidence stays `stated`, because
pipes are not judged, but the builder puts V1 in front of the chain again, so the pipe becomes a side branch of V1 with
two opposite flow relationships: the step is shown as "direction contradictory in the file", and the route over V1 does not
pass the pipe.


**No route.** The panel says why in plain words: "there is no piping connection between A and B in this file" (not
even through equipment), or "has no nozzle with a piping connection". Since brief 107 there is no failure "the route
would have to pass through another equipment item": such a route is now found and marked. It then lists, for each end, the off page connectors reachable from it without passing through any
equipment item, with their segment (its line tag, when it has one), the piping system line number and the target drawing and connector
number, because the route may continue on another sheet. The target drawing is the DEXPI referenced drawing number
of the connector reference; when that is missing, the value of a generic attribute of the connector with an empty
name (written by some exporters; the list says "from a generic attribute with an empty name, not a DEXPI
attribute"); when neither exists the list says "target drawing not in a DEXPI attribute". The label text of the
connector is not in the knowledge graph, so it is not used as a further fallback. A route covers one file.

**Data.** The route data is its own block (`<script type="application/json" id="route-data">`, written by
`dexpi_kg.viz.routes.build_route_data`, the same in `drawing.html` and `graph.html`): equipment, nozzles and the
piping items with a connection, the `CONNECTED_TO` links with their segment and direction, the segments with
their order evidence, and the off page connectors. It holds only what the list shows, is sorted, and is the same
bytes for the same input. The search and the list are one script, `routes.js`, in both pages.

## Where an element is

Each drawn primitive belongs to the nearest element with an `ID` outside the shape catalogue that is not a label
or another annotation (`data-owner` in the SVG; the label or annotation is `data-annotation`). An element is
located by its own geometry (symbol, centre lines, other primitives outside its labels, or a node position);
otherwise it borrows a location, in this order, from its labels (and texts that name it by `ItemID`), its parts,
its nearest located parent, or the elements named in its `Association`s. The page then says "Shown at the position
of its label / its parts / its parent / the items associated with it: …". Every box is at least 1 % of the larger
side of the sheet. A borrowed location that covers more than a quarter of the sheet area is treated as "cannot be
located" (practice: on the public files this drops the plant sections of C02V03, 29 %, and C03V04, 56 %, and the
area of C03V04, 56 %, whose highlight would cover most of the sheet). The page lists the elements that cannot be
located.

## Highlight from `#node=`

The page reads the same fragment as `graph.html`: `drawing.html#node=<identifier>`, where the identifier is the
knowledge graph node (or edge) identifier, percent-encoded. The page data maps each node to the `ID` of its
source element (`sourceElementId`, through `KnowledgeGraph.source_index()`), and that `ID` to where it is drawn. A
highlighted element is drawn in the colour of its most severe finding (the colours of `graph.html`: critical
`#67000D`, important `#CB181D`, minor `#EF6548`; blue `#0072B2` when it has no finding) with a dashed box around
it; its neighbours within two steps in the knowledge graph keep their own colours and get a sky blue halo (`#56b4e9`, half opaque) behind them. The rest of the sheet is not faded
(brief 104): what is highlighted gets a wide outline on copies of its own drawn lines that keeps its width on screen at
every zoom level (focus 10 pixels, path and route 8, neighbours 6; text stays unstroked and is set in bold). Only the
drawing of the node itself is highlighted: an element shown at the place of its parent or of associated items is not,
because that drawing belongs to other nodes. A pipe has no Proteus ID; its centre line is drawn by the segment that
holds it, and is highlighted as the pipe (page data `pipes`); a `CenterLine` that carries an `ID` of its own is drawn
and located under that `ID`, so only that pipe piece lights up. A node's own drawing excludes the labels and the
annotation items (symbols, bubbles, arrows) nested in it, which may be the drawing of other nodes.
The header relationships (has model, has metadata, has drawing, has plant item) are not followed, because through
the model node they would make every element a neighbour. The first element in focus (while the whole sheet is
shown) is framed: the view zooms to the union of the boxes of the element and its neighbours plus a margin. After
that the view keeps its zoom and only pans so that the next element is in the centre; it zooms out only when the
element does not fit in the view ("Reset view" starts again with the whole sheet; brief 091).

**Finding the element at any zoom** (brief 091). Besides its colour, the element in focus gets a wide outline in
the focus colour on copies of its own lines and texts (7 pixels on the screen whatever the zoom, at 40 % opacity,
in the overlay above the drawing, so a click still reaches the drawing), the dashed box pulses three times in 1.5
seconds when the focus changes, and two dashed lines through the element run to the edges of the sheet and fade
after about three seconds, so a small element is found even when zoomed out. With "reduce motion" set in the
operating system there is no pulse or fade (the box is drawn thicker and the lines stay faint). An edge identifier
highlights both end nodes. The panel on the right ("Element
in focus") describes the element, lists its findings, the "shown at the position of" note, and how many neighbours
are drawn. An element that cannot be located is described, and the whole sheet is shown.

**What the element is** (brief 088). A generated `ID` does not tell a user what they are looking at, so the panel
shows, from the knowledge graph and the drawing model (the file is not read again), with the same terms as the
node panel of `graph.html` (requirement FR-VIZ-002):

- a title: the readable name, then the DEXPI class, for example "H1007 — PlateHeatExchanger". The name is the
  node's identifier property (tag, sub tag, line number, segment number and so on, as the knowledge graph schema
  names it), else the text of a label that refers to the element on the drawing (a text in its `Label`, or one
  that names it through `ObjectAttributesReference`), else its `componentName`; without any, "PipingNode without
  tag or name". The DEXPI class is the `ComponentClass`; the knowledge graph class is listed too when it differs
  (for example `PipingComponent` for a `GlobeValve`);
- the owner chain through the composition relationships whose owner is a plant object, up to the piping network
  segment or at most three owners, for example "nozzle N1 of centrifugal pump P4711" or "piping node of nozzle N6
  of tank T4750";
- the Proteus `ID`, the file and the line where the element starts, and the node identifier;
- up to ten generic attributes with a value, names in words ("fluid code" for `FluidCodeAssignmentClass`), with
  "N more in the XML" when there are more; collapsed, so that the findings stay in view in a narrow pane.

Each attribute name is stored once per page. On C01V04 the descriptions add 44 042 bytes (the page went from
181 729 to 232 971 bytes, including the legend and the script); E01V02 (no graphics) from 20 443 to 27 757 bytes;
the 50 000-item benchmark plant (no graphics: only the elements with findings are described) from 1 827 489 to
2 893 199 bytes. Every text is written with `textContent`. A click on a drawn item selects its element (it sets the
fragment); "Clear highlight" removes it.

Selecting in the drawing (brief 108). Most symbols are unfilled outlines and many lines are one pixel wide, so a click
does not have to land exactly on a drawn line. A click (or a tap) selects the element the user most likely means:
- an element whose drawing is under the pointer, or within 8 screen pixels of it (measured from the drawn edge of
  the line; the same 8 pixels at every zoom level);
- or an element whose area holds the point: the box of a symbol (a valve, an instrument bubble, a vessel) or a closed
  shape (a circle, a text), so the inside of a symbol is clickable;
- when several qualify, the most specific: an element under the pointer or touched inside its own area, smallest
  first (a valve wins over the segment that holds it, a nozzle over its equipment item); else the nearest within the
  8 pixels, then the smallest; else the smallest area that holds the point. An element's size is the larger side of
  the box of its drawing; equal candidates are ordered by identifier.
- A click on empty paper (nothing within 8 pixels, inside no area) selects nothing; an open line, such as an
  L-shaped pipe, has no area, so the paper inside its corner stays empty.

The drawn geometry is read once, at the first hover or click, in one walk over the drawing (transforms composed
along the way, arcs computed from the path data, text as its box), and kept in a grid of square cells (1/64 of the
sheet's larger side) in drawing units. On a synthetic sheet of 5 657 drawn shapes in headless Chrome that first read
takes about 31 milliseconds, a click about 1 millisecond and a hover frame about 0.3 milliseconds (median; handoff
108).

Hover preview: while the mouse moves over the drawing, the element that a click would select gets a light grey-blue
outline (the overlay group `hover-halo`, 4 pixels, thinner and lighter than the neighbours' halo, without group
opacity), its name appears beside the pointer in the same words as the panel's element name, and the cursor becomes a
pointer (the grab hand elsewhere). It is updated at most once per animation frame and hidden when the pointer leaves
the drawing, while dragging and on the wheel. It changes nothing else: not the focus, the route, the halos or the
fragment, and it sends no message to `view.html`. A touch screen or pen has no hover: a tap uses the same tolerant
pick. Dragging still pans and a click that does not move still selects (brief 107).

Pan and zoom: the mouse wheel zooms around the pointer, dragging pans, "Reset view" shows the whole sheet. The view
changes at most once per animation frame (brief 107): the wheel steps and drags that arrive between two frames are
queued and applied in order at the next frame, from one reading of the drawing's place on the screen
(`getBoundingClientRect`, with the fitting of the viewBox computed as `preserveAspectRatio` "xMidYMid meet" does), so
the final view is the same as when each event was applied at once; anything else that sets the view applies what is
queued first. Before, each event set `viewBox` at once and the next event read `getScreenCTM`, which made the browser
lay out the whole sheet again for every event; a trackpad sends several events per frame. The halo groups have no group
opacity (the copies carry `stroke-opacity`), and on a file with a dark sheet the stage behind and around the sheet
takes the sheet's colour while the file colours are shown, so a part not yet painted shows dark, not white.

## Files without graphics

32 of the 35 public DEXPI 1.3 examples carry no drawing information (no `Drawing`, no `Position`, no shape
catalogue); only C01V04, C02V03 and C03V04 do (research note section 4). For such a file the page shows the empty
sheet with the notice "This file contains no drawing information (no Proteus graphics). Nothing to show." and the
number of elements with an identifier by type. It never falls back to the graph (architecture decision record
0012, decision 2). A file that cannot be read gives the page with "The file could not be read" and the reason.

Since nothing can be drawn or highlighted on such a page, it carries only what its side panel shows (brief 087):
the notice, the counts by type, and the findings keyed by node or edge identifier, each with its severity, rule,
title and message. There is no Proteus `ID` per node and no adjacency, and the node list holds only the two ends
of each edge with findings, plus the description of each element with findings (brief 088, keyed by node
identifier, with its Proteus `ID`). `drawing.html#node=<identifier>` still works: the panel describes the element, says
that the file contains no drawing information, and lists the element's findings (for an edge, also those of its
two ends). On the generated benchmark plant of 50 000 plant items the page went from 9 341 841 to 1 827 549 bytes;
on the public example E01V02-VER.EX01 from 20 819 to 20 497 bytes (default rule pack). Pages of files with
graphics are unchanged.

## Screenshots

Public example C01V04-VER.EX01, whole sheet (headless Chrome, 1 600 by 1 000):

![Public example C01V04 in the drawing view](images/drawing-C01V04.png)

The same drawing opened at `#node=` of piping network segment `PipingNetworkSegment-20` (taken about 1.4 seconds
after opening, so the box is still pulsing and the two lines through it to the sheet edges have not yet faded), which
has a minor finding (DEXPI-CONF-031, a connection with only one end): the segment in the colour of a minor finding
with its wide outline and its box, its neighbours within two steps (the heat exchanger H1007 with its nozzle N3 and
data table, the piping network system label) with a sky blue halo, the rest of the sheet unchanged. The header shows the link set with "Drawing"
as the current page. The panel names it "S1 — PipingNetworkSegment", "piping network segment S1 of piping network
system 47130", with its Proteus `ID`, file and line 1946, the links to the other views, its eight attributes
(collapsed) and its finding with the same links:

![A highlighted element in the drawing view](images/drawing-C01V04-highlight.png)

Public example E01V02-VER.EX01, a file without graphics:

![A file without graphics in the drawing view](images/drawing-no-graphics.png)

# Side-by-side view (view.html)

`view.html` shows the drawing (left, 60 % of the width) and the knowledge graph (right) of one file, side by side
(architecture decision record 0012, decisions 8 and 9; requirement FR-VIZ-008). Open it from the report: every
finding with a node or edge identifier has, among its links to the other views, "Drawing" and "Side by side"
(requirement FR-VIZ-007), which open `drawing.html` and `view.html` at `#node=<percent-encoded identifier>`.
The local user interface lists the pages on the run page (report, side-by-side view, drawing, graph, and the XML
source view when it is written).

**Where the pages are.** One pair per file, always with that file's own graph:

| Run | Graph page | Drawing and side-by-side pages |
|---|---|---|
| One graph | `graph.html` | `drawing.html`, `view.html` beside it |
| Several graphs | `graphs/<file>/graph.html` | `graphs/<file>/drawing.html`, `graphs/<file>/view.html` |
| `--combined` | `graph.html` (combined) | `drawings/<file>/drawing.html`, `drawings/<file>/view.html`; the graph pane shows `../../graph.html` |

With `--combined` the graph pane holds the whole combined graph, filtered to the element's neighbourhood; the
combined graph keeps the node identifiers of each file, so the same identifier works in both panes.

**What it does.**
- The page's own fragment `#node=<identifier>` names the element. The drawing pane opens at
  `drawing.html#node=<identifier>`; the graph pane at `graph.html#node=<identifier>&hops=2`, so it shows the
  element with its neighbours within two steps, arranged and centred. A small header names the file and the
  element and offers the links between the views for it (Report, Graph, Drawing, XML; "Side by side" is this
  page, shown as text). The element is named as
  the drawing pane describes it (brief 088): title, owner chain, Proteus `ID` and line, for example "Element: S1 —
  PipingNetworkSegment · piping network segment S1 of piping network system 47130 · ID PipingNetworkSegment-20,
  line 1946"; the node identifier is the tooltip. The drawing pane sends this as a message
  `{type: "dexpi-kg-describe", node, title, detail}`; `view.html` accepts it only from the drawing frame and only
  for the element it currently shows, and writes it with `textContent`.
- A click on a drawn item in the drawing pane, or a tap on a node (or on an edge with findings) in the graph pane,
  selects that element in the other pane too. The pane where the selection was made is left alone: the drawing
  keeps its zoom, the graph keeps its arrangement and filter, so it does not jump on every tap. A selection made
  in the drawing, or a new fragment of the page, moves the graph pane to the new element's neighbourhood.
- Only the fragment of a pane's address changes, so no pane is loaded again (checked in the browser).
- Inside the panes, the links between the views (in the drawing's header and panel, in the graph's node panel)
  and the graph's "Findings report" replace the side-by-side page rather than opening inside the narrow pane
  (`target="_parent"`; there the pane's own view is a link too, opening that page alone;
  set only when the page is a pane of `view.html`, recognised by its frame name `dexpi-kg-view-drawing` or
  `dexpi-kg-view-graph`). In a pane, the graph page puts its canvas above its controls when the pane is narrow.
- The graph pane is laid out for its small size (brief 087), again only when the page is a pane of `view.html`:
  the canvas fills the visible height of the pane, the control sections start collapsed, and the notice and the
  large-graph hint are one short line each (the hint reads "Large graph: <n> nodes. Search and filters are in the
  controls.", and is left out while the pane shows a neighbourhood from `hops=`). After the layout the whole
  neighbourhood is fitted to the pane with a margin of 40 pixels and the element is selected without zooming in on
  it, so no neighbour is cut off. The stand-alone `graph.html` keeps its behaviour (open controls, the full hint,
  the node centred at a zoom of at least 1); its bytes change only by the added template code.

**XML panel** (brief 089). When the file's `source.html` is written, a panel under the two panes (about a third
of the height; "Hide XML" collapses it to its bar) shows the XML lines of the element in focus and follows every
selection, from either pane or from the fragment. For an element with findings it shows the element's lines with
three lines of context, its own lines marked with a yellow band (an element longer than 40 lines shows its first 40
lines, a note on the lines left out and its last line); "open the whole file at this line" opens `source.html` at
the element. For any other element it shows the line range and a link "Open lines n to m in the XML view": only the
lines of elements with findings are in the page, so that `view.html` stays small for large files (the line range of
every node is in the page, as in `source.html`). The header link "XML" opens the whole file at the element in focus.

**The path on the drawing** (brief 091). When the path finder of the graph pane shows a path, the graph page posts
`{type: "dexpi-kg-path", nodes: [<identifier>, ...]}` to `view.html`, which accepts it only from the graph frame,
keeps only non-empty strings (at most 5 000) and posts it on to the drawing frame (again when the drawing frame
loads). The drawing accepts it only from its parent window: the drawn elements of the path's nodes turn amber, the
rest of the sheet keeps its look and the amber elements get a bold outline, the view fits the drawn part of the path, and the panel says how many of the path's nodes
are drawn ("Path from the graph: 4 node(s), 3 of them drawn in amber; the others have no place on this drawing."):
nodes without a place on the drawing, such as the model node, are counted but not drawn. "Clear" in the path
finder sends an empty list, which removes it. The element in focus does not change.

**The piping route in both panes** (brief 098). When a pane sets a route, it posts `{type: "dexpi-kg-route", from:
<identifier or "">, to: <identifier or "">}` to `view.html`, which accepts it from the window of one of its two
frames only, keeps only strings (at most 2 000 characters) and posts it on to the other pane (again when a frame
loads). A pane accepts it only from its parent window and only for identifiers of elements that can be a route end (an equipment item with a piped nozzle, or a node with a piping link), searches the
route itself in the same data with the same script, and does not send it back; so both panes draw the same route
and both lists agree. "Clear route" in either pane sends two empty strings.

**How the panes talk.** Pages opened from the file system cannot read each other's content in Chrome, so the panes
send messages: a selection inside a pane posts `{type: "dexpi-kg-select", node: <identifier>}` to `view.html`
(target origin `"*"`, because a page opened from the file system has no origin to name; the message holds only the
identifier). The graph page does not send a selection it read from its own fragment, so nothing echoes.
`view.html` accepts a message only from the window of one of its two frames, with that type and a non-empty
string; it then sets its own fragment, and the fragment moves the other pane. When the graph pane must be moved
back to the element it was last sent to, the fragment is written in the other order (`#hops=2&node=...`), since
the same fragment again would not reach the page.

**Security.** Like the other pages, `view.html` is self-contained: no network resource, one inline script, no
`eval`, no `new Function`, no event handler attributes, texts set with `textContent`. Under the local server's
Content-Security-Policy (inline scripts by hash, `frame-src 'self'`, `frame-ancestors 'self'`) it runs without a
violation, also inside the run page's frame (three levels of frames). Checked in headless Chrome from the output
folder (one file, several files, `--combined`) and through `dexpi-kg serve` (brief 086 handoff).

Public example C01V04-VER.EX01, opened at `PipingNetworkSegment-20` (minor finding DEXPI-CONF-031), from the
output folder (headless Chrome, 1 600 by 1 000), after a selection made in the graph pane (brief 091): the nozzle N3
of the plate heat exchanger H1007 was chosen in the graph pane, which kept its arrangement (the nine nodes within two
steps of the segment `S1`); the drawing kept its zoom and panned to the nozzle, which is outlined, boxed and crossed
by the two fading lines; the header, the drawing panel and the XML panel follow the nozzle, and the header, the
drawing's header and the panel offer the links between the views:

![The side-by-side view of public example C01V04](images/view-C01V04.png)

# XML source view (source.html)

The page `source.html` shows the text of one input file with line numbers, so that the user can read the XML file
itself and see the lines where an element or a finding is defined (requirement FR-VIZ-009; brief 089). The package
`dexpi_kg.source` reads the text and writes the page; `analyse` writes it for every file and links it from the other
pages (see "In the outputs" at the end of this section).

## The text and its lines

`read_source(path, tree=None)` reads the file as bytes and decodes it by its byte order mark, by the byte pattern of
UTF-16 without a mark, or by the `encoding` of its XML declaration (UTF-8 when there is none). The text is never
interpreted. Lines are counted as libxml2 counts them (measured with lxml 6.1 and libxml2 2.14): `\n` and `\r\n` end
a line, a lone `\r` does not (the page shows it as the symbol ␍), and neither do U+0085 or U+2028. So line *n* on the
page is the line *n* that a finding reports. A file that cannot be read or decoded, or an empty file, gives a page
with a message and no lines.

## Element line ranges

Why the page does not use the XML parser's lines: libxml2 gives each element one line, the line of the `>` that
closes its start tag (a start tag over several lines reports its last line), and nothing for the end tag. Above line 65 535 even that line is not reliable: depending on
what precedes the element it is exact, one line too high, or 65 535 itself (`xmlsafe.element_line` corrects only the
"one too high" case). The ranges therefore come from one pass over the decoded text with a small tokenizer that
recognises comments, CDATA sections, processing instructions, the document type declaration with its internal
subset, and quoted attribute values that contain `>`; a stack of open elements gives each end tag its element. The
*k*-th start tag is the *k*-th element of the parsed tree. As a check, the numbers must agree, every start tag must be
closed, and below line 65 535 the line of each start tag's `>` must be the line libxml2 reports; when the check fails
the page falls back to that one line per element and says so. A file that cannot be parsed still shows its text, but
only `#line=` works. Elements are found by `ID` and by canonical XPath (an attribute step names its element);
knowledge graph nodes through their source XPath, else their source `ID` (`node_ranges`). A finding's range comes
from its XPath, else its `elementId`, else its line.

Since brief 090 the scanner lives in `dexpi_kg.readers.elementlines` and the readers take every element line
from it too: a finding's line (and a schema validation error's line) is the first line of the element's start tag,
exact for any file length, so it is the first line of the range this page highlights. When the check fails the
readers fall back to libxml2's line, and the file's entry in the findings report says so in its note.

## The page

- **Opening.** `#node=<identifier>` highlights the lines of the node's source element (from the first line of its start
  tag to the last line of its end tag, with a blue band and a rule above and below) and scrolls them to the upper part
  of the view; `#line=<n>` and `#line=<n>-<m>` highlight lines (a number beyond the end is taken as the last line).
  The line under the toolbar says what is highlighted, naming the element by its readable title (brief 088, for
  example "S1 — PipingNetworkSegment: lines 1946 to 1972."), not by its identifier; an element without data of its
  own is named by its identifier. `#finding=<finding identifier>` (the "XML" link of a finding, brief 091)
  highlights the finding's lines and puts its element in focus ("Finding DEXPI-CONF-031 (minor) at S1 —
  PipingNetworkSegment: line 1971."); a `line=` given with it wins (the report knows the lines).
  `#node=<identifier>&line=<n>-<m>` keeps the element in focus and highlights the lines. The header offers the
  links between the views for the element in focus. Lines chosen on the page (a line number, "go to line", a
  finding's "show lines") keep the element in focus; when the first chosen line lies inside another element, the
  line says so ("Line 2010 is inside S1 — PipingNetworkSegment (lines 2003 to 2029).") and offers "use this
  element", which puts that element in focus. The titles are in the page data once each, with an index per node
  (`titles`).
- **Reading.** Only the rows in view (and four above and below) are in the document, a simple virtual list, so the
  page opens as fast for 300 000 lines as for 300. A line longer than 4 000 characters is cut, with a button "show the
  whole line". Click a line number to highlight that line; Shift-click to extend the highlight.
- **Search.** Plain text (no patterns), optionally matching case; Enter or "Next" finds the next match, Shift+Enter or
  "Previous" the one before, wrapping around; the status says how many matches the file has. Ctrl+F or Cmd+F moves to
  the search box, because the browser's own search sees only the rows in view. "Go to line" takes `n` or `n-m`.
- **Findings.** A finding whose location has a range puts a mark in the gutter at the first line of the range, in the
  colour of the highest severity on that line with its first letter (C, I, M). Hovering shows the rule and title of
  each; a click opens a list with the message and a button that highlights the finding's lines.

**Security.** The page is self-contained: nothing from the network, one inline script, no `eval`, no `new
Function`, no event handler attributes; every text the script shows is written with `textContent`. The file's text
is embedded once, as one JSON string in a `<script type="application/json">` block, in which `</` is written `<\/`
and `<!` is written `\u003c!`, so no text in the file can end the block or start a script. The page data (node
ranges, findings, links) is a second JSON block written as `graph.html` writes its data. The same input always gives
the same bytes.

**Size and speed.** The text block is about the size of the file (quotation marks become `\"`); the node ranges are
stored as one shared identifier prefix, the identifier ends and a flat list of line numbers. Measured in headless
Chrome 150 (macOS, window 1 400 by 900, page opened from the file system, four runs each):

| File | Lines | File size | Page size | First paint | Lines shown |
| --- | ---: | ---: | ---: | ---: | ---: |
| Benchmark plant, 50 000 items, opened at `#node=` | 304 477 | 23 959 188 bytes | 30 315 347 bytes | 0.11 to 0.16 s | 0.48 to 0.56 s |
| Synthetic, opened at `#line=150000-150002` | 199 999 | 9 786 330 bytes | 10 811 326 bytes | 0.12 to 0.15 s | 0.36 to 0.45 s |

"First paint" is the header and toolbar; "lines shown" is the end of the script, which parses the text, draws the
visible rows and highlights the range. A search over the benchmark plant takes about 0.1 seconds. Reading the
benchmark file and its ranges in Python takes about 2 seconds (0.4 of them the parse, which `analyse` skips: it
passes the tree the reader already made, see "In the outputs").

**For the `view.html` panel.** `excerpt(ranges, node, context=3)` returns the lines of one element (by line range,
XPath or `ID`) with three lines of context from the text already read; an element longer than 40 lines shows its first
40 lines, a gap and its last line, and a line longer than 400 characters is cut with an ellipsis.

## In the outputs (brief 089, part 2)

- **Where.** `dexpi-kg analyse` writes `source.html` for every file that gives a knowledge graph, in the same folder
  as the file's drawing pages: the output folder for one graph, `graphs/<file>/` for several, `drawings/<file>/`
  with `--combined`. With `--combined` and `--no-drawing` the page still goes to `drawings/<file>/source.html`
  (the folder then holds only `source.html`), so its links and the `meta.sourcePages` of `graph.html` are the same
  with and without drawing pages; only the drawing and side-by-side links are left out. The file is read
  once for the page, the report links and the panel of `view.html`, from the tree the reader already parsed.
- **Links to it.** The "XML" link of the links between the views (brief 091). `report.html`: for every finding whose
  location has lines (XPath, element `ID` or line) or a node, to
  `source.html#finding=<finding identifier>&node=<identifier>&line=<n>-<m>` (the parts that are known).
  `drawing.html`: in the header, in the panel and under each finding. `graph.html`: in the node panel and under each
  finding (the page data names each file's source page, `meta.sourcePages`; with `--combined` that is
  `drawings/<file>/source.html`). `view.html`: the XML panel (see "Side-by-side view") and the header. In a pane
  of `view.html` the links open in place of the view.
- **Switching it off.** The page holds a full copy of the input file's text. `--no-source` (option of `analyse`) or
  `source = false` in the `[output]` table of the configuration file leaves it and every link to it out.
- **Sizes and times** (default rule pack):

  | File | `source.html` | `view.html` without → with the panel | Panel data |
  | --- | ---: | ---: | --- |
  | C01V04-VER.EX01 (6 832 lines) | 516 822 bytes | 13 611 → 46 097 bytes | line ranges of every node; lines of the elements with findings |
  | Benchmark plant, 50 000 items (304 477 lines) | 30 315 963 bytes | 13 615 → 6 110 046 bytes | node ranges 3.29 MB (72 722 nodes), lines 2.73 MB (25 008 lines for 4 545 elements with findings), excerpt runs 0.10 MB |

  In headless Chrome the benchmark's `view.html` shows the panel at about 0.25 seconds (the end of its own
  script); its two frames, unchanged by this brief, finish loading after about 8 seconds. In Python the source
  steps of the benchmark take about 4.4 seconds (reading and ranges 2.9, the page 1.0, the panel data 0.5).

# Links between the views (brief 091)

Every page that shows an element or a finding offers the same links for it, in the same order and with the same
words: **Report, Graph, Drawing, Side by side, XML**. Each opens that view on the same element, and for a finding on
the same finding where the view can show one:

| View | Element | Finding |
|---|---|---|
| Report (`report.html`) | `#node=<identifier>`: only that element's findings, with the line "Showing the n findings of <element title>; show all" | `#finding=<finding identifier>`: the finding is marked and scrolled into view ("Marked: finding F-… (rule) of <element title>.") |
| Graph (`graph.html`) | `#node=`: selected and centred | its element |
| Drawing (`drawing.html`) | `#node=`: highlighted | its element |
| Side by side (`view.html`) | `#node=` | its element |
| XML (`source.html`) | `#node=`: its lines | `#finding=` (and `line=` from the report): the finding's lines, its element in focus |

A finding without an element opens only in the report and, when its lines are known, in the XML view.
`report.html#cause=<cause identifier>` opens that cause in the report's Causes section (record 0013); each
finding listed under a cause has the same links as in the list of findings.

**Where they are.** `report.html`: after each finding's location (the "Report" link marks the finding on the page
itself; a report written without any other view has no links). `graph.html`: under the node's name in the node
panel and under every finding (node panel and "Findings" tab). `drawing.html`: in the header (for the element in
focus, or the pages alone when nothing is in focus), under each element of the "Element in focus" panel and under
each finding. `view.html`: in the header, for the element in focus. `source.html`: in the header, for the element in
focus, and under each finding of a line's findings list. The page that shows the links names itself as text
("Graph" on the graph page), except inside a pane of `view.html`, where every link, the pane's own view included,
replaces the side-by-side page (`target="_parent"`, brief 086).

**Views that are switched off are not offered.** `--no-drawing` (or `drawing = false`) leaves out "Drawing" and
"Side by side" everywhere, `--no-source` (or `source = false`) leaves out "XML", and a page written without a report
has no "Report". Each page carries the addresses of the other views relative to itself: `meta.pages` in the data of
`drawing.html` and `source.html`, `pages` in that of `view.html`, `meta.drawingPages` and `meta.sourcePages` per
input file in that of `graph.html` (so a node of the combined graph links to its own file's pages in
`drawings/<file>/`), and the report writes its links itself. A test runs `analyse` with each switch and checks
every page's set and that every address leads to a page that was written (`tests/cli/test_navigation_outputs.py`).

**One definition.** The order, the words, the class of each link (`report-link`, `graph-link`, `drawing-link`,
`view-link`, `source-link`) and the fragment rule are defined once, in `dexpi_kg.viz.navigation`. The report writes
the links in Python with it; the four script pages get the same definition through `templates/navigation.js`, into
which the module writes the list, placed before each page's own script in the same inline script (so the local
server's Content-Security-Policy, inline scripts by hash, is unchanged). A test runs the script with Node.js and
compares its links and fragments with the Python ones (`tests/viz/test_navigation.py`). The identifiers are
percent-encoded as `encodeURIComponent` does it.

The piping route and its list are described under "Piping route between two elements" in the drawing view
section.

The path finder of `graph.html`, after "Path starts here" on P4711 and "Path ends here" on T4750 (public example
C01V04-VER.EX01, from the output folder, headless Chrome, 1 600 by 1 000): both ends are outlined and labelled, the
path is drawn in black and fitted, the node panel says what was found and offers the links between the views. The
path has 9 nodes and 8 edges and runs through the plant (nozzles, a pipe, the heat exchanger H1007 and a piping
network segment), because the header relationships such as has model are not followed (brief 093):

![The path finder of the graph page on public example C01V04](images/graph-path.png)
