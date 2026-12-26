/*
 * Viewer of the DEXPI knowledge graph analyser (decision record 0010).
 *
 * The interaction design (layout switcher, edge-type toggles, search, node information panel, path
 * finder, neighbourhood filter, connected-only view, component statistics, colour by class) follows
 * an earlier, unpublished prototype notebook, as reviewed in
 * docs/research/notebook-review.md section 6. The code is written anew from that feature list and
 * from the public documentation of Cytoscape.js; nothing is copied from the notebook.
 *
 * Every text from the data goes into the page through textContent, never through innerHTML.
 */
(function () {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var statusBox = document.getElementById('status');
  // In a pane of view.html (frame names "dexpi-kg-view-..."): the graph fills the pane, the controls
  // start collapsed, the large-graph hint is one short line and the neighbourhood named in the address
  // fragment is fitted to the pane. The stand-alone graph.html is not affected.
  var IN_PANE = /^dexpi-kg-view-/.test(window.name);
  var PANE_MARGIN = 40;

  function fail(message) {
    statusBox.textContent = 'Error: ' + message;
    statusBox.className = 'error';
    document.body.setAttribute('data-ready', 'error');
  }
  window.addEventListener('error', function (event) { fail(event.message); });

  var data, style;
  try {
    data = JSON.parse(document.getElementById('graph-data').textContent);
    style = JSON.parse(document.getElementById('viewer-style').textContent);
  } catch (error) {
    fail('the embedded data cannot be read (' + error.message + ')');
    return;
  }
  if (typeof cytoscape !== 'function') { fail('the graph library did not load'); return; }

  var meta = data.meta;
  var SEVERITIES = style.severities;
  var SHAPES = style.shapes;
  var SEVERITY_COLOURS = style.severityColours;
  // Findings must be seen at any zoom. A node with an active finding is drawn larger
  // than a plain one (MARK_BASE against 26 graph units), and never smaller on the screen than a size
  // that depends on how crowded the marks are: up to MARK_MAX_SCREEN pixels when there are few of them,
  // down to MARK_MIN_SCREEN when many nodes have findings, so that the marks do not cover each other.
  // Labels of marked nodes are always shown, at a constant size on the screen, when the marks are spaced at
  // least LABEL_SPACING_SCREEN pixels apart (they are HTML elements laid over the graph, because the labels
  // that Cytoscape.js draws are cut off when their font size changes with the zoom); when the marks are
  // closer, the ordinary rule applies (labels are drawn from a font size of 7 pixels).
  // The mark sizes are three quarters of the first version's (42, 7, 22 and 260; user decision of
  // 2026-10-12), so that marked nodes cover less of their neighbours.
  var MARK_BASE = 31.5;
  var MARK_MIN_SCREEN = 5.25;
  var MARK_MAX_SCREEN = 16.5;
  var MARK_MAX = 195;
  var MARK_SHARE_OF_SPACING = 0.45;
  var HALO_SHARE = 0.75;
  var LABEL_SPACING_SCREEN = 70;
  // The two ends of the path finder are marked by an outline and a small label: bluish
  // green for the start and reddish purple for the end (Okabe-Ito colours, apart from the red ramp
  // of the severities and the blue of the selection).
  var PATH_COLOURS = { pathFrom: '#009E73', pathTo: '#CC79A7', routeFrom: '#009E73', routeTo: '#CC79A7' };
  var PATH_WORDS = { pathFrom: 'start', pathTo: 'end', routeFrom: 'start', routeTo: 'end' };
  // The piping route finder shares its search and its list with drawing.html
  // (routes.js); the ends of a route are marked like the ends of the path finder.
  var routes = dexpiRoutes.fromPage();

  // ------------------------------------------------------------------------------ small helpers

  function el(tag, attributes, children) {
    var node = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (key) {
      if (key === 'text') { node.textContent = attributes[key]; } else { node.setAttribute(key, attributes[key]); }
    });
    (children || []).forEach(function (child) { if (child) { node.appendChild(child); } });
    return node;
  }

  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
  function clear(node) { while (node.firstChild) { node.removeChild(node.firstChild); } }

  function glyph(severity, fill) {
    var svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'glyph');
    svg.setAttribute('width', '18');
    svg.setAttribute('height', '18');
    svg.setAttribute('viewBox', '0 0 20 20');
    svg.setAttribute('aria-hidden', 'true');
    var shape = SHAPES[severity || 'none'];
    var mark;
    if (shape === 'octagon') {
      mark = document.createElementNS(SVG_NS, 'polygon');
      mark.setAttribute('points', '6,2 14,2 18,6 18,14 14,18 6,18 2,14 2,6');
    } else if (shape === 'diamond') {
      mark = document.createElementNS(SVG_NS, 'polygon');
      mark.setAttribute('points', '10,1 19,10 10,19 1,10');
    } else if (shape === 'rectangle') {
      mark = document.createElementNS(SVG_NS, 'rect');
      mark.setAttribute('x', '3'); mark.setAttribute('y', '3');
      mark.setAttribute('width', '14'); mark.setAttribute('height', '14');
    } else {
      mark = document.createElementNS(SVG_NS, 'circle');
      mark.setAttribute('cx', '10'); mark.setAttribute('cy', '10'); mark.setAttribute('r', '7');
    }
    mark.setAttribute('fill', fill || '#d9d9d9');
    mark.setAttribute('stroke', severity ? SEVERITY_COLOURS[severity] : '#333333');
    mark.setAttribute('stroke-width', severity ? '3' : '1.5');
    svg.appendChild(mark);
    return svg;
  }

  function labelled(text, count, extra) {
    var row = el('span', { 'class': 'name', text: text });
    var box = el('span', {}, [row]);
    if (count !== undefined) { box.appendChild(el('span', { 'class': 'count', text: ' (' + count + ')' })); }
    if (extra) { box.appendChild(extra); }
    return box;
  }

  function checkRow(id, lead, text, count, checked, onChange) {
    var input = el('input', { type: 'checkbox', id: id });
    input.checked = checked;
    input.addEventListener('change', function () { onChange(input.checked); });
    var label = el('label', { 'for': id }, [input, lead, labelled(text, count)]);
    return el('div', { 'class': 'row' }, [label]);
  }

  function countBy(items, key) {
    var counts = {};
    items.forEach(function (item) { var k = key(item); counts[k] = (counts[k] || 0) + 1; });
    return counts;
  }

  function sortedKeys(object) { return Object.keys(object).sort(); }

  function tableOf(pairs) {
    var table = el('table', { 'class': 'kv' });
    pairs.forEach(function (pair) {
      table.appendChild(el('tr', {}, [el('th', { text: pair[0] }), el('td', { text: String(pair[1]) })]));
    });
    return table;
  }

  // The generic attributes are stored as JSON text (schema datatype json): a list of objects with
  // name, value and, when the file gives them, units. Shown as a small table (name, value, unit).
  function attributeTable(text) {
    var list;
    try { list = JSON.parse(text); } catch (error) { return null; }
    if (!Array.isArray(list) || !list.length) { return null; }
    var table = el('table', { 'class': 'kv attributes' });
    table.appendChild(el('tr', {}, [el('th', { text: 'Name' }), el('th', { text: 'Value' }),
      el('th', { text: 'Unit' })]));
    list.forEach(function (attribute) {
      var item = attribute && typeof attribute === 'object' ? attribute : {};
      var value = item.value === null || item.value === undefined ? 'none' : String(item.value);
      table.appendChild(el('tr', {}, [el('td', { text: String(item.name === undefined ? '' : item.name) }),
        el('td', { text: value }), el('td', { text: item.units ? String(item.units) : '' })]));
    });
    return table;
  }

  function objectPairs(object) {
    return sortedKeys(object || {}).map(function (key) { return [key, object[key]]; });
  }

  // ----------------------------------------------------------------------------------- the data

  var findingsById = {};
  data.findings.forEach(function (finding) { findingsById[finding.findingId] = finding; });
  var nodeById = {};
  data.nodes.forEach(function (node) { nodeById[node.iri] = node; });
  var edgeById = {};
  data.edges.forEach(function (edge) { edgeById[edge.iri] = edge; });

  var classNames = sortedKeys(countBy(data.nodes, function (n) { return n.label; }));
  var typeNames = sortedKeys(countBy(data.edges, function (e) { return e.type; }));
  var ruleCounts = countBy(data.findings, function (f) { return f.ruleId; });
  var ruleNames = sortedKeys(ruleCounts);

  var state = {
    hiddenClasses: {},
    hiddenTypes: {},
    severities: {},
    rules: {},
    showHeuristic: true,
    findingsOnly: false,
    connectedOnly: false,
    neighbourhood: null,
    neighbourhoodKey: null,
    routeIds: null,       // the nodes of the route found: they stay visible
    routeOrder: null,     // the route's nodes in route order
    routeKey: null,
    lineActive: false,    // the graph shows the route as a line with bands
    levels: null, sides: null, rows: null,
    pendingAdd: null,     // nodes added by the last click while a route is set: placed, not re-arranged
    addAnchor: null,
    quiet: false,
    pathFrom: null,
    pathTo: null,
    routeFrom: null,
    routeTo: null,
    selected: null
  };
  SEVERITIES.forEach(function (s) { state.severities[s] = true; });
  ruleNames.forEach(function (r) { state.rules[r] = true; });

  var elements = [];
  data.nodes.forEach(function (node) {
    elements.push({ group: 'nodes', data: {
      id: node.iri, name: node.displayName, cls: node.label,
      colour: style.classColours[node.label] || '#bbbbbb',
      findingIds: node.findingIds, sev: '', heur: false,
      mark: MARK_BASE, halo: 15
    } });
  });
  data.edges.forEach(function (edge) {
    if (!nodeById[edge.source] || !nodeById[edge.target]) { return; }
    elements.push({ group: 'edges', data: {
      id: edge.iri, source: edge.source, target: edge.target, type: edge.type,
      directed: edge.directed, origin: edge.origin, findingIds: edge.findingIds, sev: ''
    } });
  });

  var cy = cytoscape({
    container: document.getElementById('cy'),
    elements: elements,
    boxSelectionEnabled: false,
    selectionType: 'single',
    minZoom: 0.02,
    maxZoom: 4,
    wheelSensitivity: 0.3,
    pixelRatio: 1,
    style: [
      { selector: 'node', style: {
        'background-color': 'data(colour)', 'label': 'data(name)', 'font-size': 10,
        'text-valign': 'bottom', 'text-margin-y': 4, 'text-wrap': 'ellipsis', 'text-max-width': 90,
        'min-zoomed-font-size': 7, 'width': 26, 'height': 26, 'shape': 'ellipse',
        'border-width': 1.5, 'border-color': '#333333', 'color': '#1b1b1b' } },
      { selector: 'edge', style: {
        'width': 1.4, 'line-color': '#8c8c8c', 'curve-style': 'bezier',
        'target-arrow-shape': 'none', 'target-arrow-color': '#8c8c8c', 'arrow-scale': 1.1 } },
      { selector: 'edge[?directed]', style: { 'target-arrow-shape': 'triangle' } },
      { selector: 'edge[origin = "inferred"]', style: { 'line-style': 'dashed' } },
      { selector: 'node[?heur]', style: { 'border-style': 'dashed' } },
      { selector: 'node.sevlabel', style: { 'text-opacity': 0 } },
      { selector: 'edge.faint', style: { 'opacity': 0.25 } },
      { selector: '.hidden', style: { 'display': 'none' } },
      { selector: '.dim', style: { 'opacity': 0.14 } },
      // several relationships between two consecutive route nodes: a slight bundle, not a loop
      { selector: 'edge.routeline', style: { 'control-point-step-size': 8 } },
      // route nodes and the clicked elements stay labelled when the whole route is in view
      { selector: 'node.onroute, node.clicked', style: { 'min-zoomed-font-size': 0 } },
      { selector: 'node.match', style: { 'overlay-color': '#f0e442', 'overlay-opacity': 0.55, 'overlay-padding': 7 } },
      { selector: '.onpath, .onroute', style: { 'opacity': 1, 'z-index': 99 } },
      { selector: 'edge.onroute', style: { 'line-color': '#000000', 'target-arrow-color': '#000000', 'width': 4 } },
      { selector: 'node.onroute', style: { 'overlay-color': '#000000', 'overlay-opacity': 0.18, 'overlay-padding': 6 } },
      { selector: 'edge.onpath', style: { 'line-color': '#000000', 'target-arrow-color': '#000000', 'width': 4 } },
      { selector: 'node.onpath', style: { 'overlay-color': '#000000', 'overlay-opacity': 0.18, 'overlay-padding': 6 } },
      { selector: ':selected', style: { 'overlay-color': '#0072b2', 'overlay-opacity': 0.3, 'overlay-padding': 9 } },
      { selector: 'node.pathstart', style: { 'outline-width': 5, 'outline-color': PATH_COLOURS.pathFrom,
        'outline-offset': 3, 'outline-opacity': 1, 'z-index': 100 } },
      { selector: 'node.pathend', style: { 'outline-width': 5, 'outline-color': PATH_COLOURS.pathTo,
        'outline-offset': 3, 'outline-opacity': 1, 'z-index': 100 } },
      { selector: 'node.routestart', style: { 'outline-width': 5, 'outline-color': PATH_COLOURS.routeFrom,
        'outline-offset': 3, 'outline-opacity': 1, 'z-index': 100 } },
      { selector: 'node.routeend', style: { 'outline-width': 5, 'outline-color': PATH_COLOURS.routeTo,
        'outline-offset': 3, 'outline-opacity': 1, 'z-index': 100 } }
    ].concat(SEVERITIES.map(function (severity) {
      return { selector: 'node[sev = "' + severity + '"]', style: {
        'shape': SHAPES[severity], 'border-width': 5, 'border-color': SEVERITY_COLOURS[severity],
        'width': 'data(mark)', 'height': 'data(mark)', 'z-index': 50,
        'underlay-color': SEVERITY_COLOURS[severity], 'underlay-opacity': 0.22,
        'underlay-padding': 'data(halo)', 'underlay-shape': 'ellipse' } };
    })).concat(SEVERITIES.map(function (severity) {
      return { selector: 'edge[sev = "' + severity + '"]', style: {
        'line-color': SEVERITY_COLOURS[severity], 'target-arrow-color': SEVERITY_COLOURS[severity],
        'width': 3.5 } };
    }))
  });

  // ------------------------------------------------------------------------- findings highlight

  function activeFindings(ids) {
    return (ids || []).map(function (id) { return findingsById[id]; }).filter(function (finding) {
      return finding && state.severities[finding.severity] && state.rules[finding.ruleId] &&
        (finding.kind !== 'heuristic' || state.showHeuristic);
    });
  }

  function refreshHighlights() {
    cy.batch(function () {
      cy.elements().forEach(function (item) {
        var active = activeFindings(item.data('findingIds'));
        var worst = '';
        SEVERITIES.forEach(function (s) {
          if (!worst && active.some(function (f) { return f.severity === s; })) { worst = s; }
        });
        item.data('sev', worst);
        item.data('heur', active.length > 0 && active.every(function (f) { return f.kind === 'heuristic'; }));
      });
    });
  }

  // The size of the marks follows the zoom and the crowding of the marks, so that a finding is visible when
  // the whole graph is in view, and the marks stay apart when very many nodes have findings.
  var marksQueued = false;
  function refreshMarks() {
    var zoom = cy.zoom();
    var marked = cy.nodes().filter(function (node) { return node.data('sev') !== ''; });
    var shown = cy.nodes().not('.hidden');
    cy.batch(function () {
      marked.removeClass('sevlabel');
      if (!marked.length) { return; }
      var box = shown.boundingBox({ includeLabels: false, includeOverlays: false });
      var spacing = Math.sqrt(Math.max(box.w, 1) * Math.max(box.h, 1) / marked.length) * zoom;
      var screen = Math.max(MARK_MIN_SCREEN, Math.min(MARK_MAX_SCREEN, MARK_SHARE_OF_SPACING * spacing));
      var mark = Math.min(MARK_MAX, Math.max(MARK_BASE, screen / zoom));
      var halo = Math.min(MARK_MAX, HALO_SHARE * screen / zoom);
      var labelled = spacing >= LABEL_SPACING_SCREEN;
      marked.forEach(function (node) {
        node.data('mark', mark);
        node.data('halo', halo);
        if (labelled) { node.addClass('sevlabel'); }
      });
    });
    updateMarkLabels();
  }

  // The labels of the marked nodes: HTML elements over the canvas, one per node, kept at the node.
  var markLabelBox = document.getElementById('mark-labels');
  var markLabels = {};
  var labelsQueued = false;

  function updateMarkLabels() {
    var wanted = cy.nodes('.sevlabel').not('.hidden');
    var keep = {};
    wanted.forEach(function (node) {
      var id = node.id();
      keep[id] = true;
      var label = markLabels[id];
      if (!label) {
        label = el('span', { 'class': 'mark-label', text: node.data('name') });
        markLabelBox.appendChild(label);
        markLabels[id] = label;
      }
      var position = node.renderedPosition();
      var below = node.renderedOuterHeight() / 2 + 4;
      label.style.left = Math.round(position.x) + 'px';
      label.style.top = Math.round(position.y + below) + 'px';
    });
    Object.keys(markLabels).forEach(function (id) {
      if (!keep[id]) { markLabelBox.removeChild(markLabels[id]); delete markLabels[id]; }
    });
    updatePathLabels();
  }

  // The labels "start" and "end" above the two ends of the path finder.
  var pathLabels = {};
  function updatePathLabels() {
    ['pathFrom', 'pathTo', 'routeFrom', 'routeTo'].forEach(function (which) {
      var id = state[which];
      var node = id ? cy.getElementById(id) : null;
      var label = pathLabels[which];
      if (!node || !node.length || node.hasClass('hidden')) {
        if (label) { label.hidden = true; }
        return;
      }
      if (!label) {
        label = el('span', { 'class': 'path-label', text: PATH_WORDS[which] });
        label.style.background = PATH_COLOURS[which];
        markLabelBox.appendChild(label);
        pathLabels[which] = label;
      }
      label.hidden = false;
      var position = node.renderedPosition();
      var above = node.renderedOuterHeight() / 2 + 20;
      // both ends on one node: the end label sits a little lower, so both can be read
      var shift = (which === 'pathTo' && state.pathFrom === state.pathTo) ||
        (which === 'routeTo' && state.routeFrom === state.routeTo) ? 16 : 0;
      label.style.left = Math.round(position.x) + 'px';
      label.style.top = Math.round(position.y - above + shift) + 'px';
    });
  }

  function queueMarkLabels() {
    if (labelsQueued) { return; }
    labelsQueued = true;
    window.requestAnimationFrame(function () { labelsQueued = false; updateMarkLabels(); });
  }

  function queueMarks() {
    if (marksQueued) { return; }
    marksQueued = true;
    window.setTimeout(function () { marksQueued = false; refreshMarks(); }, 30);
  }

  // ------------------------------------------------------------------------------- visibility

  function undirectedNeighbours(node, allowed) {
    var found = [];
    node.connectedEdges().forEach(function (edge) {
      if (allowed && !allowed(edge)) { return; }
      found.push(edge.source().id() === node.id() ? edge.target() : edge.source());
    });
    return found;
  }

  function neighbourhoodOf(rootId, depth) {
    var seen = {};
    seen[rootId] = true;
    var frontier = [cy.getElementById(rootId)];
    for (var level = 0; level < depth; level += 1) {
      var next = [];
      frontier.forEach(function (node) {
        undirectedNeighbours(node, function (edge) { return !state.hiddenTypes[edge.data('type')]; })
          .forEach(function (other) {
            if (!seen[other.id()]) { seen[other.id()] = true; next.push(other); }
          });
      });
      frontier = next;
    }
    return seen;
  }

  function applyVisibility() {
    var visibleNode = {};
    var findingNeighbour = {};
    if (state.findingsOnly) {
      cy.nodes().forEach(function (node) {
        if (node.data('sev') !== '') {
          findingNeighbour[node.id()] = true;
          node.neighborhood('node').forEach(function (other) { findingNeighbour[other.id()] = true; });
        }
      });
      cy.edges().forEach(function (edge) {
        if (edge.data('sev') !== '') {
          findingNeighbour[edge.source().id()] = true;
          findingNeighbour[edge.target().id()] = true;
        }
      });
    }
    cy.nodes().forEach(function (node) {
      visibleNode[node.id()] = !state.hiddenClasses[node.data('cls')] &&
        (!state.neighbourhood || state.neighbourhood[node.id()]) &&
        (!state.findingsOnly || findingNeighbour[node.id()]);
    });
    var visibleEdge = {};
    var degree = {};
    cy.edges().forEach(function (edge) {
      var show = !state.hiddenTypes[edge.data('type')] &&
        visibleNode[edge.source().id()] && visibleNode[edge.target().id()];
      visibleEdge[edge.id()] = show;
      if (show) {
        degree[edge.source().id()] = (degree[edge.source().id()] || 0) + 1;
        degree[edge.target().id()] = (degree[edge.target().id()] || 0) + 1;
      }
    });
    if (state.connectedOnly) {
      Object.keys(visibleNode).forEach(function (id) {
        if (visibleNode[id] && !degree[id]) { visibleNode[id] = false; }
      });
    }
    cy.batch(function () {
      cy.nodes().forEach(function (node) { node.toggleClass('hidden', !visibleNode[node.id()]); });
      cy.edges().forEach(function (edge) { edge.toggleClass('hidden', !visibleEdge[edge.id()]); });
    });
    updateStatistics();
    updateSummary();
  }

  function visibleElements() { return cy.elements().not('.hidden'); }

  function applyAll() {
    refreshHighlights();
    refreshMarks();
    applyVisibility();
    renderFindingsPanel();
  }

  // ----------------------------------------------------------------------------------- layout

  function layoutOptions(name, count) {
    var common = { name: name, animate: false, fit: true, padding: 30 };
    if (name === 'dagre') {
      return Object.assign(common, { rankDir: 'LR', nodeSep: 16, rankSep: 70, edgeSep: 8, fit: false,
        nodeDimensionsIncludeLabels: false,
        ranker: count > style.rankerSwitchNodes ? 'longest-path' : 'network-simplex' });
    }
    return common;
  }

  // ------------------------------------------------------------- the clustered (force directed) view
  //
  // The design follows the default view of the prototype notebook: a force-directed layout on a graph in
  // which the composition relationships (owner to part) are ordinary edges, so that every part settles
  // near its owner and the graph falls into clusters. The code is new (decision record 0010, decision 7).
  // The notebook used the built-in "cose" layout; this viewer uses "fcose" (cytoscape.js-fcose, with
  // layout-base and cose-base), which gives similar clusters five to seven times faster and does not grow
  // with the square of the component size (amendment 3 of decision record 0010).
  //
  // Which edges pull. The composition relationships from a plant object to its part
  // (style.forceTypes.partOf, from the schema: contains, has nozzle, has chamber, has sub equipment, has
  // segment, has item, has pipe, has node, the instrumentation compositions and the others) are short,
  // stiff springs; every other relationship is a longer, softer one, so that parts gather around their
  // owner and the clusters keep some distance. The header-level compositions (style.forceTypes.header:
  // source document to model, model to metadata, drawing and every plant item) would tie every cluster to
  // the model node, which would then sit in the middle of one big star: they are drawn, but they do not
  // take part in the layout.
  //
  // Determinism (requirement NFR-DET-001). The notebook starts from random positions; this viewer starts
  // from seeded pseudo-random positions (FORCE_SEED, a small generator, node identifiers in sorted order)
  // and runs the layout with randomize false. The layout libraries call Math.random in a few places (for
  // example to push apart two nodes on exactly the same point); during the run Math.random is replaced by
  // a seeded generator of the same kind and restored afterwards. The same page therefore always gives the
  // same picture in a window of the same size.
  //
  // Each connected part of the graph (component) is arranged on its own, largest first; each is turned by
  // a quarter turn when that fits the window better, and the components are then packed in rows that fill
  // the window.
  var FORCE_SEED = 20261012;
  var FORCE_PART_LENGTH = 75;
  var FORCE_OTHER_LENGTH = 160;
  var FORCE_PART_ELASTICITY = 0.9;
  var FORCE_OTHER_ELASTICITY = 0.2;
  var FORCE_REPULSION = 70000;
  var FORCE_COMPONENT_GAP = 80;
  var FORCE_MAX_STRETCH = 1.6;
  var partOfType = {};
  style.forceTypes.partOf.forEach(function (type) { partOfType[type] = true; });
  var headerType = {};
  style.forceTypes.header.forEach(function (type) { headerType[type] = true; });

  function forceOptions() {
    return {
      name: 'fcose', animate: false, fit: false, randomize: false, quality: 'default',
      nodeDimensionsIncludeLabels: false, uniformNodeDimensions: true, packComponents: false, tile: true,
      nodeRepulsion: function () { return FORCE_REPULSION; },
      idealEdgeLength: function (edge) { return partOfType[edge.data('type')] ? FORCE_PART_LENGTH : FORCE_OTHER_LENGTH; },
      edgeElasticity: function (edge) { return partOfType[edge.data('type')] ? FORCE_PART_ELASTICITY : FORCE_OTHER_ELASTICITY; },
      nestingFactor: 0.1, gravity: 0.25, gravityRange: 3.8, numIter: 2500
    };
  }

  // A small seeded generator (mulberry32): the same seed gives the same sequence in every browser.
  function seededGenerator(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // Start positions. Every node draws a point in a square whose side grows with the square root of the
  // node count (identifiers in sorted order, one generator, so the input order does not matter). A part
  // then starts close to the top owner of its cluster instead: the owner of a part is the source of its
  // part-of edge (the smallest edge identifier if there are several), and the chain of owners is followed
  // to its top (a cycle stops the walk). Clusters therefore begin as small groups.
  function seededStart(ids, partOfEdges, seed) {
    var random = seededGenerator(seed);
    var sorted = ids.slice().sort();
    var ownerOf = {};
    partOfEdges.slice().sort(function (a, b) { return a.id < b.id ? -1 : a.id > b.id ? 1 : 0; })
      .forEach(function (edge) {
        if (edge.source !== edge.target && !(edge.target in ownerOf)) { ownerOf[edge.target] = edge.source; }
      });
    var topOf = {};
    var clusterSize = {};
    sorted.forEach(function (id) {
      var top = id;
      var seen = {};
      seen[id] = true;
      while (top in ownerOf && !seen[ownerOf[top]]) { top = ownerOf[top]; seen[top] = true; }
      topOf[id] = top;
      clusterSize[top] = (clusterSize[top] || 0) + 1;
    });
    var side = 60 * Math.sqrt(Math.max(ids.length, 1));
    var drawn = {};
    sorted.forEach(function (id) { drawn[id] = { x: random() * side, y: random() * side, a: random(), r: random() }; });
    var positions = {};
    sorted.forEach(function (id) {
      var top = topOf[id];
      var base = drawn[top];
      if (top === id) {
        positions[id] = { x: Math.round(base.x), y: Math.round(base.y) };
      } else {
        var radius = 12 * Math.sqrt(clusterSize[top]) * Math.sqrt(drawn[id].r);
        var angle = 2 * Math.PI * drawn[id].a;
        positions[id] = { x: Math.round(base.x + radius * Math.cos(angle)), y: Math.round(base.y + radius * Math.sin(angle)) };
      }
    });
    return positions;
  }

  function windowShape() { return Math.max(cy.width(), 1) / Math.max(cy.height(), 1); }

  // One component: turned by a quarter turn when it is tall and the window wide (or the other way round),
  // which keeps every distance, then its short side stretched by at most stretchLimit (1 when several
  // components are packed afterwards, FORCE_MAX_STRETCH when it is the only one).
  function turnToWindow(nodes, stretchLimit) {
    var box = nodes.boundingBox({ includeLabels: false, includeOverlays: false });
    var width = Math.max(box.w, 1);
    var height = Math.max(box.h, 1);
    var target = windowShape();
    var turn = (width / height - 1) * (target - 1) < 0;
    var shape = turn ? height / width : width / height;
    var stretchX = shape < target ? Math.min(stretchLimit, target / shape) : 1;
    var stretchY = shape > target ? Math.min(stretchLimit, shape / target) : 1;
    var middleX = (box.x1 + box.x2) / 2;
    var middleY = (box.y1 + box.y2) / 2;
    nodes.forEach(function (node) {
      var position = node.position();
      var x = position.x - middleX;
      var y = position.y - middleY;
      if (turn) { var swap = x; x = -y; y = swap; }
      node.position({ x: x * stretchX, y: y * stretchY });
    });
  }

  // Several components: packed in rows, tallest first (ties in the given order), each keeping its own
  // arrangement. Several row widths are tried and the one whose result has the shape nearest to the
  // window's is kept.
  function shelfPack(items, rowWidth) {
    var x = 0;
    var y = 0;
    var rowHeight = 0;
    var width = 0;
    var places = items.map(function (item) {
      if (x > 0 && x + item.w > rowWidth) { x = 0; y += rowHeight; rowHeight = 0; }
      var place = { x: x, y: y };
      x += item.w;
      width = Math.max(width, x);
      rowHeight = Math.max(rowHeight, item.h);
      return place;
    });
    return { places: places, w: width, h: y + rowHeight };
  }

  function packComponents(parts) {
    var items = parts.map(function (part, index) {
      var box = part.nodes().boundingBox({ includeLabels: false, includeOverlays: false });
      return { part: part, index: index, box: box,
        w: Math.max(box.w, 1) + FORCE_COMPONENT_GAP, h: Math.max(box.h, 1) + FORCE_COMPONENT_GAP };
    });
    items.sort(function (a, b) { return b.h - a.h || a.index - b.index; });
    var area = 0;
    var widest = 0;
    items.forEach(function (item) { area += item.w * item.h; widest = Math.max(widest, item.w); });
    var target = windowShape();
    var best = null;
    var bestCost = Infinity;
    for (var step = 0; step <= 30; step += 1) {
      var packed = shelfPack(items, Math.max(widest, Math.sqrt(area * target) * (0.7 + step * 0.05)));
      var cost = Math.abs(Math.log((packed.w / packed.h) / target)) + 0.1 * Math.log(packed.w * packed.h / area);
      if (cost < bestCost - 1e-9) { bestCost = cost; best = packed; }
    }
    items.forEach(function (item, position) {
      var dx = best.places[position].x - item.box.x1;
      var dy = best.places[position].y - item.box.y1;
      item.part.nodes().forEach(function (node) {
        var at = node.position();
        node.position({ x: at.x + dx, y: at.y + dy });
      });
    });
  }

  function firstId(part) {
    var smallest = null;
    part.nodes().forEach(function (node) { if (smallest === null || node.id() < smallest) { smallest = node.id(); } });
    return smallest;
  }

  function runForceLayout(shown) {
    var nodes = shown.nodes();
    var partOfEdges = [];
    shown.edges().forEach(function (edge) {
      if (partOfType[edge.data('type')]) {
        partOfEdges.push({ id: edge.id(), source: edge.source().id(), target: edge.target().id() });
      }
    });
    var start = seededStart(nodes.map(function (node) { return node.id(); }), partOfEdges, FORCE_SEED);
    var pulled = shown.filter(function (item) { return item.isNode() || !headerType[item.data('type')]; });
    var parts = pulled.components().map(function (part) { return { part: part, size: part.nodes().length, first: firstId(part) }; });
    parts.sort(function (a, b) { return b.size - a.size || (a.first < b.first ? -1 : a.first > b.first ? 1 : 0); });
    var original = Math.random;
    Math.random = seededGenerator(FORCE_SEED + 1);
    try {
      cy.batch(function () { nodes.forEach(function (node) { node.position(start[node.id()]); }); });
      parts.forEach(function (entry) {
        if (entry.size > 1) { entry.part.layout(forceOptions()).run(); }
      });
    } finally {
      Math.random = original;
    }
    cy.batch(function () {
      parts.forEach(function (entry) {
        if (entry.size > 1) { turnToWindow(entry.part.nodes(), parts.length === 1 ? FORCE_MAX_STRETCH : 1); }
      });
      if (parts.length > 1) { packComponents(parts.map(function (entry) { return entry.part; })); }
    });
  }

  // A layered layout of a star-shaped or very branching graph is one tall column (or one long row).
  // Make the drawing fill the window. The drawing is cut along its long side into some strips of equal
  // length that are put side by side (the order inside a strip, and so the ranks, are kept), and then
  // stretched along the short side by at most MAX_STRETCH (distances only grow, so nothing overlaps).
  // The strip count is the smallest one that brings the aspect ratio nearest to the window's. Pure
  // function of the positions and the window size, so the result is deterministic.
  var MAX_STRETCH = 2.5;
  var STRIP_GAP = 90;

  function aspectAfter(width, height, tall, count) {
    if (tall) { return (width * count + STRIP_GAP * (count - 1)) / (height / count); }
    return (width / count) / (height * count + STRIP_GAP * (count - 1));
  }

  function foldToWindow(nodes) {
    var box = nodes.boundingBox({ includeLabels: false, includeOverlays: false });
    var width = Math.max(box.w, 1);
    var height = Math.max(box.h, 1);
    var target = Math.max(cy.width(), 1) / Math.max(cy.height(), 1);
    var tall = width / height < target;
    var strips = 1;
    var bestCost = Infinity;
    var limit = Math.ceil(Math.sqrt(nodes.length)) + 1;
    for (var count = 1; count <= limit; count += 1) {
      var shape = aspectAfter(width, height, tall, count);
      var reached = tall ? Math.min(target, shape * MAX_STRETCH) : Math.max(target, shape / MAX_STRETCH);
      var cost = Math.abs(Math.log(reached / target));
      if (cost + 0.05 < bestCost) { bestCost = cost; strips = count; }
    }
    var stretch = 1;
    var folded = aspectAfter(width, height, tall, strips);
    if (tall && folded < target) { stretch = Math.min(MAX_STRETCH, target / folded); }
    if (!tall && folded > target) { stretch = Math.min(MAX_STRETCH, folded / target); }
    cy.batch(function () {
      nodes.forEach(function (node) {
        var position = node.position();
        var x = position.x - box.x1;
        var y = position.y - box.y1;
        if (tall) {
          var strip = Math.min(strips - 1, Math.floor(y / (height / strips)));
          x += strip * (width + STRIP_GAP);
          y -= strip * (height / strips);
          x *= stretch;
        } else {
          var row = Math.min(strips - 1, Math.floor(x / (width / strips)));
          x -= row * (width / strips);
          y += row * (height + STRIP_GAP);
          y *= stretch;
        }
        node.position({ x: x, y: y });
      });
    });
  }

  function runLayout() {
    var name = document.getElementById('layout').value;
    var shown = visibleElements();
    var count = shown.nodes().length;
    if (count === 0) { statusBox.textContent = 'No visible nodes'; return; }
    if (state.routeIds && routeShown().length) { routeLayout(); return; }
    state.lineActive = false;
    cy.edges('.routeline').removeClass('routeline');
    clearRouteStyles();
    statusBox.textContent = 'Arranging ' + plural(count, 'node', 'nodes');
    window.setTimeout(function () {
      try {
        // In the clustered view the header-level compositions do not take part in the layout and would
        // fan out from the model node across the drawing, so they are drawn faintly there.
        cy.batch(function () {
          cy.edges().forEach(function (edge) { edge.toggleClass('faint', name === 'force' && !!headerType[edge.data('type')]); });
        });
        var began = window.performance.now();
        if (name === 'force') {
          runForceLayout(shown);
        } else {
          shown.layout(layoutOptions(name, count)).run();
        }
        if (name === 'dagre') { foldToWindow(shown.nodes()); }
        document.body.setAttribute('data-arrange-ms', String(Math.round(window.performance.now() - began)));
        cy.fit(shown, 40);
        refreshMarks();       // the marks follow the zoom, so fit once more with them in place
        cy.fit(shown, 40);
        refreshMarks();
        statusBox.textContent = plural(count, 'node', 'nodes') + ' arranged';
      } catch (error) {
        fail(error.message);
      }
    }, 20);
  }

  // ---------------------------------------------------------------------------------- summary

  function updateSummary() {
    var nodes = cy.nodes().not('.hidden').length;
    var edges = cy.edges().not('.hidden').length;
    var highlighted = cy.elements().filter(function (item) { return item.data('sev') !== ''; }).length;
    document.getElementById('summary').textContent = nodes + ' of ' + plural(meta.shownNodeCount, 'node', 'nodes') +
      ' and ' + edges + ' of ' + plural(meta.shownEdgeCount, 'edge', 'edges') + ' visible; ' +
      plural(meta.findingCount, 'finding', 'findings') + ', ' +
      plural(highlighted, 'element', 'elements') + ' highlighted';
  }

  function updateStatistics() {
    var box = document.getElementById('stats');
    clear(box);
    var shown = visibleElements();
    var parts = shown.components();
    var sizes = parts.map(function (part, index) { return { index: index, size: part.nodes().length }; });
    sizes.sort(function (a, b) { return b.size - a.size || a.index - b.index; });
    var isolated = sizes.filter(function (s) { return s.size === 1; }).length;
    box.appendChild(tableOf([
      ['Visible nodes', shown.nodes().length],
      ['Visible edges', shown.edges().length],
      ['Components', parts.length],
      ['Isolated nodes', isolated],
      ['Largest component', sizes.length ? sizes[0].size : 0]
    ]));
    var list = el('ul', { 'class': 'results' });
    sizes.slice(0, 6).forEach(function (entry) {
      var button = el('button', { type: 'button', text: plural(entry.size, 'node', 'nodes') + ': show' });
      button.addEventListener('click', function () {
        cy.elements().unselect();
        cy.fit(parts[entry.index], 40);
      });
      list.appendChild(el('li', {}, [button]));
    });
    box.appendChild(el('div', { 'class': 'subhead', text: 'Largest components' }));
    box.appendChild(list);
  }

  // ----------------------------------------------------------------------------- the left panel

  function buildFilters() {
    var severityBox = document.getElementById('severity-filters');
    var severityCounts = countBy(data.findings, function (f) { return f.severity; });
    SEVERITIES.forEach(function (severity) {
      severityBox.appendChild(checkRow('sev-' + severity, glyph(severity), severity,
        severityCounts[severity] || 0, true, function (on) { state.severities[severity] = on; applyAll(); }));
    });
    var ruleBox = document.getElementById('rule-filters');
    if (!ruleNames.length) { ruleBox.appendChild(el('div', { 'class': 'muted', text: 'No findings in this graph.' })); }
    ruleNames.forEach(function (rule, index) {
      ruleBox.appendChild(checkRow('rule-' + index, null, rule, ruleCounts[rule], true,
        function (on) { state.rules[rule] = on; applyAll(); }));
    });
    function setAllRules(on) {
      ruleNames.forEach(function (rule, index) {
        state.rules[rule] = on;
        document.getElementById('rule-' + index).checked = on;
      });
      applyAll();
    }
    document.getElementById('rules-all').addEventListener('click', function () { setAllRules(true); });
    document.getElementById('rules-none').addEventListener('click', function () { setAllRules(false); });
    document.getElementById('show-heuristic').addEventListener('change', function (event) {
      state.showHeuristic = event.target.checked; applyAll();
    });
    document.getElementById('findings-only').addEventListener('change', function (event) {
      state.findingsOnly = event.target.checked; applyAll(); runLayout();
    });

    var classCounts = countBy(data.nodes, function (n) { return n.label; });
    var classBox = document.getElementById('class-filters');
    classNames.forEach(function (name, index) {
      var swatch = el('span', { 'class': 'swatch' });
      swatch.style.backgroundColor = style.classColours[name];
      classBox.appendChild(checkRow('cls-' + index, swatch, name, classCounts[name], true,
        function (on) { state.hiddenClasses[name] = !on; applyVisibility(); }));
    });
    var typeCounts = countBy(data.edges, function (e) { return e.type; });
    var typeBox = document.getElementById('type-filters');
    typeNames.forEach(function (name, index) {
      var sample = data.edges.filter(function (e) { return e.type === name; })[0];
      var note = el('span', { 'class': 'muted', text: sample.directed ? ' directed' : ' undirected' });
      var row = checkRow('type-' + index, null, name, typeCounts[name], true,
        function (on) { state.hiddenTypes[name] = !on; applyVisibility(); });
      row.querySelector('.name').parentNode.appendChild(note);
      typeBox.appendChild(row);
    });

    document.getElementById('connected-only').addEventListener('change', function (event) {
      state.connectedOnly = event.target.checked; applyVisibility();
    });
    document.getElementById('layout').addEventListener('change', runLayout);
    document.getElementById('relayout').addEventListener('click', runLayout);
    document.getElementById('fit').addEventListener('click', function () { cy.fit(visibleElements(), 30); });
  }

  // -------------------------------------------------------------------------------------- search

  function searchText(node) {
    var record = nodeById[node.id()];
    var tag = record.properties && record.properties.tagName ? record.properties.tagName : '';
    return [record.displayName, tag, record.label, record.iri].join('\n').toLowerCase();
  }

  // keepView: select without moving the view (the pane fits the neighbourhood instead)
  function focusNode(id, keepView) {
    var node = cy.getElementById(id);
    if (!node.length) { return; }
    if (node.hasClass('hidden')) {
      statusBox.textContent = 'That node is hidden by a filter';
      return;
    }
    if (statusBox.textContent === 'That node is hidden by a filter') { statusBox.textContent = ''; }
    cy.elements().unselect();
    node.select();
    if (!keepView) { cy.animate({ center: { eles: node }, zoom: Math.max(cy.zoom(), 1) }, { duration: 0 }); }
    showSelection(node);
  }

  function runSearch() {
    var query = document.getElementById('search').value.trim().toLowerCase();
    var list = document.getElementById('search-results');
    clear(list);
    cy.nodes().removeClass('match');
    var count = document.getElementById('search-count');
    if (!query) { count.textContent = ''; return; }
    var matches = cy.nodes().filter(function (node) { return searchText(node).indexOf(query) >= 0; });
    matches.addClass('match');
    count.textContent = matches.length + ' match' + (matches.length === 1 ? '' : 'es');
    matches.slice(0, 30).forEach(function (node) {
      var button = el('button', { type: 'button', text: node.data('name') + ' (' + node.data('cls') + ')' });
      button.addEventListener('click', function () { focusNode(node.id()); });
      list.appendChild(el('li', {}, [button]));
    });
  }

  function buildSearch() {
    var input = document.getElementById('search');
    input.addEventListener('input', runSearch);
    input.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') {
        var first = cy.nodes('.match').not('.hidden')[0];
        if (first) { focusNode(first.id()); }
      }
    });
  }

  // ------------------------------------------------------------------------------ details panel

  // The pages of a file, relative to this page, for the links between the views (navigation.js): this graph
  // page, the report, and the file's drawing, side-by-side and XML pages
  // when they are written.
  function own(object, key) {
    return object && typeof key === 'string' && Object.prototype.hasOwnProperty.call(object, key);
  }

  function pagesFor(file) {
    var pages = { graph: 'graph.html' };
    if (meta.reportHref) { pages.report = meta.reportHref; }
    if (own(meta.drawingPages, file)) {
      pages.drawing = meta.drawingPages[file][0];
      pages.view = meta.drawingPages[file][1];
    }
    if (own(meta.sourcePages, file)) { pages.source = meta.sourcePages[file]; }
    return pages;
  }

  function viewLinks(file, node, finding) {
    var box = el('div', { 'class': 'nav' });
    dexpiNavigation.fill(box, pagesFor(file), node, finding, 'graph');
    return box.querySelector('a') ? box : null;   // nothing but this page: no links
  }

  function findingBlock(finding) {
    var heuristic = finding.kind === 'heuristic';
    var head = el('div', { 'class': 'head' }, [
      glyph(finding.severity), el('strong', { text: finding.severity }),
      el('span', { 'class': 'rule', text: finding.ruleId }),
      el('span', { 'class': 'badge' + (heuristic ? ' heuristic' : ''), text: finding.kind || 'reserved' })
    ]);
    var block = el('div', { 'class': 'finding' }, [head, el('div', { text: finding.message })]);
    if (heuristic) {
      block.appendChild(el('div', { 'class': 'muted',
        text: 'Heuristic: an observation about the file, not a proven violation.' }));
    }
    var where = finding.location.file + (finding.location.line ? ':' + finding.location.line : '');
    block.appendChild(el('div', { 'class': 'muted', text: where }));
    if (finding.causeId) {
      block.appendChild(el('div', { 'class': 'muted cause', text: 'Cause ' + finding.causeId }));
    }
    var links = viewLinks(finding.location.file, finding.location.iri, finding.findingId);
    if (links) { block.appendChild(links); }
    return block;
  }

  function pathButtons(node) {
    var from = el('button', { type: 'button', text: 'Path starts here' });
    from.addEventListener('click', function () { setPathEnd('pathFrom', node.id()); });
    var to = el('button', { type: 'button', text: 'Path ends here' });
    to.addEventListener('click', function () { setPathEnd('pathTo', node.id()); });
    var around = el('button', { type: 'button', text: 'Show neighbourhood' });
    around.addEventListener('click', function () { showNeighbourhood(); });
    var note = el('p', { id: 'path-note', 'class': 'path-note', 'aria-live': 'polite', text: pathNote() });
    note.hidden = !note.textContent;
    var box = el('div', {}, [from, to, around, note]);
    if (routes.available && routes.noteFor(node.id())) {
      box.appendChild(el('p', { 'class': 'muted route-none', text: routes.noteFor(node.id()) }));
    }
    if (routes.available && routes.canRoute(node.id())) {
      box.appendChild(el('div', {}, [routeButton('routeFrom', node.id(), 'Route starts here'),
        routeButton('routeTo', node.id(), 'Route ends here')]));
      var routeNote = el('p', { id: 'route-note', 'class': 'path-note', 'aria-live': 'polite', text: routeNoteText() });
      routeNote.hidden = !routeNote.textContent;
      box.appendChild(routeNote);
    }
    return box;
  }

  // Inside the side-by-side page (view.html) a selection made here is sent to that page, which
  // updates the drawing beside it; a selection read from the address fragment is not sent back.
  // The message holds only the identifier; the target origin is "*" because a page opened from
  // the file system has no origin to name. view.html checks the sending frame.
  function announce(id) {
    if (!state.quiet && window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'dexpi-kg-select', node: id }, '*');
    }
  }

  function showSelection(item) {
    var panel = document.getElementById('panel-selection');
    clear(panel);
    state.selected = item.id();
    var isNode = item.isNode();
    var record = isNode ? nodeById[item.id()] : edgeById[item.id()];
    // the drawing knows every node but only the edges with findings, so other edges are not sent
    if (isNode || (record.findingIds || []).length) { announce(item.id()); }
    document.getElementById('neighbourhood').disabled = !isNode;
    if (isNode) {
      var tag = record.properties && record.properties.tagName;
      panel.appendChild(el('h2', { text: record.displayName }));
      // the same element in the other views; inside view.html they replace the
      // side-by-side page, as the report link does
      var links = viewLinks(record.provenance && record.provenance.sourceFile, record.iri, null);
      if (links) { panel.appendChild(links); }
      var rows = [['Class', record.label]];
      if (record.dexpiClass) { rows.push(['DEXPI class', record.dexpiClass]); }
      if (record.dexpiClassUri) { rows.push(['DEXPI class address', record.dexpiClassUri]); }
      rows.push(['Tag', tag || 'none'], ['Identifier', record.iri]);
      panel.appendChild(tableOf(rows));
      panel.appendChild(pathButtons(item));
    } else {
      panel.appendChild(el('h2', { text: record.type + ' (edge)' }));
      var source = nodeById[record.source];
      var target = nodeById[record.target];
      panel.appendChild(tableOf([
        ['Type', record.type],
        ['From', source ? source.displayName : record.source],
        ['To', target ? target.displayName : record.target],
        ['Directed', record.directed ? 'yes (arrow)' : 'no'],
        ['Origin', record.origin === 'inferred' ? 'inferred by the analyser (dashed)' : 'declared in the file'],
        ['Identifier', record.iri]
      ]));
    }
    var attached = (record.findingIds || []).map(function (id) { return findingsById[id]; });
    panel.appendChild(el('h3', { text: 'Findings (' + attached.length + ')' }));
    if (!attached.length) { panel.appendChild(el('div', { 'class': 'muted', text: 'None attached.' })); }
    attached.forEach(function (finding) { panel.appendChild(findingBlock(finding)); });
    var props = objectPairs(record.properties).filter(function (pair) { return pair[0] !== 'genericAttributes'; });
    if (props.length) { panel.appendChild(el('h3', { text: 'Properties' })); panel.appendChild(tableOf(props)); }
    var attributes = record.properties && record.properties.genericAttributes !== undefined
      ? attributeTable(String(record.properties.genericAttributes)) : null;
    if (attributes) { panel.appendChild(el('h3', { text: 'Generic attributes' })); panel.appendChild(attributes); }
    else if (record.properties && record.properties.genericAttributes !== undefined) {
      panel.appendChild(el('h3', { text: 'Generic attributes' }));
      panel.appendChild(tableOf([['genericAttributes', record.properties.genericAttributes]]));
    }
    panel.appendChild(el('h3', { text: 'Provenance' }));
    panel.appendChild(tableOf(objectPairs(record.provenance)));
    selectTab('selection');
  }

  function showNothing() {
    var panel = document.getElementById('panel-selection');
    clear(panel);
    state.selected = null;
    document.getElementById('neighbourhood').disabled = true;
    panel.appendChild(el('p', { 'class': 'muted',
      text: 'Select a node or an edge to see its class, name, tag, provenance and the findings attached to it.' }));
  }

  function renderFindingsPanel() {
    var panel = document.getElementById('panel-findings');
    clear(panel);
    var order = {};
    SEVERITIES.forEach(function (s, i) { order[s] = i; });
    var list = data.findings.slice().sort(function (a, b) {
      return order[a.severity] - order[b.severity] || (a.ruleId < b.ruleId ? -1 : a.ruleId > b.ruleId ? 1 : 0) ||
        (a.findingId < b.findingId ? -1 : 1);
    }).filter(function (finding) { return activeFindings([finding.findingId]).length > 0; });
    panel.appendChild(el('p', { 'class': 'muted', text: list.length + ' of ' + data.findings.length +
      (data.findings.length === 1 ? ' finding matches' : ' findings match') + ' the filters. ' +
      meta.undrawnFindingCount + (meta.undrawnFindingCount === 1 ? ' has' : ' have') +
      ' no node or edge in this graph.' }));
    list.slice(0, 300).forEach(function (finding) {
      var block = findingBlock(finding);
      var iri = finding.location.iri;
      if (iri && cy.getElementById(iri).length) {
        var button = el('button', { type: 'button', 'class': 'link', text: 'Show on the graph' });
        button.addEventListener('click', function () {
          var item = cy.getElementById(iri);
          if (item.isNode()) { focusNode(iri); } else { cy.elements().unselect(); item.select(); showSelection(item); }
        });
        block.appendChild(button);
      } else {
        block.appendChild(el('div', { 'class': 'undrawn', text: 'Not drawn: this finding has no node or edge.' }));
      }
      panel.appendChild(block);
    });
    if (list.length > 300) {
      panel.appendChild(el('p', { 'class': 'muted', text: 'Only the first 300 are listed. Use the filters.' }));
    }
  }

  function selectTab(name) {
    ['selection', 'findings'].forEach(function (tab) {
      document.getElementById('tab-' + tab).setAttribute('aria-selected', String(tab === name));
      document.getElementById('panel-' + tab).hidden = tab !== name;
    });
  }

  // ------------------------------------------------------------------------ neighbourhood, path

  // Restricts the view to the nodes within depth steps of the node id; the layout is not rerun.
  // While a route is set the neighbourhood is added to what is shown instead: the route
  // and the earlier additions stay, the new nodes are placed near the nodes they hang on
  // (placeAdded, called by runLayout), and nothing already shown moves.
  // The shortest connection, in the whole graph, from node id to the nearest node that is shown (the
  // hidden nodes on the way, nearest to id first); empty when id is shown or nothing connects.
  function connectionToShown(id) {
    var root = cy.getElementById(id);
    if (!root.length || !root.hasClass('hidden')) { return []; }
    var previous = {};
    previous[id] = null;
    var queue = [id];
    for (var c = 0; c < queue.length; c += 1) {
      var current = cy.getElementById(queue[c]);
      var next = undirectedNeighbours(current, function (edge) {
        return !state.hiddenTypes[edge.data('type')] && !headerType[edge.data('type')];
      }).sort(function (a, b) { return a.id() < b.id() ? -1 : a.id() > b.id() ? 1 : 0; });
      for (var k = 0; k < next.length; k += 1) {
        var other = next[k];
        if (other.id() in previous) { continue; }
        previous[other.id()] = queue[c];
        if (!other.hasClass('hidden')) {
          var path = [];
          for (var at = queue[c]; at !== null; at = previous[at]) { path.push(at); }
          return path;
        }
        queue.push(other.id());
      }
    }
    return [];
  }

  function setNeighbourhood(id, depth) {
    state.neighbourhoodKey = id + '\n' + depth;
    document.getElementById('neighbourhood-reset').disabled = false;
    if (state.routeIds) {
      // with a route set a selection adds the element, its shortest connection to what is shown and its
      // direct neighbours, not a neighbourhood of the pane's depth: nothing is detached
      var found = {};
      found[id] = true;
      // direct neighbours, without the header relationships (they would join the element to the drawing
      // and the model nodes, which hang on every plant item)
      undirectedNeighbours(cy.getElementById(id), function (edge) {
        return !state.hiddenTypes[edge.data('type')] && !headerType[edge.data('type')];
      }).forEach(function (other) { found[other.id()] = true; });
      connectionToShown(id).forEach(function (node) { found[node] = true; });
      var before = {};
      cy.nodes().not('.hidden').forEach(function (node) { before[node.id()] = true; });
      if (state.neighbourhood) {
        state.neighbourhood = Object.assign({}, state.neighbourhood, found);
        applyVisibility();
      }
      state.pendingAdd = cy.nodes().not('.hidden').filter(function (node) { return !before[node.id()]; })
        .map(function (node) { return node.id(); });
      state.addAnchor = id;
      cy.getElementById(id).addClass('clicked');
      document.getElementById('neighbourhood-status').textContent = 'Showing the route and, for each element ' +
        'selected since, the element, its shortest connection to what is shown and its direct neighbours ' +
        '(added, nothing removed); the last was ' + nodeById[id].displayName + '. "Reset" returns to the route alone.';
      return;
    }
    state.neighbourhood = neighbourhoodOf(id, depth);
    state.pendingAdd = null;
    document.getElementById('neighbourhood-status').textContent = 'Showing nodes within ' + depth +
      ' step(s) of ' + nodeById[id].displayName + '.';
    applyVisibility();
  }

  // The route as a line, the other nodes in bands. With a route set the route's nodes lie
  // on one horizontal line in route order, from the start on the left to the end on the right, evenly
  // spaced: the edges between consecutive route nodes are straight pieces of that line and cannot
  // cross. Every other shown node lies above or below the line, never on it: next to the route node it
  // hangs on (its x position, or the middle of the route nodes it hangs on), the farther out the more
  // steps it is from the route. Segments and systems go above, everything else below; a node that hangs
  // on a node placed on one side stays on that side. Nodes of one row are one slot apart; a crowded row
  // sends the node to the next row outward. A node joined to nothing shown goes in an outer band. A
  // preset layout computed here: no layout library, the same input gives the same positions.
  var ROUTE_SPACING = 100;
  var BAND_START = 90;
  var BAND_STEP = 60;
  var SLOT = 80;
  var MAX_SHIFT = 5;
  var OUTER_LEVEL = 13;
  var ABOVE_CLASS = /(Segment|System)$/;

  function placeRouteLine(order) {
    cy.batch(function () {
      order.forEach(function (id, i) { cy.getElementById(id).position({ x: i * ROUTE_SPACING, y: 0 }); });
    });
  }

  // Places the shown nodes `ids` that are not on the route. `reset` forgets the earlier placement
  // (the route was set or reset); otherwise only the new nodes are placed and the others stay.
  function placeBands(ids, reset, order) {
    if (reset || !state.levels) { state.levels = {}; state.sides = {}; state.rows = {}; }
    var levels = state.levels, sides = state.sides, rows = state.rows;
    order.forEach(function (id) { levels[id] = 0; });
    function take(side, row, slot) {
      var key = side + ':' + row;
      rows[key] = rows[key] || {};
      if (rows[key][slot]) { return false; }
      rows[key][slot] = true;
      return true;
    }
    function put(id, side, level, x, limit) {
      var slot = Math.round(x / SLOT);
      for (var row = Math.max(0, level - 1); ; row += 1) {
        for (var shift = 0; shift <= limit; shift += 1) {
          var tries = shift === 0 ? [0] : [shift, -shift];
          for (var t = 0; t < tries.length; t += 1) {
            if (take(side, row, slot + tries[t])) {
              cy.getElementById(id).position({ x: (slot + tries[t]) * SLOT, y: side * (BAND_START + row * BAND_STEP) });
              levels[id] = level; sides[id] = side;
              return;
            }
          }
        }
      }
    }
    var pending = ids.filter(function (id) { return !(id in levels); }).sort();
    cy.batch(function () {
      while (pending.length) {
        var rest = [];
        var progress = false;
        pending.forEach(function (id) {
          var parents = [];
          cy.getElementById(id).neighborhood('node').not('.hidden').forEach(function (other) {
            if (other.id() in levels) { parents.push(other); }
          });
          if (!parents.length) { rest.push(id); return; }
          var low = Math.min.apply(null, parents.map(function (p) { return levels[p.id()]; }));
          var attached = parents.filter(function (p) { return levels[p.id()] === low; });
          var x = attached.reduce(function (sum, p) { return sum + p.position().x; }, 0) / attached.length;
          var side = low === 0 ? (ABOVE_CLASS.test(cy.getElementById(id).data('cls') || '') ? -1 : 1)
            : (sides[attached[0].id()] || 1);
          put(id, side, low + 1, x, MAX_SHIFT);
          progress = true;
        });
        if (!progress && rest.length) {
          // joined to nothing placed: the outer band, below the lowest row, from the left of the route
          put(rest[0], 1, OUTER_LEVEL, 0, 400);
          rest = rest.slice(1);
        }
        pending = rest;
      }
    });
  }

  // The view of a route: everything shown, the whole route and its bands, at any zoom.
  function fitRoute() {
    var shown = visibleElements();
    if (!shown.length) { return; }
    cy.fit(shown, PANE_MARGIN);
    // the whole route and its bands are in view whatever the zoom; the route nodes and the clicked
    // elements keep a label of about ten pixels on the screen (at most 16 units in the drawing)
    var size = Math.max(10, Math.min(16, 10 / Math.max(cy.zoom(), 0.01)));
    cy.nodes('.onroute, .clicked').addClass('routefont').style('font-size', size);
    refreshMarks();
  }

  function clearRouteStyles() {
    cy.nodes('.routefont').removeStyle('font-size').removeClass('routefont');
    cy.nodes('.clicked').removeClass('clicked');
  }

  function routeShown() {
    return (state.routeOrder || []).filter(function (id) {
      var node = cy.getElementById(id);
      return node.length && !node.hasClass('hidden');
    });
  }

  // Arranges the route and the bands: all anew, or only the nodes added by the last click.
  function routeLayout() {
    var order = routeShown();
    var onRoute = {};
    order.forEach(function (id) { onRoute[id] = true; });
    var added = state.pendingAdd;
    state.pendingAdd = null;
    state.lineActive = true;
    if (added) {
      placeBands(added.filter(function (id) { return !onRoute[id]; }), false, order);
    } else {
      cy.edges('.routeline').removeClass('routeline');
      order.forEach(function (id, i) {
        if (i > 0) { cy.getElementById(id).edgesWith(cy.getElementById(order[i - 1])).addClass('routeline'); }
      });
      placeRouteLine(order);
      var others = [];
      cy.nodes().not('.hidden').forEach(function (node) { if (!onRoute[node.id()]) { others.push(node.id()); } });
      placeBands(others, true, order);
    }
    fitRoute();
    statusBox.textContent = 'Route as a line, ' + plural(visibleElements().nodes().length - order.length, 'other node', 'other nodes') +
      ' around it';
  }

  function showNeighbourhood() {
    if (!state.selected || !nodeById[state.selected]) { return; }
    var depth = Math.max(1, Math.min(8, parseInt(document.getElementById('depth').value, 10) || 1));
    setNeighbourhood(state.selected, depth);
    runLayout();
  }

  // The graph pane shows the route alone: what was added by earlier selections goes.
  function startFromRoute() {
    state.neighbourhood = Object.assign({}, state.routeIds);
    state.neighbourhoodKey = null;
    state.pendingAdd = null;
    cy.nodes('.clicked').removeClass('clicked');
    document.getElementById('neighbourhood-reset').disabled = true;
    document.getElementById('neighbourhood-status').textContent = 'Showing the route alone.';
    applyVisibility();
  }

  function resetNeighbourhood() {
    if (state.routeIds && state.neighbourhood) {
      startFromRoute();   // with a route set, back to the route alone
      runLayout();
      return;
    }
    state.neighbourhood = null;
    state.neighbourhoodKey = null;
    document.getElementById('neighbourhood-reset').disabled = true;
    document.getElementById('neighbourhood-status').textContent = '';
    applyVisibility();
    runLayout();
  }

  // What the node panel says about the path finder: what is set and what to do next.
  function pathNote() {
    var from = state.pathFrom ? nodeById[state.pathFrom].displayName : '';
    var to = state.pathTo ? nodeById[state.pathTo].displayName : '';
    if (from && to) {
      var result = document.getElementById('path-result').textContent;
      return 'Path from ' + from + ' to ' + to + '. ' + result +
        ' "Clear" in the path finder removes it.';
    }
    if (from) { return 'Path start: ' + from + '. Now select another node and press "Path ends here".'; }
    if (to) { return 'Path end: ' + to + '. Now select another node and press "Path starts here".'; }
    return '';
  }

  function showPathNote() {
    var note = document.getElementById('path-note');
    if (!note) { return; }
    note.textContent = pathNote();
    note.hidden = !note.textContent;
  }

  // The start and end marks on the graph (an outline and a label) follow the state.
  function markPathEnds() {
    cy.batch(function () {
      cy.nodes('.pathstart').removeClass('pathstart');
      cy.nodes('.pathend').removeClass('pathend');
      if (state.pathFrom) { cy.getElementById(state.pathFrom).addClass('pathstart'); }
      if (state.pathTo) { cy.getElementById(state.pathTo).addClass('pathend'); }
    });
    updatePathLabels();
  }

  // Pressing "Path starts here" or "Path ends here" shows at once what happened: the node is
  // marked on the graph, the path finder opens and names both ends, the node panel says what to do
  // next, and when both ends are set the shortest path is found and shown.
  function setPathEnd(which, id) {
    if (!nodeById[id]) { return; }
    state[which] = id;
    var field = document.getElementById(which === 'pathFrom' ? 'path-from' : 'path-to');
    field.textContent = nodeById[id].displayName;
    field.className = '';
    document.getElementById('path-find').disabled = !(state.pathFrom && state.pathTo);
    document.getElementById('path-section').open = true;
    markPathEnds();
    if (state.pathFrom && state.pathTo) {
      findPath();
    } else {
      clearPath();
      statusBox.textContent = 'Path ' + PATH_WORDS[which] + ': ' + nodeById[id].displayName;
    }
    showPathNote();
  }

  // Inside view.html the nodes of the path are sent to the side-by-side page, which passes them
  // on to the drawing (an empty list clears the path there).
  function announcePath(nodeIds) {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'dexpi-kg-path', nodes: nodeIds }, '*');
    }
  }

  function clearPath() {
    var shown = cy.elements('.onpath').length > 0;
    cy.elements().removeClass('dim').removeClass('onpath');
    clear(document.getElementById('path-steps'));
    document.getElementById('path-result').textContent = '';
    if (shown) { announcePath([]); }
  }

  function clearPathEnds() {
    clearPath();
    state.pathFrom = null; state.pathTo = null;
    ['path-from', 'path-to'].forEach(function (id) {
      var field = document.getElementById(id);
      field.textContent = 'not set';
      field.className = 'muted';
    });
    document.getElementById('path-find').disabled = true;
    markPathEnds();
    showPathNote();
    statusBox.textContent = 'Path cleared';
  }

  function findPath() {
    clearPath();
    dropRoute();   // the route finder and the path finder show one result at a time
    var follow = document.getElementById('path-directed').checked;
    var start = state.pathFrom;
    var goal = state.pathTo;
    var previous = {};
    previous[start] = null;
    var queue = [start];
    var cursor = 0;
    while (cursor < queue.length && !(goal in previous)) {
      var current = cy.getElementById(queue[cursor]);
      cursor += 1;
      current.connectedEdges().not('.hidden').forEach(function (edge) {
        // the header relationships (has model, has metadata, has drawing, has plant item) are left
        // out: through the model node they would make almost every shortest path
        if (headerType[edge.data('type')]) { return; }
        var forward = edge.source().id() === current.id();
        if (follow && edge.data('directed') && !forward) { return; }
        var other = forward ? edge.target() : edge.source();
        if (other.hasClass('hidden') || other.id() in previous) { return; }
        previous[other.id()] = { node: current.id(), edge: edge.id() };
        queue.push(other.id());
      });
    }
    var result = document.getElementById('path-result');
    if (!(goal in previous)) {
      result.textContent = 'No path between these nodes in the visible graph' +
        (follow ? ' when directions are followed' : '') +
        ' (the header relationships, such as has model, are not followed).' +
        (state.neighbourhood ? ' Only a neighbourhood is shown; "Show everything" under Focus searches the whole graph.' : '');
      statusBox.textContent = 'No path found';
      showPathNote();
      return;
    }
    var nodeIds = [goal];
    var edgeIds = [];
    for (var step = previous[goal]; step; step = previous[step.node]) {
      edgeIds.push(step.edge);
      nodeIds.push(step.node);
    }
    nodeIds.reverse();
    cy.elements().addClass('dim');
    var onPath = cy.collection();
    nodeIds.forEach(function (id) { onPath = onPath.union(cy.getElementById(id)); });
    edgeIds.forEach(function (id) { onPath = onPath.union(cy.getElementById(id)); });
    onPath.removeClass('dim').addClass('onpath');
    result.textContent = 'Shortest path: ' + plural(nodeIds.length, 'node', 'nodes') + ', ' + plural(edgeIds.length, 'edge', 'edges') + '.';
    statusBox.textContent = result.textContent;
    var steps = document.getElementById('path-steps');
    nodeIds.forEach(function (id) {
      var button = el('button', { type: 'button', text: nodeById[id].displayName });
      button.addEventListener('click', function () { focusNode(id); });
      steps.appendChild(el('li', {}, [button]));
    });
    cy.stop(true);        // a pending centring on the selected node must not undo the fit
    cy.fit(onPath, 60);
    queueMarkLabels();
    showPathNote();
    announcePath(nodeIds);
  }

  // --------------------------------------------------------------------------- piping route
  // "Route starts here" and "Route ends here" on a node on a piping connection. The search and the
  // list come from routes.js, from the route data of the page (the whole graph, also when the view
  // is filtered); the route is drawn as the path is, on the nodes that are shown. Inside view.html
  // the two ends are sent to the side-by-side page, which passes them on to the drawing, and the
  // drawing's choice arrives the same way (quietly: it is not sent back).
  function routeButton(which, id, words) {
    var button = el('button', { type: 'button', text: words });
    button.addEventListener('click', function () { setRouteEnd(which, id); });
    return button;
  }

  function routeName(id) { return routes.endName(id); }

  function routeNoteText() {
    var from = state.routeFrom ? routeName(state.routeFrom) : '';
    var to = state.routeTo ? routeName(state.routeTo) : '';
    if (from && to) { return 'Route from ' + from + ' to ' + to + '. "Clear route" under Piping route removes it.'; }
    if (from) { return 'Route start: ' + from + '. Now select another element and press "Route ends here".'; }
    if (to) { return 'Route end: ' + to + '. Now select another element and press "Route starts here".'; }
    return '';
  }

  function announceRoute() {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'dexpi-kg-route', from: state.routeFrom || '', to: state.routeTo || '' }, '*');
    }
  }

  function clearRouteDisplay() {
    cy.elements().removeClass('onroute');
    clear(document.getElementById('route-result'));
    document.getElementById('route-shown').textContent = '';
  }

  function markRouteEnds() {
    cy.batch(function () {
      cy.nodes('.routestart').removeClass('routestart');
      cy.nodes('.routeend').removeClass('routeend');
      if (state.routeFrom) { cy.getElementById(state.routeFrom).addClass('routestart'); }
      if (state.routeTo) { cy.getElementById(state.routeTo).addClass('routeend'); }
    });
    updatePathLabels();
  }

  function showRoute() {
    var wasLine = state.lineActive;
    state.routeIds = null;
    state.routeOrder = null;
    clearPath();
    clearRouteDisplay();
    [['route-from', state.routeFrom], ['route-to', state.routeTo]].forEach(function (pair) {
      var field = document.getElementById(pair[0]);
      field.textContent = pair[1] ? routeName(pair[1]) : 'not set';
      field.className = pair[1] ? '' : 'muted';
    });
    markRouteEnds();
    var note = document.getElementById('route-note');
    if (note) { note.textContent = routeNoteText(); note.hidden = !note.textContent; }
    if (!(state.routeFrom && state.routeTo)) { leaveRouteLine(wasLine); return; }
    var result = routes.find(state.routeFrom, state.routeTo);
    var box = document.getElementById('route-result');
    routes.render(result, box, function (iri) { focusNode(iri); });
    if (!result.ok) { leaveRouteLine(wasLine); statusBox.textContent = 'No route found'; return; }
    var ids = routes.iris(result);
    // the whole route stays visible, whatever is clicked later; a node a filter hides
    // stays hidden and is counted below
    state.routeIds = {};
    state.routeOrder = ids.filter(function (id) { return nodeById[id]; });
    ids.forEach(function (id) { if (nodeById[id]) { state.routeIds[id] = true; } });
    var grew = false;
    var fresh = !state.lineActive || state.routeOrder.join('\n') !== state.routeKey;
    if (fresh && (state.neighbourhood || IN_PANE)) {
      // a route newly set: the pane starts from the route alone, not from the neighbourhood of the
      // click made before it; later clicks add to it
      startFromRoute();
      grew = true;
    } else if (state.neighbourhood) {
      ids.forEach(function (id) {
        if (nodeById[id] && !state.neighbourhood[id]) { state.neighbourhood[id] = true; grew = true; }
      });
      if (grew) { applyVisibility(); }
    }
    var onRoute = cy.collection();
    var shown = 0;
    ids.forEach(function (id, i) {
      var node = cy.getElementById(id);
      if (node.length && !node.hasClass('hidden')) {
        shown += 1;
        onRoute = onRoute.union(node);
        if (i > 0) {
          var before = cy.getElementById(ids[i - 1]);
          if (before.length) {
            onRoute = onRoute.union(node.edgesWith(before).filter(function (edge) {
              var type = edge.data('type');
              return type === 'CONNECTED_TO' || type === 'HAS_NOZZLE';
            }));
          }
        }
      }
    });
    onRoute.addClass('onroute');   // not faded: the rest of the graph keeps its look
    statusBox.textContent = 'Route: ' + plural(ids.length, 'node', 'nodes') + ' (' + shown + ' shown in this graph).';
    if (shown < ids.length) {
      document.getElementById('route-shown').textContent = (ids.length - shown) +
        ' of the ' + ids.length + ' nodes of the route are not shown in this graph (a filter or the node limit hides them); the list below is complete.';
    }
    document.getElementById('route-section').open = true;
    var key = state.routeOrder.join('\n');
    cy.stop(true);
    if (!state.lineActive || key !== state.routeKey || grew) {
      state.routeKey = key;
      state.pendingAdd = null;
      if (routeShown().length) { routeLayout(); } else { leaveRouteLine(wasLine); }
    } else {
      fitRoute();
    }
    queueMarkLabels();
  }

  // the route is gone: the layouts of the graph come back
  function leaveRouteLine(was) {
    state.lineActive = false;
    state.routeKey = null;
    if (was) { runLayout(); }
  }

  function setRouteEnd(which, id, quiet) {
    if (id && !routes.canRoute(id)) { return; }
    state[which] = id || null;
    document.getElementById('route-section').open = true;
    showRoute();
    if (!quiet) { announceRoute(); }
  }

  function clearRoute(quiet) {
    state.routeFrom = null; state.routeTo = null;
    showRoute();
    statusBox.textContent = 'Route cleared';
    if (!quiet) { announceRoute(); }
  }

  // the display, the ends and the other pane, when something else takes over the highlight
  function dropRoute() {
    if (state.routeFrom || state.routeTo) { clearRoute(false); }
  }

  window.addEventListener('message', function (event) {
    var message = event.data;
    if (!routes.available || event.source !== window.parent || window.parent === window || !message ||
        typeof message !== 'object' || message.type !== 'dexpi-kg-route') { return; }
    var from = typeof message.from === 'string' && routes.canRoute(message.from) ? message.from : null;
    var to = typeof message.to === 'string' && routes.canRoute(message.to) ? message.to : null;
    if (from === state.routeFrom && to === state.routeTo) { return; }
    state.routeFrom = from; state.routeTo = to;
    showRoute();
  });

  function buildFocus() {
    if (routes.available) {
      document.getElementById('route-section').hidden = false;
      document.getElementById('route-clear').addEventListener('click', function () { clearRoute(false); });
    }
    document.getElementById('neighbourhood').addEventListener('click', showNeighbourhood);
    document.getElementById('neighbourhood-reset').addEventListener('click', resetNeighbourhood);
    document.getElementById('path-find').addEventListener('click', findPath);
    document.getElementById('path-clear').addEventListener('click', clearPathEnds);
  }

  // ---------------------------------------------------------------------------------- start up

  // The address fragment holds key=value pairs joined by "&": node=<node identifier> (as written by
  // report.html, percent-encoded), layout=dagre or layout=force, and hops=<n> (1 to 8; larger
  // numbers count as 8). With hops, the neighbourhood filter is applied around the node on load:
  // only the nodes within n steps are shown, arranged anew, and the node is centred, as the button
  // "Show neighbourhood of selected node" does with that depth. Without hops, node= only selects
  // and centres the node, as before (the side-by-side page view.html uses hops=2).
  function hashValue(key) {
    var parts = window.location.hash.replace(/^#/, '').split('&');
    for (var i = 0; i < parts.length; i += 1) {
      var cut = parts[i].indexOf('=');
      if (cut > 0 && parts[i].slice(0, cut) === key) {
        try { return decodeURIComponent(parts[i].slice(cut + 1)); } catch (error) { return null; }
      }
    }
    return null;
  }

  function hashTarget() { return hashValue('node'); }

  function hashHops() {
    var text = hashValue('hops');
    if (text === null || !/^[0-9]{1,6}$/.test(text)) { return 0; }
    return Math.min(8, parseInt(text, 10));
  }

  // Applies the neighbourhood named by node= and hops=; true when the visible nodes changed.
  function neighbourhoodFromHash() {
    var id = hashTarget();
    var hops = hashHops();
    if (!id || !hops || !nodeById[id] || !cy.getElementById(id).length) { return false; }
    if (state.neighbourhoodKey === id + '\n' + hops) { return false; }
    document.getElementById('depth').value = String(hops);
    setNeighbourhood(id, hops);
    return true;
  }

  function layoutFromHash() {
    var wanted = hashValue('layout');
    if (wanted === 'force' || wanted === 'dagre') { document.getElementById('layout').value = wanted; }
  }

  // In a pane showing a neighbourhood the whole neighbourhood is fitted with a margin, so no node is
  // cut off; zooming in on the selected node would push its neighbours out of the small pane.
  function paneFitsNeighbourhood() { return IN_PANE && state.neighbourhood !== null; }

  function fitPane() {
    var shown = visibleElements();
    if (!shown.length) { return; }
    if (state.lineActive) { fitRoute(); return; }
    cy.fit(shown, PANE_MARGIN);
    refreshMarks();       // the marks follow the zoom, so fit once more with them in place
    cy.fit(shown, PANE_MARGIN);
    refreshMarks();
  }

  function selectFromHash() {
    var id = hashTarget();
    if (id && cy.getElementById(id).length) {
      var keepView = paneFitsNeighbourhood();
      state.quiet = true;
      try { focusNode(id, keepView); } finally { state.quiet = false; }
      if (keepView) { fitPane(); }
    }
  }

  // The pane is small: the controls start collapsed, and the large-graph hint becomes one short line,
  // or is left out when the pane shows a neighbourhood (the advice is for the whole graph).
  function setUpPane() {
    document.body.classList.add('in-pane');   // viewer.css: the graph fills the pane, above the controls
    Array.prototype.forEach.call(document.querySelectorAll('#controls details'), function (part) {
      part.open = false;
    });
    var notice = document.getElementById('notice');
    if (notice) { notice.title = notice.textContent; }
    var hint = document.getElementById('hint');
    if (hint && !hint.hidden) {
      document.getElementById('hint-text').textContent = 'Large graph: ' +
        plural(data.nodes.length, 'node', 'nodes') + '. Search and filters are in the controls.';
      document.getElementById('hint-findings').hidden = true;
    }
  }

  function hidePaneHintForNeighbourhood() {
    var hint = document.getElementById('hint');
    if (IN_PANE && hint && state.neighbourhood !== null) { hint.hidden = true; }
  }

  if (IN_PANE) { setUpPane(); }
  document.getElementById('graph-title').textContent = meta.title;
  document.title = 'Graph: ' + meta.title;
  if (meta.reportHref) {
    var link = document.getElementById('report-link');
    link.setAttribute('href', meta.reportHref);
    link.hidden = false;
    // in the graph pane of view.html the report replaces the side-by-side page, not the pane
    if (/^dexpi-kg-view-/.test(window.name)) { link.setAttribute('target', '_parent'); }
  }
  buildFilters();
  buildSearch();
  buildFocus();

  cy.on('tap', 'node, edge', function (event) { showSelection(event.target); });
  // with a route set, a node selected in the graph adds its neighbourhood too
  cy.on('tap', 'node', function (event) {
    if (!state.routeIds || !state.neighbourhood) { return; }
    var depth = Math.max(1, Math.min(8, parseInt(document.getElementById('depth').value, 10) || 1));
    setNeighbourhood(event.target.id(), depth);
    runLayout();
  });
  cy.on('tap', function (event) {
    if (event.target === cy) { cy.elements().unselect(); showNothing(); }
  });
  document.getElementById('tab-selection').addEventListener('click', function () { selectTab('selection'); });
  document.getElementById('tab-findings').addEventListener('click', function () { selectTab('findings'); });
  window.addEventListener('hashchange', function () {
    var before = document.getElementById('layout').value;
    layoutFromHash();
    var regrouped = neighbourhoodFromHash();
    hidePaneHintForNeighbourhood();
    if (regrouped || document.getElementById('layout').value !== before) { runLayoutThenSelect(); } else { selectFromHash(); }
  });
  cy.on('zoom', queueMarks);
  cy.on('pan zoom resize position', queueMarkLabels);
  var hint = document.getElementById('hint');
  if (hint && !hint.hidden) {
    document.getElementById('hint-findings').addEventListener('click', function () {
      var box = document.getElementById('findings-only');
      box.checked = true;
      state.findingsOnly = true;
      applyAll();
      runLayout();
      hint.hidden = true;
    });
    document.getElementById('hint-close').addEventListener('click', function () { hint.hidden = true; });
  }

  applyAll();
  selectTab('selection');
  layoutFromHash();
  neighbourhoodFromHash();
  hidePaneHintForNeighbourhood();
  runLayoutThenSelect();

  function runLayoutThenSelect() {
    runLayout();
    window.setTimeout(function () {
      selectFromHash();
      if (document.body.getAttribute('data-ready') !== 'error') {
        document.body.setAttribute('data-ready', 'true');
      }
    }, 60);
  }
}());
