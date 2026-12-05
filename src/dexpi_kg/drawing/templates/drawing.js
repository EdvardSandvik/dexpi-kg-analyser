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
  Array.prototype.forEach.call(svg.querySelectorAll('[data-owner], [data-annotation]'), function (el) {
    ['data-owner', 'data-annotation'].forEach(function (name) {
      var id = el.getAttribute(name);
      if (id) { (drawn[id] = drawn[id] || []).push(el); }
    });
  });

  // ---------------------------------------------------------------------------- pan and zoom
  function show() {
    svg.setAttribute('viewBox', [view.x, view.y, view.w, view.h].join(' '));
  }

  function toDrawing(clientX, clientY) {
    var matrix = svg.getScreenCTM();
    if (!matrix) { return { x: view.x + view.w / 2, y: view.y + view.h / 2 }; }
    var point = svg.createSVGPoint();
    point.x = clientX; point.y = clientY;
    return point.matrixTransform(matrix.inverse());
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
    show();
  }

  function fitTo(x, y, w, h) {
    view = { x: x, y: y, w: w, h: h };
    show();
  }

  function reset() { framed = false; fitTo(sheet.x, sheet.y, sheet.w, sheet.h); }

  svg.addEventListener('wheel', function (event) {
    event.preventDefault();
    var step = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
    zoomAround(toDrawing(event.clientX, event.clientY), Math.exp(Math.max(-1, Math.min(1, step * 0.002))));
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
    var matrix = svg.getScreenCTM();
    var scale = matrix ? matrix.a : 1;
    view.x -= dx / scale; view.y -= dy / scale;
    drag.x = event.clientX; drag.y = event.clientY;
    show();
  });
  function endDrag(event) {
    if (!drag || event.pointerId !== drag.id) { return; }
    var wasClick = !drag.moved;
    drag = null;
    svg.classList.remove('dragging');
    if (wasClick && event.type === 'pointerup') { pick(event.target); }
  }
  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);

  // ------------------------------------------------------------------------------- highlight
  function clearHighlight() {
    svg.classList.remove('dimmed');
    Array.prototype.forEach.call(svg.querySelectorAll('.focus, .near'), function (el) {
      el.classList.remove('focus'); el.classList.remove('near');
    });
    box.setAttribute('visibility', 'hidden');
    box.classList.remove('pulse');
    while (halo.firstChild) { halo.removeChild(halo.firstChild); }
    [crossH, crossV].forEach(function (line) {
      line.classList.remove('shown');
      line.setAttribute('visibility', 'hidden');
    });
  }

  // The wide outline: copies of the element's own drawn entries, without their identifiers, in
  // the overlay above the drawing (so a click still reaches the drawing below).
  function outline(list) {
    list.slice(0, HALO_LIMIT).forEach(function (node) {
      var copy = node.cloneNode(true);
      [copy].concat(Array.prototype.slice.call(copy.querySelectorAll('*'))).forEach(function (part) {
        ['data-owner', 'data-annotation', 'id', 'class'].forEach(function (name) { part.removeAttribute(name); });
      });
      halo.appendChild(copy);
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
      outline(own);
      if (element.note) { notes.push(element.note); }
      grow(element);
      focusBox = union.slice();
    });
    var nearCount = 0;
    neighbours(targets).forEach(function (j) {
      var id = data.ids[j];
      var element = id ? data.elements[id] : null;
      if (!element) { return; }
      var list = entries(element).filter(function (node) { return !node.classList.contains('focus'); });
      list.forEach(function (node) { node.classList.add('near'); });
      nearCount += 1;
      grow(element);
    });
    if (missing.length) {
      notes.push('Cannot be located on this drawing: ' + missing.join(', ') + '. The whole sheet is shown.');
    }
    focusDetail(iri, shown, notes.join(' '),
      nearCount + ' neighbour(s) within two steps in the knowledge graph are drawn in black.');
    showFindings(findings, colour);
    nodeLinks(iri);
    svg.classList.add('dimmed');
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

  // a click on a drawn entry selects the element it belongs to, through the address fragment
  function pick(target) {
    var node = target;
    while (node && node !== svg) {
      var id = node.getAttribute && (node.getAttribute('data-owner') || node.getAttribute('data-annotation'));
      if (id && id in nodeOfId) {
        var iri = data.nodes[nodeOfId[id]];
        window.location.hash = 'node=' + encodeURIComponent(iri);
        announce(iri);
        return;
      }
      node = node.parentNode;
    }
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
  // side-by-side page. Their drawn entries get the class "onpath" (amber), everything
  // else fades, and the view fits
  // the drawn part of the path. An empty list clears it.
  var pathNodes = [];
  function showPath(list) {
    Array.prototype.forEach.call(svg.querySelectorAll('.onpath'), function (node) { node.classList.remove('onpath'); });
    var info = document.getElementById('path-info');
    pathNodes = list;
    if (!list.length) {
      svg.classList.remove('pathing');
      info.hidden = true;
      return;
    }
    var union = null, drawnCount = 0;
    list.forEach(function (iri) {
      var i = nodeIndex[iri];
      var id = i === undefined ? '' : data.ids[i];
      var element = id ? data.elements[id] : null;
      if (!element) { return; }
      drawnCount += 1;
      entries(element).forEach(function (node) { node.classList.add('onpath'); });
      var b = element.box.map(parseFloat);
      union = union ? [Math.min(union[0], b[0]), Math.min(union[1], b[1]),
        Math.max(union[2], b[0] + b[2]), Math.max(union[3], b[1] + b[3])] : [b[0], b[1], b[0] + b[2], b[1] + b[3]];
    });
    svg.classList.add('pathing');
    info.hidden = false;
    info.textContent = 'Path from the graph: ' + list.length + ' node(s), ' + drawnCount +
      ' of them drawn in amber' + (drawnCount < list.length ? '; the others have no place on this drawing.' : '.');
    if (union) {
      var w = union[2] - union[0], h = union[3] - union[1];
      var margin = Math.max(w, h) * MARGIN + Math.max(sheet.w, sheet.h) * 0.01;
      fitTo(union[0] - margin, union[1] - margin, w + 2 * margin, h + 2 * margin);
      framed = true;
    }
  }

  window.addEventListener('message', function (event) {
    var message = event.data;
    if (event.source !== window.parent || window.parent === window || !message ||
        typeof message !== 'object' || message.type !== 'dexpi-kg-path' || !Array.isArray(message.nodes)) { return; }
    showPath(message.nodes.filter(function (n) { return typeof n === 'string' && n; }).slice(0, 5000));
  });

  document.getElementById('reset').addEventListener('click', reset);
  document.getElementById('clear').addEventListener('click', function () {
    if (window.location.hash) { window.location.hash = ''; } else { clearAll(); }
  });
  // In a pane of view.html (frame names "dexpi-kg-view-..."), the header links replace the
  // side-by-side page instead of opening inside the narrow pane: navigation.js sets the target.
  window.addEventListener('hashchange', fromHash);
  show();
  fromHash();
  document.body.setAttribute('data-ready', 'true');
}());
