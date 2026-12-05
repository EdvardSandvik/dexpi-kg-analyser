/* drawing.html: pan, zoom and the highlight read from #node=<identifier> (architecture decision
 * record 0012, decisions 8 and 9). Written for a Content-Security-Policy that allows this script
 * by its hash: no eval, no new Function, no event handler attributes; every text is written
 * through textContent. */
(function () {
  'use strict';
  var data = JSON.parse(document.getElementById('drawing-data').textContent);
  var svg = document.querySelector('#stage svg.dexpi-drawing');
  var box = document.getElementById('focus-box');
  var sheet = { x: 0, y: 0, w: parseFloat(data.meta.sheet[0]), h: parseFloat(data.meta.sheet[1]) };
  var view = { x: sheet.x, y: sheet.y, w: sheet.w, h: sheet.h };
  var MARGIN = 0.15;   // margin around the highlighted boxes, as a share of their larger side
  var MIN_VIEW = 0.02; // the smallest view, as a share of the larger side of the sheet
  var BOX_PAD = 0.006; // space between the element and its box, same share
  var HALO_LIMIT = 400; // copies of drawn entries for the outline of the element in focus, at most
  var halo = document.getElementById('focus-halo');
  var nearHalo = document.getElementById('near-halo');
  var pathHalo = document.getElementById('path-halo');
  // the piping route finder: search and list are shared with graph.html (routes.js)
  var routes = dexpiRoutes.fromPage();
  var routeMarks = document.getElementById('route-marks');
  var route = { from: null, to: null };
  var ROUTE_COLOURS = { from: '#009E73', to: '#CC79A7' };
  var ROUTE_WORDS = { from: 'start', to: 'end' };
  var crossH = document.getElementById('cross-h');
  var crossV = document.getElementById('cross-v');
  // false while the whole sheet is shown (on load, after "Reset view"): the first element in focus
  // is then framed with its neighbours; afterwards the view keeps its zoom and only pans
  var framed = false;

  var nodeIndex = {};
  data.nodes.forEach(function (iri, i) { nodeIndex[iri] = i; });
  // each finding remembers the identifier it is attached to, for its links to the other views
  Object.keys(data.findings).forEach(function (iri) {
    data.findings[iri].forEach(function (finding) { finding.node = iri; });
  });
  var nodeOfId = {};
  data.ids.forEach(function (id, i) { if (id && !(id in nodeOfId)) { nodeOfId[id] = i; } });

  // the drawn entries by the identifier they belong to (data-owner and data-annotation)
  var drawn = {};
  // the entries that are the geometry of the identifier itself: owned by it, outside
  // its labels and outside the annotation items nested in it (symbols, bubbles, arrows, which
  // have identifiers of their own), or the entries of the identifier when it is an annotation item
  var ownDrawn = {};
  function addTo(map, id, el) { (map[id] = map[id] || []).push(el); }
  Array.prototype.forEach.call(svg.querySelectorAll('[data-owner], [data-annotation]'), function (el) {
    var owner = el.getAttribute('data-owner'), annotation = el.getAttribute('data-annotation');
    if (owner) { addTo(drawn, owner, el); }
    if (annotation && annotation !== owner) { addTo(drawn, annotation, el); }
    if (annotation) { addTo(ownDrawn, annotation, el); }
    else if (owner && !el.classList.contains('label')) { addTo(ownDrawn, owner, el); }
  });

  // ---------------------------------------------------------------------------- pan and zoom
  // The view changes at most once per animation frame: a trackpad sends several wheel
  // and pointer events per frame, and each change of viewBox followed by a read of the screen
  // matrix made the browser lay out the whole sheet again, once per event. The wheel steps and
  // drags of one frame are queued and applied in order at the next frame, from one read of the
  // drawing's place on the screen, so the final view is the same as when each event was applied
  // at once. Anything else that sets the view (fitTo) first applies what is queued.
  var pending = [];
  var frameAsked = false;

  function setViewBox() {
    svg.setAttribute('viewBox', [view.x, view.y, view.w, view.h].join(' '));
  }

  // the screen place of the drawing for the view (the viewBox is fitted, centred, into the
  // element: preserveAspectRatio xMidYMid meet); null when the element has no size
  function screenPlace(rect) {
    if (!(rect.width > 0 && rect.height > 0)) { return null; }
    var scale = Math.min(rect.width / view.w, rect.height / view.h);
    return { scale: scale, left: rect.left + (rect.width - view.w * scale) / 2,
      top: rect.top + (rect.height - view.h * scale) / 2 };
  }

  function toDrawing(rect, clientX, clientY) {
    var place = screenPlace(rect);
    if (!place) { return { x: view.x + view.w / 2, y: view.y + view.h / 2 }; }
    return { x: view.x + (clientX - place.left) / place.scale, y: view.y + (clientY - place.top) / place.scale };
  }

  function zoomAround(point, factor) {
    var smallest = Math.max(sheet.w, sheet.h) * MIN_VIEW;
    var largest = Math.max(sheet.w, sheet.h) * 20;
    var size = Math.max(view.w, view.h) * factor;
    if (size < smallest) { factor = smallest / Math.max(view.w, view.h); }
    if (size > largest) { factor = largest / Math.max(view.w, view.h); }
    view.x = point.x - (point.x - view.x) * factor;
    view.y = point.y - (point.y - view.y) * factor;
    view.w *= factor; view.h *= factor;
  }

  // apply the queued wheel steps and drags, in the order they came; true when there were any
  function applyPending() {
    if (!pending.length) { return false; }
    var rect = svg.getBoundingClientRect();
    pending.forEach(function (change) {
      if (change.zoom) {
        zoomAround(toDrawing(rect, change.x, change.y), change.factor);
      } else {
        var place = screenPlace(rect), scale = place ? place.scale : 1;
        view.x -= change.dx / scale; view.y -= change.dy / scale;
      }
    });
    pending = [];
    return true;
  }

  function onFrame() {
    frameAsked = false;
    if (applyPending()) { setViewBox(); }
  }

  function queue(change) {
    var last = pending[pending.length - 1];
    if (!change.zoom && last && !last.zoom) { last.dx += change.dx; last.dy += change.dy; }
    else { pending.push(change); }
    if (!frameAsked) { frameAsked = true; window.requestAnimationFrame(onFrame); }
  }

  function fitTo(x, y, w, h) {
    applyPending();
    view = { x: x, y: y, w: w, h: h };
    setViewBox();
  }

  function reset() { framed = false; fitTo(sheet.x, sheet.y, sheet.w, sheet.h); }

  svg.addEventListener('wheel', function (event) {
    event.preventDefault();
    var step = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
    queue({ zoom: true, x: event.clientX, y: event.clientY, factor: Math.exp(Math.max(-1, Math.min(1, step * 0.002))) });
  }, { passive: false });

  var drag = null;
  svg.addEventListener('pointerdown', function (event) {
    if (event.button !== 0) { return; }
    drag = { x: event.clientX, y: event.clientY, moved: false, id: event.pointerId };
  });
  svg.addEventListener('pointermove', function (event) {
    if (!drag || event.pointerId !== drag.id) { return; }
    var dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 4) { return; }
    if (!drag.moved) { drag.moved = true; svg.setPointerCapture(drag.id); svg.classList.add('dragging'); }
    drag.x = event.clientX; drag.y = event.clientY;
    queue({ zoom: false, dx: dx, dy: dy });
  });
  function endDrag(event) {
    if (!drag || event.pointerId !== drag.id) { return; }
    var wasClick = !drag.moved;
    drag = null;
    svg.classList.remove('dragging');
    if (wasClick && event.type === 'pointerup') { pick(event); }
  }
  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);

  // ------------------------------------------------------------------------------- highlight
  function clearHighlight() {
    Array.prototype.forEach.call(svg.querySelectorAll('.focus, .near'), function (el) {
      el.classList.remove('focus'); el.classList.remove('near');
    });
    box.setAttribute('visibility', 'hidden');
    box.classList.remove('pulse');
    while (halo.firstChild) { halo.removeChild(halo.firstChild); }
    while (nearHalo.firstChild) { nearHalo.removeChild(nearHalo.firstChild); }
    [crossH, crossV].forEach(function (line) {
      line.classList.remove('shown');
      line.setAttribute('visibility', 'hidden');
    });
  }

  // The wide outline (the rest of the sheet is not faded, what is highlighted is bold):
  // copies of the element's own drawn entries, without their identifiers, in a group of the
  // overlay above the drawing (so a click still reaches the drawing below). Text is not copied:
  // it stays readable and is made bold by the stylesheet.
  function outline(list, group) {
    list.slice(0, HALO_LIMIT).forEach(function (node) {
      if (node.localName === 'text') { return; }
      var copy = node.cloneNode(true);
      Array.prototype.slice.call(copy.querySelectorAll('text')).forEach(function (part) { part.parentNode.removeChild(part); });
      [copy].concat(Array.prototype.slice.call(copy.querySelectorAll('*'))).forEach(function (part) {
        ['data-owner', 'data-annotation', 'id', 'class'].forEach(function (name) { part.removeAttribute(name); });
      });
      group.appendChild(copy);
    });
  }

  // A short pulse of the box and two fading lines through it to the sheet edges; the animations
  // start again on every change of the element in focus.
  function markFocus(b) {
    var cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
    crossH.setAttribute('x1', sheet.x); crossH.setAttribute('x2', sheet.x + sheet.w);
    crossH.setAttribute('y1', cy); crossH.setAttribute('y2', cy);
    crossV.setAttribute('y1', sheet.y); crossV.setAttribute('y2', sheet.y + sheet.h);
    crossV.setAttribute('x1', cx); crossV.setAttribute('x2', cx);
    [box, crossH, crossV].forEach(function (node) { node.getBoundingClientRect(); });
    box.classList.add('pulse');
    [crossH, crossV].forEach(function (line) {
      line.setAttribute('visibility', 'visible');
      line.classList.add('shown');
    });
  }

  // Bring the element into view. The first time (whole sheet shown) it is framed with its
  // neighbours; afterwards the view keeps its zoom and pans so that the element is in the centre,
  // and zooms out only when the element does not fit in the view.
  function bringIntoView(focusBox, union) {
    var fw = focusBox[2] - focusBox[0], fh = focusBox[3] - focusBox[1];
    if (framed && fw <= view.w * 0.9 && fh <= view.h * 0.9) {
      fitTo((focusBox[0] + focusBox[2]) / 2 - view.w / 2, (focusBox[1] + focusBox[3]) / 2 - view.h / 2, view.w, view.h);
      return;
    }
    var target = framed ? focusBox : union;
    var w = target[2] - target[0], h = target[3] - target[1];
    var margin = Math.max(w, h) * MARGIN + Math.max(sheet.w, sheet.h) * 0.01;
    fitTo(target[0] - margin, target[1] - margin, w + 2 * margin, h + 2 * margin);
    framed = true;
  }

  function neighbours(start) {
    var seen = {}, frontier = start.slice(), found = [];
    start.forEach(function (i) { seen[i] = true; });
    for (var step = 0; step < 2; step += 1) {
      var next = [];
      frontier.forEach(function (i) {
        data.adjacency[i].forEach(function (j) {
          if (!seen[j]) { seen[j] = true; next.push(j); found.push(j); }
        });
      });
      frontier = next;
    }
    return found;
  }

  function entries(element) {
    var list = [];
    element.draw.forEach(function (id) { (drawn[id] || []).forEach(function (el) { list.push(el); }); });
    return list;
  }

  // The drawing that belongs to a node itself, for the neighbours, a path and a route:
  // an element drawn at its own place, at the place of its label or of its parts. An element shown
  // at the place of its parent or of associated items is not drawn here: that drawing belongs to
  // other nodes, and highlighting it would mark things that are not on the route. A pipe has no
  // Proteus ID of its own; its centre line is drawn by the segment that holds it (data.pipes).
  var pipeSegment = {};
  (data.pipes || []).forEach(function (pair) { pipeSegment[pair[0]] = pair[1]; });
  var OWN_PLACE = { own: true, label: true, children: true };
  function nodeEntries(i) {
    var id = data.ids[i];
    if (id) {
      var element = data.elements[id];
      if (!element || !OWN_PLACE[element.how]) { return []; }
      if (element.how === 'label') { return entries(element); }
      var list = [];
      element.draw.forEach(function (part) { (ownDrawn[part] || []).forEach(function (el) { list.push(el); }); });
      return list;
    }
    return has(pipeSegment, i) ? (ownDrawn[pipeSegment[i]] || []) : [];
  }
  function has(object, key) { return Object.prototype.hasOwnProperty.call(object, key); }

  function severityOf(findings) {
    for (var i = 0; i < data.severities.length; i += 1) {
      for (var j = 0; j < findings.length; j += 1) {
        if (findings[j].severity === data.severities[i]) { return data.severities[i]; }
      }
    }
    return '';
  }

  function el(tag, text, className) {
    var node = document.createElement(tag);
    if (text) { node.textContent = text; }
    if (className) { node.className = className; }
    return node;
  }

  function showFindings(findings, colour) {
    var list = document.getElementById('findings');
    list.textContent = '';
    var none = document.getElementById('findings-none');
    none.hidden = findings.length > 0;
    none.textContent = 'This element has no findings.';
    findings.forEach(function (finding) {
      var item = el('li');
      var badge = el('span', finding.severity || '', 'sev');
      badge.style.background = data.severityColours[finding.severity] || colour;
      item.appendChild(badge);
      item.appendChild(document.createTextNode(' ' + (finding.ruleId || '') + ' ' + (finding.title || '')));
      if (finding.message) { item.appendChild(el('div', finding.message, 'muted')); }
      // the same finding in the other views
      var links = el('div', '', 'nav');
      dexpiNavigation.fill(links, data.meta.pages, finding.node, finding.findingId, 'drawing');
      if (links.firstChild) { item.appendChild(links); }
      list.appendChild(item);
    });
  }

  // ------------------------------------------------------------------ what the element is
  // data.details: one description per node (a list beside data.nodes), or, in a page without
  // graphics, an object keyed by node identifier that also carries the Proteus ID.
  function own(object, key) {
    return Object.prototype.hasOwnProperty.call(object, key) ? object[key] : [];
  }

  function target(iri, index) {
    var detail = null, id = '';
    if (Array.isArray(data.details)) {
      detail = index >= 0 ? data.details[index] || null : null;
      id = index >= 0 ? data.ids[index] || '' : '';
    } else if (Object.prototype.hasOwnProperty.call(data.details, iri)) {
      detail = data.details[iri];
      id = detail.id || '';
    }
    return { iri: iri, id: id, detail: detail };
  }

  function titleOf(t) { return t.detail ? t.detail.title : (t.id || t.iri); }

  // one line for the header of view.html: owner chain, Proteus ID and line
  function summaryOf(t) {
    var parts = [], where = [];
    if (t.detail && t.detail.chain) { parts.push(t.detail.chain); }
    if (t.id) { where.push('ID ' + t.id); }
    if (t.detail && t.detail.line) { where.push('line ' + t.detail.line); }
    if (where.length) { parts.push(where.join(', ')); }
    return parts.join(' \u00b7 ');
  }

  function rowsTable(rows, className) {
    var table = el('table', '', className);
    rows.forEach(function (row) {
      var tr = el('tr');
      tr.appendChild(el('th', row[0]));
      tr.appendChild(el('td', row[1]));
      table.appendChild(tr);
    });
    return table;
  }

  function detailBlock(t, withTitle) {
    var block = el('div', '', 'element');
    var d = t.detail || {};
    if (withTitle) { block.appendChild(el('p', titleOf(t), 'element-title')); }
    if (d.chain) { block.appendChild(el('p', d.chain, 'chain')); }
    var rows = [];
    if (d.kgClass) { rows.push(['Knowledge graph class', d.kgClass]); }
    rows.push(['Proteus ID', t.id || 'none']);
    if (data.meta.file) { rows.push(['File', data.meta.file + (d.line ? ', line ' + d.line : '')]); }
    else if (d.line) { rows.push(['Line', String(d.line)]); }
    rows.push(['Node', t.iri]);
    block.appendChild(rowsTable(rows, 'facts'));
    if (t.iri) {
      // the same element in the other views; inside view.html the links replace the
      // side-by-side page, as the header links do
      var links = el('p', '', 'nav');
      dexpiNavigation.fill(links, data.meta.pages, t.iri, null, 'drawing');
      if (links.firstChild) { block.appendChild(links); }
    }
    if (t.iri && routes.available && routes.noteFor(t.iri)) {
      block.appendChild(el('p', routes.noteFor(t.iri), 'muted route-none'));
    }
    if (t.iri && routes.available && routes.canRoute(t.iri)) {
      var routeBox = el('p', '', 'route-buttons');
      [['from', 'Route starts here'], ['to', 'Route ends here']].forEach(function (pair) {
        var button = el('button', pair[1]);
        button.setAttribute('type', 'button');
        button.addEventListener('click', function () { setRouteEnd(pair[0], t.iri); });
        routeBox.appendChild(button);
      });
      block.appendChild(routeBox);
    }
    // the attributes start collapsed, so that the findings below stay in view in a narrow pane
    if (d.attributes && d.attributes.length) {
      var more = el('details', '', 'attributes');
      more.appendChild(el('summary', 'Attributes (' + (d.attributes.length + (d.more || 0)) + ')'));
      more.appendChild(rowsTable(d.attributes.map(function (row) {
        return [String(data.attributeNames[row[0]]), row[1]];
      }), 'attributes'));
      if (d.more) { more.appendChild(el('p', d.more + ' more in the XML.', 'muted')); }
      block.appendChild(more);
    }
    return block;
  }

  // Inside view.html the page tells the side-by-side header what the element is.
  function announceFocus(iri, targets) {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({
        type: 'dexpi-kg-describe', node: iri,
        title: targets.map(titleOf).join(' and '),
        detail: targets.length === 1 ? summaryOf(targets[0]) : ''
      }, '*');
    }
  }

  function focusDetail(iri, targets, note, near) {
    document.getElementById('focus-none').hidden = true;
    document.getElementById('focus-detail').hidden = false;
    document.getElementById('focus-name').textContent = targets.map(titleOf).join(' and ');
    var list = document.getElementById('focus-elements');
    list.textContent = '';
    targets.forEach(function (t) { list.appendChild(detailBlock(t, targets.length > 1)); });
    document.getElementById('focus-note').textContent = note;
    document.getElementById('focus-neighbours').textContent = near;
    announceFocus(iri, targets);
  }

  // A file without drawing information: the page holds only the nodes with findings,
  // so it names the element, says there is nothing to draw and lists the element's findings.
  function describeWithoutDrawing(iri) {
    var findings = own(data.findings, iri).slice();
    own(data.edges, iri).forEach(function (i) {
      own(data.findings, data.nodes[i]).forEach(function (f) {
        if (findings.indexOf(f) < 0) { findings.push(f); }
      });
    });
    var colour = data.severityColours[severityOf(findings)] || data.noFindingColour;
    var ends = own(data.edges, iri).map(function (i) { return target(data.nodes[i], -1); });
    focusDetail(iri, ends.length ? ends : [target(iri, -1)], data.meta.problem
      ? 'The file could not be read, so the element cannot be shown on a drawing.'
      : 'This file contains no drawing information, so the element cannot be shown on a drawing.', '');
    showFindings(findings, colour);
    nodeLinks(iri);
  }

  // the header links to the other views carry the element in focus (none: the pages alone)
  function nodeLinks(iri) {
    dexpiNavigation.fill(document.getElementById('links'), data.meta.pages, iri || null, null, 'drawing');
  }

  function highlight(iri) {
    clearHighlight();
    if (!data.meta.hasGraphics) { describeWithoutDrawing(iri); return; }
    var targets = [];
    if (iri in data.edges) { targets = data.edges[iri].slice(); }
    else if (iri in nodeIndex) { targets = [nodeIndex[iri]]; }
    if (!targets.length) {
      focusDetail(iri, [target(iri, -1)], 'This identifier is not a node of the knowledge graph of this file.', '');
      showFindings([], data.noFindingColour);
      reset();
      return;
    }
    var findings = (data.findings[iri] || []).slice();
    targets.forEach(function (i) {
      (data.findings[data.nodes[i]] || []).forEach(function (f) {
        if (findings.indexOf(f) < 0) { findings.push(f); }
      });
    });
    var colour = data.severityColours[severityOf(findings)] || data.noFindingColour;
    document.documentElement.style.setProperty('--focus', colour);

    var union = null, notes = [], shown = [], missing = [];
    function grow(element) {
      var b = element.box.map(parseFloat);
      union = union ? [Math.min(union[0], b[0]), Math.min(union[1], b[1]),
        Math.max(union[2], b[0] + b[2]), Math.max(union[3], b[1] + b[3])] : [b[0], b[1], b[0] + b[2], b[1] + b[3]];
    }
    var focusBox = null;
    targets.forEach(function (i) {
      var id = data.ids[i];
      var element = id ? data.elements[id] : null;
      shown.push(target(data.nodes[i], i));
      if (!element) { missing.push(titleOf(shown[shown.length - 1])); return; }
      var own = entries(element);
      own.forEach(function (node) { node.classList.add('focus'); });
      outline(own, halo);
      if (element.note) { notes.push(element.note); }
      grow(element);
      focusBox = union.slice();
    });
    var nearCount = 0;
    neighbours(targets).forEach(function (j) {
      var id = data.ids[j];
      var element = id ? data.elements[id] : null;
      var list = nodeEntries(j).filter(function (node) {
        return !node.classList.contains('focus') && !node.classList.contains('near');
      });
      if (!list.length) { return; }
      list.forEach(function (node) { node.classList.add('near'); });
      outline(list, nearHalo);
      nearCount += 1;
      if (element) { grow(element); }
    });
    if (missing.length) {
      notes.push('Cannot be located on this drawing: ' + missing.join(', ') + '. The whole sheet is shown.');
    }
    focusDetail(iri, shown, notes.join(' '),
      nearCount + ' neighbour(s) within two steps in the knowledge graph have a sky blue halo.');
    showFindings(findings, colour);
    nodeLinks(iri);
    if (!focusBox) { reset(); return; }
    var pad = Math.max(sheet.w, sheet.h) * BOX_PAD; // so that the box does not cover the element
    box.setAttribute('x', focusBox[0] - pad); box.setAttribute('y', focusBox[1] - pad);
    box.setAttribute('width', focusBox[2] - focusBox[0] + 2 * pad);
    box.setAttribute('height', focusBox[3] - focusBox[1] + 2 * pad);
    box.setAttribute('visibility', 'visible');
    markFocus(focusBox);
    bringIntoView(focusBox, union);
  }

  // Inside the side-by-side page (view.html) a selection is sent to that page, which updates the
  // graph beside it. The message holds only the identifier; the target origin is "*" because a
  // page opened from the file system has no origin to name. view.html checks the sending frame.
  function announce(iri) {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'dexpi-kg-select', node: iri }, '*');
    }
  }

  // ------------------------------------------------------------- tolerant pick: geometry
  // A click selects the element the user most likely means, not only an element whose
  // drawn line is exactly under the pointer: most symbols are unfilled outlines and lines are often
  // one pixel wide. The drawn geometry is kept once, in drawing units, as point lists (a circle as
  // a polygon of 24 points, a text as its box), in a grid of square cells for speed. An element
  // qualifies when it is under the pointer, when its drawing is within PICK_RADIUS screen pixels,
  // or when the point lies inside one of its areas (a symbol, or a closed shape such as a bubble or
  // a text). The order, from strong to weak:
  //   1. under the pointer, or touched (within the radius) inside one of its own areas:
  //      the smallest element wins (a valve over the segment that holds it, a nozzle over its
  //      equipment item);
  //   2. within the radius: the nearest wins, then the smallest;
  //   3. the point inside one of its areas: the smallest wins.
  // An element's size is the larger side of the box of all its drawn geometry; equal candidates
  // are ordered by identifier, so the same click on the same page always gives the same element.
  var PICK_RADIUS = 8; // screen pixels, the same at every zoom level
  var AREA_PAD = 2;    // screen pixels added around an area for step 1

  function addToGrid(grid, box, k) {
    var c = grid.cell;
    for (var cx = Math.floor(box[0] / c); cx <= Math.floor(box[2] / c); cx += 1) {
      for (var cy = Math.floor(box[1] / c); cy <= Math.floor(box[3] / c); cy += 1) {
        var key = cx + ',' + cy;
        (grid.cells[key] = grid.cells[key] || []).push(k);
      }
    }
  }

  // each item index whose cells meet the square around (x, y), once
  function visitGrid(grid, x, y, reach, visit) {
    var c = grid.cell, seen = {};
    for (var cx = Math.floor((x - reach) / c); cx <= Math.floor((x + reach) / c); cx += 1) {
      for (var cy = Math.floor((y - reach) / c); cy <= Math.floor((y + reach) / c); cy += 1) {
        (grid.cells[cx + ',' + cy] || []).forEach(function (k) {
          if (!seen[k]) { seen[k] = true; visit(k); }
        });
      }
    }
  }

  // shapes: {id, pts: [x0, y0, x1, y1, ...], closed, solid, half (half the stroke width),
  // box: [minX, minY, maxX, maxY]}, all in drawing units;
  // areas: {id, box}; cell: the side of a grid cell in drawing units
  function makePickIndex(shapes, areas, cell) {
    var index = { shapes: shapes, areas: areas, size: {}, byId: {},
      shapeGrid: { cell: cell, cells: {} }, areaGrid: { cell: cell, cells: {} } };
    var whole = {};
    shapes.forEach(function (shape, k) {
      var b = shape.box, u = whole[shape.id];
      whole[shape.id] = u ? [Math.min(u[0], b[0]), Math.min(u[1], b[1]), Math.max(u[2], b[2]), Math.max(u[3], b[3])] : b.slice();
      (index.byId[shape.id] = index.byId[shape.id] || []).push(k);
      addToGrid(index.shapeGrid, b, k);
    });
    Object.keys(whole).forEach(function (id) {
      var u = whole[id];
      index.size[id] = Math.max(u[2] - u[0], u[3] - u[1]);
    });
    areas.forEach(function (area, k) { addToGrid(index.areaGrid, area.box, k); });
    return index;
  }

  function boxOf(pts) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    for (var i = 0; i + 1 < pts.length; i += 2) {
      b[0] = Math.min(b[0], pts[i]); b[1] = Math.min(b[1], pts[i + 1]);
      b[2] = Math.max(b[2], pts[i]); b[3] = Math.max(b[3], pts[i + 1]);
    }
    return b;
  }

  // the distance from (x, y) to the drawn edge of the shape's lines; 0 on a line or inside a
  // solid closed shape
  function shapeDistance(shape, x, y) {
    var p = shape.pts, n = p.length / 2, best = Infinity, inside = false;
    var half = shape.half || 0;
    if (n === 1) { return Math.max(0, Math.sqrt((x - p[0]) * (x - p[0]) + (y - p[1]) * (y - p[1])) - half); }
    var last = shape.closed ? n : n - 1;
    for (var i = 0; i < last; i += 1) {
      var j = (i + 1) % n;
      var ax = p[2 * i], ay = p[2 * i + 1], bx = p[2 * j], by = p[2 * j + 1];
      var dx = bx - ax, dy = by - ay, len = dx * dx + dy * dy;
      var t = len > 0 ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len)) : 0;
      var ex = ax + t * dx - x, ey = ay + t * dy - y;
      best = Math.min(best, Math.sqrt(ex * ex + ey * ey));
      if (shape.solid && shape.closed && (ay > y) !== (by > y) && x < ax + (y - ay) * dx / dy) { inside = !inside; }
    }
    return inside ? 0 : Math.max(0, best - half);
  }

  function within(box, x, y, pad) {
    return x >= box[0] - pad && x <= box[2] + pad && y >= box[1] - pad && y <= box[3] + pad;
  }

  // the identifier to select at (x, y), or '' (radius and pad in drawing units; exact: the
  // identifier of the drawn entry under the pointer, or '')
  function choosePick(index, x, y, radius, pad, exact) {
    var found = {}, ids = [];
    function about(id) {
      if (!has(found, id)) { found[id] = { d: Infinity, touch: false, inside: false }; ids.push(id); }
      return found[id];
    }
    visitGrid(index.shapeGrid, x, y, radius, function (k) {
      var shape = index.shapes[k];
      if (!within(shape.box, x, y, radius)) { return; }
      var d = shapeDistance(shape, x, y);
      if (d <= radius) { var f = about(shape.id); f.d = Math.min(f.d, d); }
    });
    visitGrid(index.areaGrid, x, y, pad, function (k) {
      var area = index.areas[k];
      if (within(area.box, x, y, pad)) { about(area.id).touch = true; }
      if (within(area.box, x, y, 0)) { about(area.id).inside = true; }
    });
    if (exact) { about(exact).d = 0; found[exact].exact = true; }
    function tier(f) {
      if (f.exact || (f.touch && f.d <= radius)) { return 1; }
      if (f.d <= radius) { return 2; }
      return f.inside ? 3 : 4;
    }
    function size(id) { return has(index.size, id) ? index.size[id] : Infinity; }
    var best = '', bestKey = null;
    ids.forEach(function (id) {
      var f = found[id], t = tier(f);
      if (t === 4) { return; }
      var key = [t, t === 2 ? f.d : 0, size(id)];
      var better = !bestKey;
      for (var i = 0; !better && i < 3; i += 1) {
        if (key[i] !== bestKey[i]) { better = key[i] < bestKey[i]; break; }
        if (i === 2) { better = id < best; }
      }
      if (better) { best = id; bestKey = key; }
    });
    return best;
  }

  // ------------------------------------------------------------- tolerant pick: the drawing
  var pickIndex = null;

  // the identifier a drawn node belongs to: the nearest node with data-owner or data-annotation
  // that names a node of the knowledge graph (the owner first), or ''
  function idOf(node) {
    while (node && node !== svg && node.getAttribute) {
      var owner = node.getAttribute('data-owner'), annotation = node.getAttribute('data-annotation');
      if (owner && has(nodeOfId, owner)) { return owner; }
      if (annotation && has(nodeOfId, annotation)) { return annotation; }
      node = node.parentNode;
    }
    return '';
  }

  // The points along a path in its own units, for the absolute commands M, L, A and Z that the
  // page's renderer writes (an arc as 16 points, from the centre parametrisation of the SVG 1.1
  // specification, appendix F.6.5); null for any other command.
  function arcPoints(out, x1, y1, rx, ry, angle, large, sweep, x2, y2) {
    var phi = angle * Math.PI / 180, cos = Math.cos(phi), sin = Math.sin(phi);
    var dx = (x1 - x2) / 2, dy = (y1 - y2) / 2;
    var px = cos * dx + sin * dy, py = -sin * dx + cos * dy;
    rx = Math.abs(rx); ry = Math.abs(ry);
    if (!rx || !ry) { out.push(x2, y2); return; }
    var grow = px * px / (rx * rx) + py * py / (ry * ry);
    if (grow > 1) { rx *= Math.sqrt(grow); ry *= Math.sqrt(grow); }
    var top = rx * rx * ry * ry - rx * rx * py * py - ry * ry * px * px;
    var k = Math.sqrt(Math.max(0, top / (rx * rx * py * py + ry * ry * px * px))) * (large === sweep ? -1 : 1);
    var cxp = k * rx * py / ry, cyp = -k * ry * px / rx;
    var cx = cos * cxp - sin * cyp + (x1 + x2) / 2, cy = sin * cxp + cos * cyp + (y1 + y2) / 2;
    function at(ux, uy) { return Math.atan2(uy, ux); }
    var start = at((px - cxp) / rx, (py - cyp) / ry), turn = at((-px - cxp) / rx, (-py - cyp) / ry) - start;
    if (sweep && turn < 0) { turn += 2 * Math.PI; }
    if (!sweep && turn > 0) { turn -= 2 * Math.PI; }
    for (var i = 1; i <= 16; i += 1) {
      var a = start + turn * i / 16, ex = rx * Math.cos(a), ey = ry * Math.sin(a);
      out.push(cos * ex - sin * ey + cx, sin * ex + cos * ey + cy);
    }
  }

  function pathPoints(d) {
    var parts = d.match(/[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g) || [], out = [], k = 0, command = '';
    function num() { return parseFloat(parts[k++]); }
    while (k < parts.length) {
      if (/[A-Za-z]/.test(parts[k])) { command = parts[k++]; }
      if (command === 'Z' || command === 'z') {
        if (k < parts.length && !/[A-Za-z]/.test(parts[k])) { return null; }
        continue;
      }
      if (command === 'M' || command === 'L') { out.push(num(), num()); if (command === 'M') { command = 'L'; } }
      else if (command === 'A') {
        if (out.length < 2) { return null; }
        var rx = num(), ry = num(), angle = num(), large = num(), sweep = num(), x = num(), y = num();
        arcPoints(out, out[out.length - 2], out[out.length - 1], rx, ry, angle, large, sweep, x, y);
      } else { return null; }
    }
    for (var i = 0; i < out.length; i += 1) { if (!isFinite(out[i])) { return null; } }
    return out.length ? out : null;
  }

  // the points of one drawn shape in drawing units (m: from its own units to the drawing's)
  function shapeOf(node, m, id) {
    var name = node.localName, pts = [], closed = false, i;
    function add(x, y) { pts.push(m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f); }
    function len(a) { return a.baseVal.value; }
    if (name === 'polyline' || name === 'polygon') {
      for (i = 0; i < node.points.numberOfItems; i += 1) { add(node.points.getItem(i).x, node.points.getItem(i).y); }
      closed = name === 'polygon' || (pts.length > 4 && pts[0] === pts[pts.length - 2] && pts[1] === pts[pts.length - 1]);
    } else if (name === 'line') {
      add(len(node.x1), len(node.y1)); add(len(node.x2), len(node.y2));
    } else if (name === 'circle' || name === 'ellipse') {
      var rx = len(name === 'circle' ? node.r : node.rx), ry = len(name === 'circle' ? node.r : node.ry);
      for (i = 0; i < 24; i += 1) { add(len(node.cx) + rx * Math.cos(i * Math.PI / 12), len(node.cy) + ry * Math.sin(i * Math.PI / 12)); }
      closed = true;
    } else if (name === 'path') {
      var d = node.getAttribute('d') || '', local = pathPoints(d);
      if (!local) { // a command this page does not write itself: sampled by the browser (slower)
        var total = node.getTotalLength();
        local = [];
        for (i = 0; i <= 16; i += 1) { var at = node.getPointAtLength(total * i / 16); local.push(at.x, at.y); }
      }
      for (i = 0; i + 1 < local.length; i += 2) { add(local[i], local[i + 1]); }
      closed = /z\s*$/i.test(d);
    } else {
      var b = name === 'rect' ? { x: len(node.x), y: len(node.y), width: len(node.width), height: len(node.height) } : node.getBBox();
      add(b.x, b.y); add(b.x + b.width, b.y); add(b.x + b.width, b.y + b.height); add(b.x, b.y + b.height);
      closed = true;
    }
    if (!pts.length) { return null; }
    var fill = node.getAttribute('fill'), width = parseFloat(node.getAttribute('stroke-width')) || 0;
    var half = name === 'text' ? 0 : width / 2 * Math.sqrt(Math.abs(m.a * m.d - m.b * m.c));
    var box = boxOf(pts);
    return { id: id, pts: pts, closed: closed, solid: name === 'text' || (!!fill && fill !== 'none'), half: half,
      box: [box[0] - half, box[1] - half, box[2] + half, box[3] + half] };
  }

  // m composed with the transform of a node (null m: none so far); the transform list is read,
  // never changed
  function withTransform(m, node) {
    var list = node.transform && node.transform.baseVal;
    for (var i = 0; list && i < list.numberOfItems; i += 1) {
      var own = list.getItem(i).matrix;
      m = !m ? { a: own.a, b: own.b, c: own.c, d: own.d, e: own.e, f: own.f }
        : { a: m.a * own.a + m.c * own.b, b: m.b * own.a + m.d * own.b,
          c: m.a * own.c + m.c * own.d, d: m.b * own.c + m.d * own.d,
          e: m.a * own.e + m.c * own.f + m.e, f: m.b * own.e + m.d * own.f + m.f };
    }
    return m;
  }
  var IDENTITY = { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 };
  var SHAPES = { polyline: 1, polygon: 1, line: 1, path: 1, circle: 1, ellipse: 1, rect: 1, text: 1 };

  // built once, at the first click or hover, in one walk over the drawing: the transforms are
  // composed along the way (no layout read per shape)
  function currentPickIndex() {
    if (pickIndex) { return pickIndex; }
    var content = svg.querySelector('.content'), shapes = [], areas = [];
    if (!content) { return null; }
    // holder: the outermost drawn entry the node is in, {id, box} (its box grows with its shapes)
    function walk(node, m, holder) {
      for (var child = node.firstElementChild; child; child = child.nextElementSibling) {
        var cm = withTransform(m, child), own = holder;
        if (!holder && (child.hasAttribute('data-owner') || child.hasAttribute('data-annotation'))) {
          own = { id: idOf(child), box: null, leaf: SHAPES[child.localName] === 1 };
        }
        if (SHAPES[child.localName] === 1) {
          var id = own ? idOf(child) : '';
          var shape = id ? shapeOf(child, cm || IDENTITY, id) : null;
          if (!shape) { continue; }
          shapes.push(shape);
          if (shape.closed) { areas.push({ id: id, box: shape.box }); }
          var b = shape.box, g = own.box;
          own.box = g ? [Math.min(g[0], b[0]), Math.min(g[1], b[1]), Math.max(g[2], b[2]), Math.max(g[3], b[3])] : b.slice();
        } else {
          walk(child, cm, own);
        }
        // the inside of a symbol: the box of all the shapes of a drawn group
        if (own && own !== holder && !own.leaf && own.box && own.id) { areas.push({ id: own.id, box: own.box }); }
      }
    }
    walk(content, withTransform(null, content), null);
    pickIndex = makePickIndex(shapes, areas, Math.max(sheet.w, sheet.h) / 64 || 1);
    return pickIndex;
  }

  function pickShapes(id) {
    var index = currentPickIndex();
    return index && has(index.byId, id) ? index.byId[id].map(function (k) { return index.shapes[k]; }) : [];
  }

  // the identifier a click at this screen point selects, or '' (rect: the drawing's place on the
  // screen, read before anything is changed, so that the read does not force a layout)
  function pickAt(clientX, clientY, target, rect) {
    var exact = idOf(target), place = screenPlace(rect);
    var index = place ? currentPickIndex() : null;
    if (!index) { return exact; }
    var p = toDrawing(rect, clientX, clientY);
    return choosePick(index, p.x, p.y, PICK_RADIUS / place.scale, AREA_PAD / place.scale, exact);
  }

  // ------------------------------------------------------------------ hover preview
  // While the mouse moves over the drawing (not while dragging), the element a click would select
  // gets a light outline (the overlay group hover-halo, thinner and lighter than the neighbours'
  // halo), its name appears beside the pointer, and the cursor becomes a pointer. At
  // most one update per animation frame. Hidden when the pointer leaves the drawing, during a drag
  // and on the wheel. The preview changes nothing else: not the focus, the route, the halos, the
  // fragment, and it sends no message.
  var hoverHalo = document.getElementById('hover-halo');
  var hoverLabel = document.getElementById('hover-label');
  var hover = { on: false, asked: false, id: '', x: 0, y: 0, target: null };

  function clearHoverOutline() {
    while (hoverHalo.firstChild) { hoverHalo.removeChild(hoverHalo.firstChild); }
  }

  function hideHover() {
    hover.on = false;
    hover.id = '';
    clearHoverOutline();
    hoverLabel.hidden = true;
    svg.classList.remove('pickable');
  }

  function drawHoverOutline(id) {
    pickShapes(id).slice(0, HALO_LIMIT).forEach(function (shape) {
      var line = document.createElementNS(svg.namespaceURI, shape.closed ? 'polygon' : 'polyline');
      line.setAttribute('points', shape.pts.map(function (v) { return Math.round(v * 1000) / 1000; }).join(' '));
      hoverHalo.appendChild(line);
    });
  }

  function showHover() {
    hover.asked = false;
    if (!hover.on) { return; }
    var rect = svg.getBoundingClientRect();
    var id = pickAt(hover.x, hover.y, hover.target, rect);
    if (id !== hover.id) {
      clearHoverOutline();
      hover.id = id;
      if (id) {
        drawHoverOutline(id);
        hoverLabel.textContent = titleOf(target(data.nodes[nodeOfId[id]], nodeOfId[id]));
      }
    }
    if (!id) { hoverLabel.hidden = true; svg.classList.remove('pickable'); return; }
    svg.classList.add('pickable');
    // beside the pointer, on the side with more room, so that it stays inside the drawing
    var x = hover.x - rect.left, y = hover.y - rect.top;
    var right = x > rect.width / 2, below = y < rect.height / 2;
    hoverLabel.style.left = right ? '' : (x + 14) + 'px';
    hoverLabel.style.right = right ? (rect.width - x + 10) + 'px' : '';
    hoverLabel.style.top = below ? (y + 16) + 'px' : '';
    hoverLabel.style.bottom = below ? '' : (rect.height - y + 10) + 'px';
    hoverLabel.hidden = false;
  }

  svg.addEventListener('pointermove', function (event) {
    // no hover on touch and pen; none while dragging (the drag listener above runs first)
    if (event.pointerType !== 'mouse' || (drag && drag.moved)) { hideHover(); return; }
    hover.on = true;
    hover.x = event.clientX; hover.y = event.clientY; hover.target = event.target;
    if (!hover.asked) { hover.asked = true; window.requestAnimationFrame(showHover); }
  });
  svg.addEventListener('pointerleave', hideHover);
  svg.addEventListener('wheel', hideHover, { passive: true });

  // a click (or tap) selects the element it most likely means, through the address fragment
  function pick(event) {
    var id = pickAt(event.clientX, event.clientY, event.target, svg.getBoundingClientRect());
    if (!id) { return; }
    var iri = data.nodes[nodeOfId[id]];
    window.location.hash = 'node=' + encodeURIComponent(iri);
    announce(iri);
  }

  function hashNode() {
    var parts = window.location.hash.replace(/^#/, '').split('&');
    for (var i = 0; i < parts.length; i += 1) {
      var cut = parts[i].indexOf('=');
      if (cut > 0 && parts[i].slice(0, cut) === 'node') {
        try { return decodeURIComponent(parts[i].slice(cut + 1)); } catch (error) { return null; }
      }
    }
    return null;
  }

  function fromHash() {
    var iri = hashNode();
    if (iri) { highlight(iri); } else { clearAll(); }
  }

  function clearAll() {
    clearHighlight();
    document.getElementById('focus-none').hidden = false;
    document.getElementById('focus-detail').hidden = true;
    document.getElementById('findings').textContent = '';
    document.getElementById('findings-none').hidden = false;
    document.getElementById('findings-none').textContent = 'No element selected.';
    nodeLinks(null);
    reset();
  }

  // ------------------------------------------------------------- the path from the graph pane
  // Inside view.html the graph pane's path finder sends the nodes of the shortest path through the
  // side-by-side page. Their drawn entries get the class "onpath" (amber), the
  // rest of the sheet keeps its look (the highlight is bold), and the view fits
  // the drawn part of the path. An empty list clears it.
  var pathNodes = [], pathCount = 0;
  function showPath(list, text) {
    Array.prototype.forEach.call(svg.querySelectorAll('.onpath'), function (node) { node.classList.remove('onpath'); });
    while (pathHalo.firstChild) { pathHalo.removeChild(pathHalo.firstChild); }
    pathCount = 0;
    var info = document.getElementById('path-info');
    pathNodes = list;
    if (!list.length) {
      info.hidden = true;
      return;
    }
    var union = null, drawnCount = 0;
    list.forEach(function (iri) {
      var i = nodeIndex[iri];
      var id = i === undefined ? '' : data.ids[i];
      var element = id ? data.elements[id] : null;
      var own = i === undefined ? [] : nodeEntries(i);
      if (!own.length) { return; }
      drawnCount += 1;
      own.forEach(function (node) {
        var fresh = !node.classList.contains('onpath');
        node.classList.add('onpath');
        if (fresh && pathCount < HALO_LIMIT * 4) { pathCount += 1; outline([node], pathHalo); }
      });
      if (!element) { return; }
      var b = element.box.map(parseFloat);
      union = union ? [Math.min(union[0], b[0]), Math.min(union[1], b[1]),
        Math.max(union[2], b[0] + b[2]), Math.max(union[3], b[1] + b[3])] : [b[0], b[1], b[0] + b[2], b[1] + b[3]];
    });
    info.hidden = false;
    info.textContent = (text || 'Path from the graph') + ': ' + list.length + ' node(s), ' + drawnCount +
      ' of them drawn in amber' + (drawnCount < list.length ? '; the others have no place on this drawing.' : '.');
    if (union) {
      var w = union[2] - union[0], h = union[3] - union[1];
      var margin = Math.max(w, h) * MARGIN + Math.max(sheet.w, sheet.h) * 0.01;
      fitTo(union[0] - margin, union[1] - margin, w + 2 * margin, h + 2 * margin);
      framed = true;
    }
  }

  // ------------------------------------------------------------------------ piping route
  // "Route starts here" and "Route ends here" in the panel of any element on a piping connection
  // (equipment, nozzle, off page connector, any other piping item). Both ends set:
  // the route is drawn in amber like a path, the view fits it and the list is shown in the panel.
  // Inside view.html the two ends are sent to the side-by-side page, which passes them on to the
  // graph pane, and the graph pane's choice arrives the same way (quietly: it is not sent back).
  function routeName(iri) { return routes.endName(iri); }

  function announceRoute() {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'dexpi-kg-route', from: route.from || '', to: route.to || '' }, '*');
    }
  }

  function markRouteEnd(which, iri) {
    var i = nodeIndex[iri];
    var id = i === undefined ? '' : data.ids[i];
    var element = id ? data.elements[id] : null;
    if (!element) { return; }
    var b = element.box.map(parseFloat);
    var size = Math.max(view.w, view.h) * 0.018; // a label that reads at the current zoom
    var pad = size * 0.4;
    var ns = svg.namespaceURI;
    var outline = document.createElementNS(ns, 'rect');
    outline.setAttribute('x', b[0] - pad); outline.setAttribute('y', b[1] - pad);
    outline.setAttribute('width', b[2] + 2 * pad); outline.setAttribute('height', b[3] + 2 * pad);
    outline.setAttribute('fill', 'none'); outline.setAttribute('stroke', ROUTE_COLOURS[which]);
    outline.setAttribute('stroke-width', '4'); outline.setAttribute('vector-effect', 'non-scaling-stroke');
    routeMarks.appendChild(outline);
    var width = size * (ROUTE_WORDS[which].length * 0.62 + 1);
    var shift = which === 'to' && route.from === route.to ? size * 1.6 : 0;
    var back = document.createElementNS(ns, 'rect');
    back.setAttribute('x', b[0] - pad); back.setAttribute('y', b[1] - pad - size * 1.5 - shift);
    back.setAttribute('width', width); back.setAttribute('height', size * 1.4);
    back.setAttribute('fill', ROUTE_COLOURS[which]);
    routeMarks.appendChild(back);
    var word = document.createElementNS(ns, 'text');
    word.setAttribute('x', b[0] - pad + size * 0.5); word.setAttribute('y', b[1] - pad - size * 0.45 - shift);
    word.setAttribute('font-size', size); word.setAttribute('font-weight', '700'); word.setAttribute('fill', '#ffffff');
    word.setAttribute('stroke', 'none');
    word.textContent = ROUTE_WORDS[which];
    routeMarks.appendChild(word);
  }

  function showRoute() {
    while (routeMarks.firstChild) { routeMarks.removeChild(routeMarks.firstChild); }
    var panel = document.getElementById('route-panel');
    var ends = document.getElementById('route-ends');
    var result = document.getElementById('route-result');
    result.textContent = '';
    panel.hidden = !(route.from || route.to);
    if (!(route.from && route.to)) {
      showPath([]);
      ends.textContent = route.from ? 'Route start: ' + routeName(route.from) + '. Now select another element and press "Route ends here".'
        : route.to ? 'Route end: ' + routeName(route.to) + '. Now select another element and press "Route starts here".' : '';
    } else {
      ends.textContent = 'From ' + routeName(route.from) + ' to ' + routeName(route.to) + '.';
      var found = routes.find(route.from, route.to);
      routes.render(found, result, function (iri) {
        window.location.hash = 'node=' + encodeURIComponent(iri);
        announce(iri);
      });
      showPath(found.ok ? routes.iris(found) : [], 'Piping route');
    }
    if (route.from) { markRouteEnd('from', route.from); }
    if (route.to) { markRouteEnd('to', route.to); }
  }

  function setRouteEnd(which, iri, quiet) {
    route[which] = iri || null;
    showRoute();
    if (!quiet) { announceRoute(); }
  }

  function clearRoute(quiet) {
    route.from = null; route.to = null;
    showRoute();
    if (!quiet) { announceRoute(); }
  }

  document.getElementById('route-clear').addEventListener('click', function () { clearRoute(false); });

  window.addEventListener('message', function (event) {
    var message = event.data;
    if (event.source !== window.parent || window.parent === window || !message ||
        typeof message !== 'object') { return; }
    if (message.type === 'dexpi-kg-path' && Array.isArray(message.nodes)) {
      showPath(message.nodes.filter(function (n) { return typeof n === 'string' && n; }).slice(0, 5000));
    } else if (message.type === 'dexpi-kg-route' && routes.available) {
      var from = typeof message.from === 'string' && routes.canRoute(message.from) ? message.from : null;
      var to = typeof message.to === 'string' && routes.canRoute(message.to) ? message.to : null;
      if (from === route.from && to === route.to) { return; }
      route.from = from; route.to = to;
      showRoute();
    }
  });

  // ------------------------------------------------------------------ light sheet (file colours)
  // A file that declares a dark sheet gets a switch to a white sheet with its light colours
  // darkened (data.meta.lightColours, computed by page.py). The highlight colours come from CSS
  // and override these attributes, so they are the same in both modes. The choice is remembered
  // in this browser only, and the page works without that storage.
  var SHEET_KEY = 'dexpi-kg-drawing-sheet';
  var swaps = data.meta.lightColours || {};
  var sheetButton = document.getElementById('sheet-mode');
  var swapped = null; // [element, attribute, file colour, light colour] once the switch is used
  function setLightSheet(light) {
    if (!swapped) {
      swapped = [];
      Array.prototype.forEach.call(svg.querySelectorAll('.content [stroke], .content [fill]'), function (node) {
        ['stroke', 'fill'].forEach(function (name) {
          var value = node.getAttribute(name);
          if (value && Object.prototype.hasOwnProperty.call(swaps, value)) {
            swapped.push([node, name, value, swaps[value]]);
          }
        });
      });
      var sheetRect = svg.querySelector('rect.sheet');
      if (sheetRect) { swapped.push([sheetRect, 'fill', sheetRect.getAttribute('fill'), '#ffffff']); }
    }
    swapped.forEach(function (entry) { entry[0].setAttribute(entry[1], entry[light ? 3 : 2]); });
    darkStage(!light);
    sheetButton.textContent = light ? 'File colours' : 'Light sheet';
    sheetButton.setAttribute('aria-pressed', light ? 'true' : 'false');
    try { window.localStorage.setItem(SHEET_KEY, light ? 'light' : 'file'); } catch (e) { /* no storage */ }
  }
  // On a dark sheet the stage around and behind the sheet takes the sheet's colour, so
  // that a part not yet painted while zooming shows dark, not white.
  function darkStage(dark) {
    var sheetRect = svg.querySelector('rect.sheet');
    var colour = dark && sheetRect ? sheetRect.getAttribute('fill') || '' : '';
    document.getElementById('stage').style.backgroundColor = colour;
  }
  if (data.meta.darkSheet) {
    darkStage(true);
    sheetButton.hidden = false;
    sheetButton.addEventListener('click', function () {
      setLightSheet(sheetButton.getAttribute('aria-pressed') !== 'true');
    });
    var remembered = null;
    try { remembered = window.localStorage.getItem(SHEET_KEY); } catch (e) { /* no storage */ }
    if (remembered === 'light') { setLightSheet(true); }
  }

  document.getElementById('reset').addEventListener('click', reset);
  document.getElementById('clear').addEventListener('click', function () {
    if (window.location.hash) { window.location.hash = ''; } else { clearAll(); }
  });
  // In a pane of view.html (frame names "dexpi-kg-view-..."), the header links replace the
  // side-by-side page instead of opening inside the narrow pane: navigation.js sets the target.
  window.addEventListener('hashchange', fromHash);
  setViewBox();
  fromHash();
  document.body.setAttribute('data-ready', 'true');
}());
