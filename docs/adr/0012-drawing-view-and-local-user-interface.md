# 0012. Drawing view and local user interface

- Status: accepted for the user decisions it records (2026-10-12, 2026-10-18); the design details are the author's proposal, open to change by the briefs that build them
- Date: 2026-10-18
- Deciders: user (decisions 1 to 4 below), the project author (the rest)

## Context

On 2026-10-12 the user asked for two additions before the release (journal, "User request: user interface and drawing view for Phase 7"):

1. a user interface with a home screen, where a user picks a DEXPI file and sees the report, the knowledge graph and the drawing without using the command line;
2. a "Show in drawing" link next to "Show in graph" for each finding, showing the element on a rendering of the P&ID itself.

The analyser today reads no graphics: the Proteus reader builds the semantic model only, and the only visual output is `graph.html` (record 0010). Research note `docs/research/proteus-graphics.md` (brief 082) established what a renderer must handle:

- Only 3 of the 35 public DEXPI 1.3 examples carry graphics (`C01V04`, `C02V03`, `C03V04`). The other 32 have no drawing, no positions and no shape catalogue. The assumption of 2026-10-12 that "drawing data is the normal case" holds for files exported from drawing tools, not for the public example set. The tests of the renderer therefore rest on three public files plus synthetic files.
- The constructs used are few: polylines, centre lines, texts, labels, circles, arcs (`TrimmedCurve`), closed shapes, and symbols placed from the shape catalogue. The coordinate rules (y up, symbol placed by mirror, scale, rotation and translation; only catalogue primitives are relative) were checked against the DEXPI 2.0.1 reference drawing of the same plant: 52 of 52 placements match.
- Two of the three files declare millimetres but are drawn in metres; the renderer cannot trust the declared unit.
- Existing open-source renderers carry no licence, AGPL-3.0 or GPL-3.0 (section 6 of the note).

On 2026-10-18 the user pointed to their own earlier review app as a model for a side-by-side view: a DEXPI drawing panel next to a Cytoscape.js knowledge graph panel, the element in focus in colour, its neighbours in grey, the rest faded.

## Options considered

**Renderer**
- A. Reuse an existing renderer (DEXPI GraphicBuilder, pyDEXPI, ProteusXMLDrawing). Rejected by the user (2026-10-12); also excluded by their licences (none, AGPL-3.0, GPL-3.0) for an Apache-2.0 package.
- B. Port the user's earlier app. Rejected by the user (2026-10-18): design reference only, no code copied or translated.
- C. Our own renderer in Python that writes SVG. **Chosen.**

**User interface**
- A. A web framework (Flask, FastAPI). A new dependency with its own security surface, for a tool that serves one user on one machine.
- B. A desktop toolkit (Tkinter, Qt). Cannot show the existing HTML pages without an embedded browser.
- C. A small server from the Python standard library (`http.server`), bound to `localhost`, opening the user's own browser. **Chosen by the user (2026-10-12).**

**Side-by-side view**
- A. Drawing and graph for the chosen finding. **Chosen by the user (2026-10-18).**
- B. Two drawing panels for the two ends of a relation, as in the earlier app. Not chosen; a finding with two elements highlights both in the one drawing.

## Decision

**User decisions**
1. We write our own renderer from the Proteus graphics in the file. No third-party renderer, and no code from the user's earlier app (design reference only).
2. The drawing view is always offered. A file with little or no graphics gets the drawing view with what there is and a short notice; it is not replaced by the graph.
3. The user interface is a small local server written with the Python standard library, bound to `localhost`.
4. The side-by-side view shows, for a chosen finding, the drawing (element highlighted, neighbours in grey) next to the knowledge graph, both centred on the element. "Show in drawing" and "Show in graph" open this view. The earlier app's recovery rules and its accepting, rejecting and storing of new relations are not part of the analyser (user, 2026-10-18).

**Design (author)**

5. **Separate graphics reader.** A new package `src/dexpi_kg/drawing/` reads the Proteus graphics in a second pass over the parsed XML tree, with the same safe parser settings (`readers/xmlsafe.py`). It does not change the canonical model, the knowledge graph or any finding: rules are frozen, and the drawing is presentation only. It produces a small drawing model: sheet extent, primitives in drawing coordinates, and for each plant item with an `ID` its drawn primitives and a bounding box.
6. **What is drawn.** Everything listed in section 7 of the research note, items 1 to 9: sheet from `Drawing/Extent` with the y axis flipped; polylines and centre lines with colour, line weight and line type; texts with the nine justifications and the text angle; catalogue symbols as SVG groups with a mirror, scale, rotate and translate transform; circles, arcs and closed shapes. Constructs with no public sample (`BsplineCurve`, `CompositeCurve`, surfaces, multi-line text, `SlantAngle`) are counted and listed as "not drawn", not guessed. The declared unit is ignored; the sheet is scaled from its extent. DEXPI 2.0 diagrams are not rendered in version 1 (only one public file; extension point, as in record 0003).
7. **Locating an element.** Each drawn primitive carries the `ID` of the nearest plant item outside the shape catalogue that owns it. Bounding boxes come from the transformed geometry, with a minimum size. An element with no geometry of its own borrows a location from its parent, its children or its label, and the view says "shown at the position of …". An element that cannot be located at all is listed in the notice, and the view opens on the whole sheet.
8. **Output files.** `analyse` writes, next to `graph.html`:
   - `drawing.html`: one self-contained page per analysed file with the inline SVG, pan and zoom (wheel zoom around the cursor, drag to pan, a reset button), and a highlight read from the fragment `#node=<identifier>`, the same fragment `graph.html` reads;
   - `view.html`: the side-by-side page, drawing on the left (about 60 % of the width) and graph on the right, both opened at the same `#node=` fragment.

   `report.html` gets "show in drawing" and "show side by side" links next to "show in graph". The pages work from the output folder without the server, as `graph.html` does. Record 0009 gets an amendment for the new files.
9. **Highlight style** (design taken from the earlier app, in our own code): the whole sheet drawn faded; the element in focus in the colour of its finding's severity (the colours of `graph.html`) with a box around it; its neighbours within two steps in the knowledge graph drawn in full black; the view zoomed to the union of their boxes plus a margin. In the graph panel, the element in focus is larger with a border, and the panel shows its neighbourhood (the existing neighbourhood filter of `graph.html`) with the edge styles of `graph.html`.
10. **Local user interface.** A new command `dexpi-kg serve` starts a `ThreadingHTTPServer` on `127.0.0.1` (port chosen by the operating system unless `--port` is given) and opens the browser on the home screen. The home screen lets the user pick a DEXPI file (or several) from their machine and choose the rule pack; the browser sends the file to the local server, which runs the same `analyse` pipeline in-process into a new folder under a per-user working folder (not the repository and not the current directory unless `--work-dir` says so), then shows the report, the graph, the drawing and the side-by-side view. Earlier runs in the working folder are listed on the home screen.
11. **Security of the server.** Bound to `127.0.0.1` only; the `Host` header must be `127.0.0.1:<port>` or `localhost:<port>` (against DNS rebinding); state-changing requests must come from the same origin and carry a random token issued for the session; files are served only from the run folders through the existing safe path checks; uploads have a size limit; the XML security settings are unchanged; nothing is sent to another service. No new dependency.
12. **Determinism and tests.** `drawing.html` and `view.html` are byte-identical for identical input under `--no-timestamp` (document order, fixed number formatting, escaped text, no external references). Tests: unit tests per primitive and transform on synthetic files; golden SVGs for `C01V04`, `C02V03` and `C03V04`; a comparison of symbol and text positions against the two stored reference pictures (`tests/fixtures/public/dexpi-1.3/reference-images/`); the empty-sheet notice on a file without graphics; server tests for the host check, the token, path traversal and the size limit. Screenshots in `docs/visualisation.md`.

**New requirements** (to be added to `docs/requirements.md` with their acceptance criteria by the building briefs): FR-VIZ-006 drawing view, FR-VIZ-007 show in drawing, FR-VIZ-008 side-by-side view, FR-UI-001 local user interface, FR-UI-002 server security.

## Consequences

- The drawing view is real for files exported from drawing tools and nearly empty for the public example set; the documentation and the notice must say so, so that an empty sheet is not read as a defect.
- A second pass over the XML tree costs time and memory; it runs once per file and only when the drawing output is requested (default on, `--no-drawing` to skip). The benchmark of record 0009 is re-measured.
- The renderer interprets the coordinate rules of the research note. Where the specification is silent (text placement, line types beyond 0 to 4), it follows practice and says so in `docs/visualisation.md`.
- The server adds a long-running process to a command-line tool. Its security rules are tested, and it is not needed for any other output.
- Version 1 renders DEXPI 1.3 and 1.4 Proteus files; DEXPI 2.0 diagrams are a later extension.

## Sources

- `docs/research/proteus-graphics.md` (brief 082), sections 1, 2, 3, 6 and 7, and the specifications cited there (DEXPI 1.4 section 13; DEXPI 2.0.1 section 3.1.4; Proteus 4.1.1 schema).
- Journal entries of 2026-10-12 and 2026-10-18 (user decisions).
- Records 0003 (DEXPI version support), 0009 (output formats), 0010 (visualisation library).
- Python standard library documentation: `http.server` ("not recommended for production", security considerations), https://docs.python.org/3/library/http.server.html.

## Amendment 2026-10-20: the link names (brief 095)

Wording only; the decisions above stand. The context and decisions 4 and 8 name the links "Show in drawing",
"Show in graph" and "show side by side", and the requirement list names FR-VIZ-007 "show in drawing". Since
brief 091 every page offers one link set, defined once in `src/dexpi_kg/viz/navigation.py`, with the words
**Report, Graph, Drawing, Side by side, XML**: "Show in graph" is now **Graph**, "Show in drawing" **Drawing**,
"show side by side" **Side by side**, and the XML source page of brief 089 (record 0009, amendments of
2026-10-19 and 2026-10-20) is **XML**. In decision 4, the side-by-side view is the **Side by side** link; the
**Drawing** and **Graph** links open the stand-alone pages, and inside the side-by-side view a selection in either
pane moves the other pane (requirement FR-VIZ-008). FR-VIZ-007 is now worded "'Drawing' and 'Side by side'
links" (`docs/requirements.md`, draft 8.1).
