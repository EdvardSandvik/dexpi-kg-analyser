# Review of an earlier prototype notebook

Status: static review only; the notebook was not executed. Date: 2026-10-07. Mappings re-verified against DEXPI 1.3 and Proteus 4.1 / 4.1.1 RC1 on 2026-10-07.
Scope: an earlier, unpublished prototype notebook by another author, read as a design reference. Cell indices are 0-based, as in the notebook JSON.

## 0. Sources and how to read this document

Primary sources (in-scope versions: DEXPI 1.3.x with Proteus 4.1 / 4.1.1 RC1; see digest 1.3 for the pairing):

- **[SPEC13]** DEXPI P&ID Specification 1.3 (released 2021-06-01, CC BY 4.0). Citations use the spec's own section numbers and the page numbers recorded in `docs/research/dexpi-spec-digest.md` ("the digest"), which read the PDF in full. Every verdict below that cites "Digest 2.x" relies on the digest's locators. Review 006 spot-checked a sample of the digest's claims (its spot-checks 1 to 7 for the spec) against the PDF; it did not check every locator used here (for example 8.54.11, 8.19, 8.54.3, 9.26.6, 9.23.3, 9.15.3 and 7.147 were not among its checks).
- **[proteus-xsd]** `ProteusPIDSchema 4.1.1 release candidate 1.xsd` (cited as `Proteus-4.1.1rc1:Lnnn`, see `docs/sources.md` key `proteus-411rc1-xsd`). It is the schema that the 35 official 1.3.1 examples validate against (digest 1.3 item 4). It declares no `targetNamespace`. Where 4.1 differs, the digest's diff is used (digest 1.3 item 5).
- **[SPEC14] / Proteus 4.2** (first version of this review). Only used to say where 1.4 or 4.2 differ. The first version of this review checked every row against the 1.4 spec and the 4.2 XSD. In this revision each verdict is re-based on SPEC13 and Proteus 4.1.1 RC1.

Method and limits of the re-verification. I did not re-read the 1.3 PDF in full in this task: the PDF is too large for the fetch tool and the brief forbids saving new DEXPI files. I used the digest's locators for 1.3. Where a notebook-review claim has no 1.3 locator in the digest, the row says `UNVERIFIED for 1.3` and keeps the 1.4/4.2 evidence labelled as such. The spec wins over the notebook and over the examples. "Spec says" means a quote or section pointer. "Interpretation" marks my own reading.

Where 1.4 or 4.2 differs from 1.3 or 4.1.1 RC1 (all from the digest):

- The 1.4 spec pairs with Proteus "4.2.0"; the 4.2 XSD fixes `SchemaVersion="4.2"` (digest 1.3 item 6). The 1.3 spec fixes "4.1"; the examples carry "4.1.1" (digest 1.3 items 1 and 2).
- 4.1.1 RC1 added `Label` to `PlantItem`'s choice (L702), made `Presentation` optional (L1044), and added `Type`/`TypeURI` to `GenericAttribute` (L1128-1130) (digest 1.3 item 5). A reader for 4.1 therefore does not see `Label` inside a `PlantItem`.
- Section numbers in the 1.4 PDF can differ from 1.3. This revision uses 1.3 numbers only.

The brief says the spec is "1.3 and 2.0". DEXPI 2.0 and 2.0.1 use DEXPI XML (root `Model`), not Proteus (digest 1.2, section 4). The notebook has no 2.x support (section 3).

## 1. What the notebook does

A single-file prototype. It parses one Proteus XML file with `xml.etree.ElementTree`, builds a generic graph (nodes = every element with an `ID`, edges = several edge families), and writes a self-contained HTML viewer (Cytoscape.js) to a temp path and opens it in the browser.

| Cell | Type | Purpose |
|---|---|---|
| 0 | markdown | Title and feature list: node info panel, A* path finder, edge-type toggles, layout switcher. Says "explicit Connection elements, Association elements and XML parent to child containment are always loaded"; geometry recovery rules R2 to R7 are optional. |
| 1 | code | Config: input file path, optional root node plus hop limit (neighbourhood view), recovery toggle, "connected only" toggle. |
| 2 | code | The graph builder (see 1.1). |
| 3 | code | Rule R10 "drawing backbone" (see 1.2), then rebuilds nodes and edges, then a hard-coded reachability check between three specific node IDs. |
| 4 | code | Colour maps, HTML/JS template, writes the HTML file, opens a browser (see 1.3). |

Libraries and licenses:

| Library | Use | License |
|---|---|---|
| Python standard library (`xml.etree.ElementTree`, `collections`, `math`, `re`, `json`, `os`, `webbrowser`) | parse, graph building, output | PSF (Python) |
| Cytoscape.js 3.28.1 | graph rendering, A* | MIT (GitHub API, `cytoscape/cytoscape.js`) |
| dagre 0.8.5 | layout engine | MIT (`dagrejs/dagre`) |
| cytoscape-dagre 2.5.0 | dagre adapter | MIT (`cytoscape/cytoscape.js-dagre`) |

The three JS libraries are loaded from the unpkg CDN at view time. The viewer therefore needs network access and is not reproducible offline. For `viz/` they should be vendored, with licenses recorded (to be done by brief 002 or the project author, since only brief 002 edits `docs/licenses.md`). There is no NetworkX or pyDEXPI dependency.

### 1.1 Cell 2: graph builder

1. Parse the file. `id_to_elem` maps every `ID` attribute value to its element. `parent_map` maps child ID to parent ID, but only when the parent also has an `ID`.
2. `SKIP_TAGS` is a set of mostly graphical or metadata tags that are excluded from nodes and from containment.
3. Explicit edges:
   - `connection`: every `Connection` element anywhere, but only when both `FromID` and `ToID` are present.
   - `association`: every `Association` that is a direct child of an element with an `ID`, via `ItemID`. The `Type` is read and then discarded.
4. ShapeCatalogue IDs are collected and excluded.
5. XML containment, with the edge type chosen from the parent and child pair:
   - `PipingNetworkSystem` to `PipingNetworkSegment` gives `system_segment_containment`.
   - Any child whose class is `Nozzle` gives `equipment_nozzle_containment`.
   - Children of a `PipingNetworkSegment` give `segment_component_containment`.
   - Everything else gives `xml_containment`.
   - A filter on a hard-coded class-name literal drops "orphan" segments from the two segment-related types.
6. `segment_endpoint`: for each `Connection` inside a `PipingNetworkSegment`, an edge from the segment to each referenced element that is not one of the segment's own children.
7. Optional recovery rules (only when `ENABLE_RECOVERY`), all geometry-based:
   - R2 nozzle to nearby node, with a fixed distance tolerance.
   - R3 "tag line membership", which joins items to a segment by a hard-coded tag-name pattern.
   - R4 exact coincidence of a component's ConnectionPoint with a CenterLine endpoint.
   - R5 segment-to-segment endpoint proximity, with a fixed tolerance.
   - R6 component-to-segment proximity, with a fixed tolerance.
   - R7 component-to-component ConnectionPoint proximity, with a fixed tolerance.
8. Build the undirected adjacency, optionally restrict to a BFS neighbourhood of a root ID, deduplicate edges on (source, target, type), optionally drop unconnected nodes, and build the node list.
9. Node record: `id`, `label` (TagName or ID), `type` (the `ComponentClass` attribute, else the XML tag), `tagName`.

### 1.2 Cell 3: R10 "drawing backbone"

It builds a second, purely graphical graph from `Line` endpoints, CenterLine coordinates, ConnectionPoint nodes and "point on a `Label` element's line" tests (fixed tolerance). It then BFSes through that graph and emits an edge between any two semantic elements that sit in different connected components of the semantic graph. This is a heuristic that infers connectivity from drawing geometry, using `Label` line work as a bridge. It also recomputes connected-component statistics before and after, and ends with a reachability check between hard-coded IDs.

### 1.3 Cell 4: viewer

- Colour maps for about 25 class names and about 15 edge types.
- Cytoscape template, dark theme.
- **Features:** node-info panel (ID, Type, Tag, Degree only), search by ID or TagName with a dropdown, edge-type chips that toggle visibility, five layouts (cose, dagre LR, breadthfirst, circle, random), A* path finder between two IDs with hop count and highlight/dim, stats footer.
- All edges render with a target arrow, including inherently undirected edges (proximity, containment).
- The output path is a hard-coded `/tmp/...` and the browser is opened with `webbrowser`.

## 2. Mapping table

Verdict legend: **M** = matches spec; **D** = deviates from spec; **NV** = not verifiable from the spec (heuristic or tool-specific). All verdicts refer to DEXPI 1.3 ([SPEC13]) and Proteus 4.1.1 RC1 ([proteus-xsd]) unless a cell says otherwise. "Digest" locators point into `dexpi-spec-digest.md`.

| # | Notebook mapping (cell) | Graph element | Verdict | Spec reference and notes |
|---|---|---|---|---|
| 1 | Any element with `ID` becomes a node (2). `ID` is unique. | node, id | **M** | [proteus-xsd] `ID` is `xsd:ID`, required on `PlantItem` (Proteus-4.1.1rc1:L1328-1359), so it is unique file-wide (Digest 2.3). `Node@ID` is also required (L1219), but `CenterLine@ID` is optional (L866). Nodes are also made for non-semantic elements with IDs (shape-catalogue and presentation entries) unless skipped. |
| 2 | node `type` = `ComponentClass`, else XML tag (2) | node.type | **M** | [proteus-xsd] `ComponentClass` is optional on `PlantItem` (L1364-1365). Spec 3.2 p. 21: "**Most** classes ... are mapped to an XML tag name ... and to an RDL reference ... given using the ComponentClass and ComponentClassURI XML attributes" (Digest 2.4). So the fallback to the XML tag is necessary, but the tag alone does not identify the DEXPI class. The notebook ignores `ComponentClassURI`, the stable class identifier. |
| 3 | node label/tagName = `TagName` (2) | node.tagName | **D** (partial) | [proteus-xsd] the XML attribute `TagName` is optional on `PlantItem` (L1360). In SPEC13 7.147 the tag is a DEXPI generic attribute (`TagNameAssignmentClass`, with prefix, sequence number and suffix variants), distinct from the XML attribute (Digest 2.11). The XML `@TagName` is used in none of the 35 official 1.3.1 examples (Digest 2.11), so the label falls back to the ID there. No fallback to the generic attribute, `Name` or `PersistentID`. |
| 4 | `Connection` with both `FromID` and `ToID` becomes a `connection` edge (2) | edge | **M** for the both-ends case; **D** (omission) for the rest | Spec 8.54.26 to 8.54.29 (Digest 2.6): `FromID` (SourceItem), `FromNode`, `ToID` (TargetItem) and `ToNode` are all 0..1 attributes of the same `<Connection>` in the `<PipingNetworkSegment>`; [proteus-xsd] makes all four optional (L911). Both ends together is the common form: 49 of 59 `Connection`s in the 35 official examples (Digest 2.6, **Ex.**). So the edge itself is spec-conformant. The defects: (a) the 10 one-ended connections (`FromID` only or `ToID` only; 5 and 5) are dropped here and only partly recovered by `segment_endpoint` (row 5); (b) the segment, which is the owner of the `Connection` and has its own `SourceItem`/`TargetItem` (Digest 2.7), is lost as an intermediate node; (c) `FromID`/`ToID` are strings and "may contain either the ID attribute of the target or the Tag of the target" (Proteus-4.1.1rc1:L913-920); the DEXPI spec narrows this to the XML ID (8.54.26, 8.54.28; Digest 2.3), and tag-form references are never resolved. An earlier version of this review called one-sided connections "mandatory" and the row a deviation. That was a misreading: the spec does not make one-sided `Connection`s mandatory (review 006 M2b). |
| 5 | `Connection` inside a segment gives a `segment_endpoint` edge to referenced elements that are not the segment's children (2) | edge | **D** (partial) | Spec 8.54.26 and 8.54.28 (Digest 2.6, 2.7): the segment's start and end are given by `FromID` and `ToID` of its `<Connection>`; the value is the XML ID of, for example, a Nozzle or a PipingComponent, and `SourceItem` is the item "at which the PipingNetworkSegment starts". The notebook does not distinguish head (`FromID`) from tail (`ToID`): this is verified for 1.3. **Closed for 1.3 (brief 018, R4, 2026-10-07).** SPEC13 8.54.26 `SourceItem`, p. 854-855, has an example whose text says: "The XML fragment demonstrates the case that the SourceItem of the <PipingNetworkSegment> is the first item of the segment itself." The fragment is a `<PipingNetworkSegment>` that contains `<PipingComponent ID="blindFlange1" ...>` (comment "This is the first item of the PipingNetworkSegment") and `<Connection FromID="blindFlange1" ...>`. So the spec 1.3 itself allows a `SourceItem` that is a child of the segment, and the `not in child_ids` test discards exactly that spec-sanctioned case: **D confirmed for 1.3** (the text is identical in SPEC14 8.54.26, p. 827). The type `PipingSourceItem` covers `Nozzle`, `PipingComponent` and `PropertyBreak` (SPEC13 chapter 8, supertypes; see `src/dexpi_kg/spec/dexpi_1_3.yaml`, class `PipingNetworkSegment`, attribute `SourceItem`). For the tail, SPEC13 8.54.28 `TargetItem`, p. 856, shows only a `Nozzle` example (`ToID` is "the XML ID of the XML element corresponding to the TargetItem, e.g., a Nozzle or a PipingComponent"); that the target may also be the segment's last child is not shown by an example, so it is **interpretation**, from the type `PipingTargetItem` (which includes `PipingComponent`) and the symmetry with `SourceItem`. The AVEVA description ([aveva-proteus] in `docs/sources.md`; https://docs.aveva.com/bundle/p-id/page/752169.html; head reference may point to a `PipeConnectorSymbol` that is the segment's first component) is now only a secondary corroboration of the same case; the primary source is SPEC13 p. 854-855. |
| 6 | `FromNode`/`ToNode` | not mapped | **D** (omission) | Spec 8.54.27 (Digest 2.6, 2.8): `FromNode` and `ToNode` are "the zero-based index of the `<Node>` element within the `<ConnectionPoints>` element associated with the owner"; the first `<Node>` "is never relevant for DEXPI" and has index 0, and process nodes follow (8.58.2). [proteus-xsd] types them `xsd:positiveInteger` (L930 ff.), so index 0 is excluded, consistent with the spec; the 55, 42, 8 and 3 values in the official examples are 1, 2, 3, 4 (Digest 2.6, **Ex.**). The indexing question of the first version is closed (see section 5). Note that spec 8.58.2 also calls the indices "an implementation detail" without additional semantics (Digest 2.8): the semantic target is the `PipingNode` (keyed by `Node@ID`), and the index is how `Connection` points to it. The notebook drops the index, so it cannot say which node of a multi-node component a `Connection` reaches. |
| 7 | `Association` via `ItemID`, direct children of elements with `ID` (2) | edge "association" | **D** (partial) | Spec 3.5 (the whole section): "Most reference attributes are implemented using `<Association>` elements." It says nothing about inverses. The `Type` carries the semantics, with pairs such as "has logical start" / "is logical start of", "is located in" / "is the location of", "is a collection including" / "is a part of" (SPEC13 9.26.6, 9.23.3, 9.15.3; Digest 2.10). [proteus-xsd] `Association@Type` is an enumeration of 53 values (L478; earlier versions of this row and the Digest said 50, a miscount found by brief 018, which counted 53 `xsd:enumeration` elements in both 4.1.1 RC1 and 4.2) and `@ItemID` is `xsd:IDREF` (L543). The notebook drops `Type`, so it cannot tell a comment link from a logical start. **Practice (not spec):** the official examples write both sides of each pair (Digest 2.10), so the notebook's edges come in opposite-direction duplicates. That the other side exists is a convention seen in the examples, not a rule in SPEC13. **Closed for 1.3 and 4.1.1 RC1 (brief 018, R4, 2026-10-07).** (a) XSD: the 4.1.1 RC1 `Association` type includes `ItemReferenceGroup` (Proteus-4.1.1rc1:L539 and L542-549), which has six optional attributes: `ItemID` (`xsd:IDREF`), `TagName`, `Name`, `ItemURI` (`xsd:anyURI`), `PersistentIDIdentifier` and `PersistentIDContext`; the group is identical in 4.2 (L544 and L547-554). The documentation on the type says: "An Association references other objects either by ID, Name or Tag attribute. If ID elements are persistent ... then ID references may be to items not in this file." So the by-name, by-tag, by-URI and by-persistent-id forms are **valid in 4.1.1 RC1**, not a 4.2-only feature; the notebook reads only `ItemID` and so ignores a legal form. (b) Spec: every `<Association>` in the SPEC13 examples (76) uses exactly `Type` and `ItemID` (SPEC13 attribute chapters, for example 9.26.6 p. 1001); the spec text gives no other reference form, so the other forms are an XSD allowance that DEXPI does not use (interpretation). (c) Official examples: all 430 `Association`s in the 35 files carry exactly `ItemID` and `Type`; no alternative form occurs. (d) The spec does define, for each reference attribute that has an opposite, an "Association type for the attribute owner" and an "Opposite association type" (for example "has logical start" / "is logical start of", SPEC13 9.26.6 p. 1001), and its examples show both ends. It does not say that the opposite end must be written, and 3.5 is silent, so the "both sides" statement above stays **practice** (a convention in the spec examples and the official examples), not a rule. The pair table is in `src/dexpi_kg/spec/dexpi_1_3.yaml` (`association_type` and `association_type_opposite` on the reference attributes). |
| 8 | `PipingNetworkSystem` to `PipingNetworkSegment` containment (2) | edge | **M** | Spec 3.6 (composition attributes map to the XML hierarchy) and 8.56; [proteus-xsd] `PipingNetworkSystem` contains `PipingNetworkSegment` (L1775) (Digest 2.6). |
| 9 | Segment to child components as a star, one edge per child (2) | edge | **D** | Spec 8.54.11 p. 838 ff. (Digest 2.6): `Items` are the `<PipeOffPageConnector>`, `<PipingComponent>` and `<PropertyBreak>` children. Spec 8.53, 8.19 p. 763: a `DirectPipingConnection` "is given implicitly, e.g., by two successive `<PipingComponent>` elements". So **order is information**: the child sequence is the flow-ordered connectivity within a segment. A star loses the chain. Containment is right; the missing sequence is the gap. |
| 10 | `CenterLine` children excluded from edges | none | **D** (omission) | Spec 8.54.3 p. 837 (Digest 2.6): a `<CenterLine>` is a `Pipe` (a `PipingConnection`), and two `<CenterLine>`s "must be separated by at least one" segment item, "otherwise ... a single Pipe". Pipes are first-class connection objects; the notebook has no Pipe node or edge. |
| 11 | `Equipment` to `Nozzle` containment, detected by `ComponentClass == "Nozzle"` (2) | edge | **D** | The containment is right: [proteus-xsd] `Equipment` contains `Nozzle` (L1666, L1732) and SPEC13 8.54.28 p. 856-857 shows `<Equipment><Nozzle .../></Equipment>` (Digest 2.5). The detection is fragile: `ComponentClass` is optional (L1364-1365), so detection by class value misses nozzles without it. Whether `<Nozzle>` elements in 1.3 can carry other class values (the first version listed `ProcessNozzle`, `CustomNozzle` and `AccessNozzle` from the 1.4 text) is **UNVERIFIED for 1.3**: the digest records only the class `Nozzle` (RDS415214, spec 7.107, p. 542) for 1.3. Either way the XML tag `<Nozzle>` is the reliable key. Nozzles that do not match fall into the generic `xml_containment` type. |
| 12 | Generic child containment as `xml_containment` | edge | **M** | Spec 3.6 (Digest 2.6). |
| 13 | `PipingNetworkSegment` identified by `ComponentClass == "PipingNetworkSegment"` in several rules (2, 3) | filter | **M** (with caveat) | SPEC13 8.54.1 p. 834-836 gives `ComponentClass` `PipingNetworkSegment` and the tag `<PipingNetworkSegment>` (Digest 2.6); the XSD does not force the class attribute (L1364). Key on the tag. |
| 14 | `Equipment` filtered by presence of `TagName` in R2 (2) | filter | **D** | `TagName` is optional on `PlantItem` (L1360); in SPEC13 the tag is multiplicity 0..1 (7.147) and 38 of 70 `Equipment` elements in the official examples have none (Digest 2.11). Untagged equipment is still equipment. |
| 15 | `SKIP_TAGS` drops `GenericAttributes`, `GenericAttribute`, `PersistentID`, `Text`, `ConnectionPoints`, `Node`, `Presentation` and others from nodes | node filter | **D** (omission) | Spec 3.3 p. 21-25 (Digest 2.12): DEXPI data attributes are `<GenericAttribute>` elements in `<GenericAttributes Set="DexpiAttributes">` (493 of 498 sets in the official examples). Spec 8.54.4 puts `FlowDirectionSpecialization` there. Dropping them removes nearly all process semantics. `ConnectionPoints/Node` (L930, L1199) carry type, flow and function, needed for the node-index references of row 6. |
| 16 | ConnectionPoint `Node` position proximity (R2, R4 to R7) | edge, heuristic | **NV** | Geometric proximity is not a connectivity relation in SPEC13: connectivity is `Connection` plus node index (8.54.26, 8.54.27; Digest 2.6, 2.7) and `Association`. The spec says nothing about tolerances. Any such edge must be marked "inferred", with a confidence. |
| 17 | R3 "tag line membership" by tag-name pattern | edge, heuristic | **NV** | SPEC13 does not define a tag grammar that assigns items to lines (Digest 2.11: no separator rule, no concatenation rule). It is project convention. Treat as a configurable rule, not a mapping. |
| 18 | R10 drawing backbone via `Label` line work | edge, heuristic | **NV** | `Label` is an annotation element ([proteus-xsd]). Note that 4.1.1 RC1 allows `Label` inside `PlantItem` (L702), which 4.1 does not (Digest 1.3 item 5). Its line work is presentation, not connectivity. The first version found no `Tag: <Label>` class entry in the 1.4 PDF; this was not re-searched in the 1.3 PDF (`UNVERIFIED` for 1.3). |
| 19 | Class-name literal check on segments | filter | **NV** | The literal does not occur in the 4.2 XSD or in the 1.4 spec (searched in the first version). It was not re-searched in [proteus-xsd] 4.1.1 RC1 or SPEC13 (`UNVERIFIED` for 1.3 and 4.1.1 RC1). Treat as data- or tool-specific. |
| 20 | Instrumentation: `ProcessInstrumentationFunction`, `InformationFlow`, `ActuatingSystem` etc. only through generic containment, `Connection` (both IDs present) and `Association` | partial | **D** (partial) | [proteus-xsd] `InformationFlow` (L2077) allows an optional `Connection`; in the official examples signal lines carry `Association`s only, with no `Connection` (Digest 2.10). SPEC13 9.26.6 and 9.26.7 (p. 1001-1002) define the signal ends by `Association` ("has logical start" / "has logical end"), 9.15.3 the loop membership, and 9.23.3 the `SensingLocation`. Because the notebook drops the association `Type` (row 7), it cannot recover source, target or loop membership. |
| 21 | Flow direction | not mapped | **D** (omission) | [proteus-xsd] `Node/@Flow` (L1241), `ConnectionPoints/@FlowIn` and `@FlowOut` (L930), `PipingNetworkSegment/@DualFlow` (L1818); SPEC13 8.54.4 `FlowDirectionSpecialization`; `PipeFlowArrow` is a graphical element (14 in the examples). `FlowIn`/`FlowOut` and `Node@Flow` are not mentioned in the 1.3 spec text, and `Node@Flow` is used in none of the examples (Digest 2.7). All are skipped. Edges carry arrows in the viewer without having any direction semantics. |

## 3. What it skips or ignores

- All `GenericAttributes` / `GenericAttribute` (the DEXPI data attributes, nearly all non-structural information).
- `PersistentID`, `ComponentClassURI`, `ComponentName`, `ComponentType`, `Specification`/`StockNumber`, and similar attributes.
- Metadata and administration of the file (`PlantInformation`, `Drawing`, units, `PlantModel` persistent-ID flags, etc.; **interpretation:** not examined by the notebook, which iterates `root.iter()` and filters by `ID`).
- Flow direction: `Node/@Flow`, `FlowIn`/`FlowOut`, `DualFlow`, `PipeFlowArrow`.
- `FromNode`/`ToNode` and the `ConnectionPoints/Node` structure as data. Nodes are used only as geometry in the optional rules.
- Component order within a segment.
- Association `Type` and (a 4.2 XSD observation, `UNVERIFIED` for 4.1.1 RC1) association targets given by tag, name, URI or persistent ID.
- `Connection` references given by tag.
- Pipes as objects (`CenterLine`), reducers' diameter change and `PropertyBreak` semantics.
- Instrumentation semantics: signal source/target, `InstrumentConnection`, loop membership, off-page signal connectors.
- Off-page connectors and pipe connector symbols as cross-drawing links (they appear only as generic nodes).
- Units and physical quantities, the shape catalogue contents (excluded on purpose), and any XSD validation (none is attempted).
- Multi-file and multi-drawing handling: it takes a single file; IDs are not namespaced.
- DEXPI 2.0: nothing.

## 4. Assumptions it makes

1. No XML namespace. `e.tag == "Connection"` and similar tests only work on unqualified tags. This is consistent with the Proteus XSDs (no `targetNamespace`; 4.1.1 RC1 and 4.2), but a namespaced or DEXPI 2.0 file would silently produce an empty graph.
2. Every semantic element has an `ID` (otherwise it is invisible), and every reference is by `ID` (tag-form references are dropped).
3. One-sided connections mean "segment connects to X", with no head/tail.
4. A nozzle has a specific `ComponentClass` value (row 11), which the specification does not require.
5. A hard-coded class-name literal identifies "orphan" segments that should be excluded (row 19); the specification has no such class.
6. A hard-coded tag-name pattern identifies the line a component belongs to (R3). A project naming convention, not a spec fact.
7. Fixed drawing-unit tolerances, with an implicit assumption about the coordinate scale and about CenterLine endpoints coinciding exactly with ConnectionPoint nodes.
8. `Label` elements contain `Line` children that physically bridge pipes (R10). Tool-specific drawing practice.
9. A hard-coded reachability test between three specific nodes (cell 3); the recovery rules are not general.
10. Colour tables enumerate a fixed selection of valve and fitting classes (cell 4) instead of colouring any class.
11. Containment is symmetric and undirected (adjacency built undirected for BFS, with the type name carrying direction).
12. Edge IDs use the index of the raw list, so IDs are unstable between runs with different toggles.

## 5. Discrepancies with the specification (the spec wins)

Each item is also in the table with its reference.

1. **Connection handling (rows 4, 5, 6):** both ends on one `Connection` is the common, spec-conformant form (49 of 59 in the official examples; Digest 2.6), so the notebook's both-IDs edge is not a deviation. The real defects: one-ended `Connection`s (`FromID` or `ToID` only; both are 0..1 in 8.54.26 to 8.54.29) are dropped, the segment is lost as an intermediate node, head and tail are not distinguished, and `FromNode`/`ToNode` are not mapped. One-sided connections are allowed by the spec, not mandatory. (Whether `SourceItem` may be the segment's own first item is `UNVERIFIED for 1.3`, row 5.) Spec 8.54.26 to 8.54.29.
2. **Order of segment items (row 9):** DirectPipingConnection is implicit in successive children. Spec 8.54.3.
3. **Pipes (row 10):** `CenterLine` is a Pipe, a connection. Spec 8.54.3.
4. **Nozzle detection (row 11):** fragile key; use the XML tag, since `ComponentClass` is optional (Proteus-4.1.1rc1:L1364-1365). Whether 1.3 has several class values for `<Nozzle>` is `UNVERIFIED for 1.3`.
5. **Association semantics (row 7):** `Type` ignored. Spec 3.5 and the association examples (9.26.6, 9.23.3, 9.15.3). Spec 3.5 says nothing about inverse pairs; their presence on both sides is a practice seen in the examples.
6. **Generic attributes dropped (row 15):** spec 3.3, 8.54.4 and the "Implementation in Proteus Schema" paragraphs (Digest 2.12).
7. **Flow direction ignored (row 21).** Spec 8.54.4; XSD `Flow`, `FlowIn`, `FlowOut`, `DualFlow`.
8. **Tag-form references unresolved (row 4):** Proteus-4.1.1rc1:L913-920; the DEXPI spec narrows to the XML ID (Digest 2.3).
9. **Optional `TagName` treated as required (row 14), and the DEXPI generic-attribute tag ignored (row 3).**
10. **Heuristic edges are mixed into the same graph as spec-defined edges (rows 16 to 19).** They are distinguished only by an edge-type name. The KG must carry provenance (spec-defined versus inferred).
11. **Viewer shows arrows on all edges (1.3):** misleading, because only some edge types have a direction in the spec.

Closed point (was an open point in the first version): indexing of `FromNode`/`ToNode`. Digest 2.6 and 2.8 settle it. SPEC13 8.54.27 says the value is the "zero-based index" of the `<Node>` within `<ConnectionPoints>`; the first `<Node>` (index 0) "is never relevant for DEXPI" (8.58.2); the XSD type `xsd:positiveInteger` (Proteus-4.1.1rc1) therefore excludes exactly the unused index 0; and the 35 official examples use the values 1 to 4 only (Digest 2.6, **Ex.**). The spec adds that the indices are "an implementation detail" without further semantics (8.58.2), so a parser should resolve the index to the `PipingNode` (`Node@ID`) at read time (Digest 4, reader consequence). The 4.2 `ConnectionPoints` annotation quoted in the first version ("main flow is 1 and 2", "first Node (0)") was not re-read in 4.1.1 RC1 and is not needed for the resolution.

## 6. Reuse assessment

### 6.1 Worth reusing (refactor, do not copy cells)

| Part | Where | Recommendation |
|---|---|---|
| Cytoscape.js viewer: layout switcher, edge-type chips, search, node-info panel, A* path finder with highlight/dim, stats footer | cell 4 | Reuse the interaction design in `viz/`. Rewrite as a Python module that takes the KG (nodes and edges with type, direction flag, provenance) and renders a self-contained HTML file from a template file (not a giant f-string), with the JS libraries vendored rather than loaded from a CDN. Credit the origin in the module docstring and in an ADR (brief section 4). |
| Neighbourhood filter (root plus max hops via BFS) | cells 1, 2 | Reuse the idea. Implement on the KG (NetworkX), unit-tested. Very useful for large drawings. |
| Node/edge colour-by-type approach | cell 4 | Keep the mechanism; derive the palette from the class hierarchy (equipment, nozzle, piping, instrumentation) instead of a hand-listed set of class names. Keep a default colour for unknown classes. |
| `CONNECTED_ONLY` view option | cells 1, 2 | Keep as a viewer filter. |
| Connected-component statistics (count, largest, singletons) | cell 3 | Keep as a KG diagnostic and as the base of a rule such as "fragmented graph" (rule catalogue is for the requirements analyst). |

Improvements the viewer needs: show node attributes (generic attributes, class URI), draw direction only for directed edge types, a legend, a different visual treatment for inferred edges (dashed, with confidence), a "violations" overlay for rule findings, and an export of the current view. The HTML should escape strings before inserting into `innerHTML` (the template inserts IDs and tags unescaped; **interpretation:** an XSS-style hazard when files from third parties are loaded).

### 6.2 Must be rewritten

- The whole parser and graph builder (cell 2): replace by a spec-driven parser into the canonical model (namespace-aware; keyed on XML tag with `ComponentClass` as a property; ordered items; `FromNode`/`ToNode`; head/tail; generic attributes; association types and inverse pairing; tag-form reference resolution; XSD validation with `lxml`).
- Edge-type taxonomy: replace the `*_containment` names with spec-named relations, such as `SourceItem`/`TargetItem` of a segment, `Items` (ordered), `Connections` (Pipe), `Nozzles`, and association types.
- The segment-internal connectivity: build the item chain from XML order plus `CenterLine` pipes.
- Geometry-recovery rules R2 to R7 and R10: do not port as is. If kept, they become optional, clearly labelled "inferred" rules with configurable tolerances. The requirements analyst should decide whether they have any place, since the spec defines connectivity explicitly.
- R3 tag grammar: move into a configurable naming-convention rule set (the brief asks for a tag-naming-convention question to the user).
- The configuration cell and global-variable style: replaced by a typed module API and a CLI.

### 6.3 Not reusable

Hard-coded IDs, the hard-coded class-name literal filter, the specific recovery tolerances (as defaults), and the hard-coded `/tmp` output path.

### 6.4 Concrete brief points for viz-developer (Phase 5)

1. Input contract: a KG object or JSON with `nodes[{id, label, class, class_uri, attrs}]`, `edges[{id, source, target, relation, directed, provenance}]`, and `findings[...]` for rule violations.
2. Template-based HTML (`viz/templates/*.html`), vendored Cytoscape, dagre and cytoscape-dagre (MIT), no network requirement, all interpolated strings escaped.
3. Features carried over: edge-type toggles (grouped by provenance), layouts, search, node info panel, A* path, neighbourhood view, connected-only. Add: attribute table, direction only on directed edges, violation highlighting, legend.
4. Tests: pure-Python tests on the data-preparation step (neighbourhood extraction, palette assignment, escaping, JSON shape); HTML smoke test for the presence of the data blocks. No notebook cells copied.

## 7. Verification notes

- The notebook points come from static reading of the five cells. Nothing was executed, and no data file was opened.
- The spec and schema points were re-based on SPEC13 and Proteus 4.1.1 RC1 in brief 010, using the digest's locators (review 006 spot-checked a sample of them against the PDF and the XSD; the others are unchecked). Not re-read in this task: the 1.3 PDF itself (too large for the fetch tool; brief 010 forbids saving new DEXPI files). The rows or sub-claims marked `UNVERIFIED for 1.3` (rows 5, 7, 11, 18, 19) need one targeted look at the 1.3 PDF.
- To re-verify the XSD points: open `ProteusPIDSchema 4.1.1 release candidate 1.xsd` and look for `Connection` (L911), `Association` (L478, L543), `ConnectionPoints` (L930), `Node` (L1199), `PlantItem` (L1328-1365), `PipingNetworkSegment` (L1818).
- To re-verify the spec points: search the 1.3 PDF text for "8.54.26", "8.54.27", "8.54.3", "8.54.11", "8.58.2" and "3.5. Reference Attributes".
