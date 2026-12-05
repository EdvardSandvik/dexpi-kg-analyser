/* view.html: the drawing (left) and the knowledge graph (right) of one file, side by side
 * (architecture decision record 0012, decisions 8 and 9). The page's own fragment
 * #node=<identifier> names the element; the drawing frame opens at drawing.html#node=<identifier>
 * and the graph frame at graph.html#node=<identifier>&hops=<n>, which also shows the element's
 * neighbourhood. A selection inside either frame reaches this page as a message
 * {type: "dexpi-kg-select", node: <identifier>} from that frame's window (pages opened from the
 * file system have no common origin, so the frames cannot be read directly); this page then sets
 * its own fragment, and the fragment updates both frames. The drawing frame also sends
 * {type: "dexpi-kg-describe", node, title, detail} for the element it shows; the header
 * then names the element by its tag and class, owner chain, Proteus ID and line instead of its
 * identifier (kept as the tooltip). Written for a Content-Security-Policy
 * that allows this script by its hash: no eval, no new Function, no event handler attributes;
 * texts are written through textContent. */
(function () {
  'use strict';
  var data = JSON.parse(document.getElementById('view-data').textContent);
  var frames = {
    drawing: document.getElementById('drawing-frame'),
    graph: document.getElementById('graph-frame')
  };
  // what each frame shows (null: nothing yet); a frame that reported a selection already shows it
  var shown = { drawing: null, graph: null };
  // the address each frame was last sent to; the graph keeps its fragment when it reports a
  // selection, so a later move back to that same element needs a different spelling of it
  var sent = { drawing: null, graph: null };
  var current = '';

  function hashNode() {
    var parts = window.location.hash.replace(/^#/, '').split('&');
    for (var i = 0; i < parts.length; i += 1) {
      var cut = parts[i].indexOf('=');
      if (cut > 0 && parts[i].slice(0, cut) === 'node') {
        try { return decodeURIComponent(parts[i].slice(cut + 1)); } catch (error) { return ''; }
      }
    }
    return '';
  }

  function fragment(iri) { return iri ? '#node=' + encodeURIComponent(iri) : ''; }

  function address(name, iri) {
    if (name === 'graph') {
      if (!iri) { return data.graph; }
      var plain = data.graph + fragment(iri) + '&hops=' + data.hops;
      // the same fragment again would not fire hashchange in the frame; the reversed order does
      return plain === sent.graph ? data.graph + '#hops=' + data.hops + '&node=' + encodeURIComponent(iri) : plain;
    }
    return data.drawing + fragment(iri);
  }

  function update() {
    current = hashNode();
    ['drawing', 'graph'].forEach(function (name) {
      if (shown[name] === current) { return; }
      shown[name] = current;
      sent[name] = address(name, current);
      frames[name].setAttribute('src', sent[name]);
    });
    // the header offers the element in focus in every other view (navigation.js)
    dexpiNavigation.fill(document.getElementById('links'), data.pages || {}, current || null, null, 'view');
    xmlPanel.show(current);
    var label = document.getElementById('current');
    label.textContent = current ? 'Element: ' + current : 'Nothing selected';
    label.setAttribute('title', current);
  }

  // the drawing's description of the element in focus, if it is still the current one
  function describe(message) {
    if (typeof message.title !== 'string' || message.node !== current) { return; }
    var label = document.getElementById('current');
    var detail = typeof message.detail === 'string' && message.detail ? ' \u00b7 ' + message.detail : '';
    label.textContent = 'Element: ' + message.title + detail;
    label.setAttribute('title', current);
  }

  // The XML panel under the two panes: the lines of the element in focus. Only the
  // elements with findings have their lines in the page data; any other element shows its line
  // range and a link to the XML source page, which holds the whole file.
  var xmlPanel = (function () {
    var source = data.source;
    var root = document.getElementById('xml-panel');
    if (!source || !root) { return { show: function () {} }; }
    var prefix = source.nodes.prefix || '';
    var keys = source.nodes.keys || [];
    var flat = source.nodes.ranges || [];
    var indexOf = Object.create(null);
    keys.forEach(function (key, i) { indexOf[key] = i; });
    var runsOf = Object.create(null);
    source.excerpts.forEach(function (entry) { runsOf[entry[0]] = entry.slice(1); });
    var textOf = Object.create(null);
    source.lines[0].forEach(function (number, i) { textOf[number] = source.lines[1][i]; });
    var where = document.getElementById('xml-where');
    var note = document.getElementById('xml-note');
    var lines = document.getElementById('xml-lines');
    var open = document.getElementById('xml-open');
    var body = document.getElementById('xml-body');
    var toggle = document.getElementById('xml-toggle');

    toggle.addEventListener('click', function () {
      var collapsed = root.classList.toggle('collapsed');
      toggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      toggle.textContent = collapsed ? 'Show XML' : 'Hide XML';
    });

    function div(className, text) {
      var node = document.createElement('div');
      node.className = className;
      if (text !== undefined) { node.textContent = text; }
      return node;
    }

    function span(className, text) {
      var node = document.createElement('span');
      node.className = className;
      node.textContent = text;
      return node;
    }

    function linesText(first, last) {
      return first === last ? 'line ' + first : 'lines ' + first + ' to ' + last;
    }

    function rangeOf(iri) {
      if (!iri || iri.slice(0, prefix.length) !== prefix) { return null; }
      var i = indexOf[iri.slice(prefix.length)];
      return i === undefined ? null : { index: i, first: flat[2 * i], last: flat[2 * i + 1] };
    }

    function show(iri) {
      lines.replaceChildren();
      note.textContent = '';
      var range = rangeOf(iri);
      if (source.problem) { note.textContent = source.problem; }
      if (!iri) {
        where.textContent = 'No element selected';
        open.textContent = 'open the whole file';
        open.setAttribute('href', source.href);
        if (!source.problem) { note.textContent = 'Select an element in the drawing or the graph to see its XML lines here.'; }
        return;
      }
      open.setAttribute('href', source.href + fragment(iri));
      if (!range) {
        where.textContent = 'This element has no lines of its own in the file';
        open.textContent = 'open the whole file';
        return;
      }
      where.textContent = 'Element at ' + linesText(range.first, range.last);
      open.textContent = 'open the whole file at this line';
      var runs = runsOf[range.index];
      if (!runs) {
        note.textContent = 'The lines are shown here only for elements with findings. ';
        var link = document.createElement('a');
        link.textContent = 'Open ' + linesText(range.first, range.last) + ' in the XML view';
        link.setAttribute('href', source.href + fragment(iri));
        note.appendChild(link);
        note.appendChild(document.createTextNode('.'));
        return;
      }
      var first = null;
      for (var r = 0; r < runs.length; r += 2) {
        if (r > 0) {
          lines.appendChild(div('gap', 'Lines ' + (runs[r - 1] + 1) + ' to ' + (runs[r] - 1) +
            ' of the element are left out; the XML view shows them.'));
        }
        for (var n = runs[r]; n <= runs[r + 1]; n += 1) {
          var inside = n >= range.first && n <= range.last;
          var row = div(inside ? 'row in' : 'row');
          row.appendChild(span('num', String(n)));
          row.appendChild(span('code', textOf[n] === undefined ? '' : textOf[n]));
          lines.appendChild(row);
          if (inside && !first) { first = row; }
        }
      }
      if (first) { body.scrollTop = Math.max(0, first.offsetTop - body.offsetTop - 2 * first.offsetHeight); }
    }

    return { show: show };
  }());

  // The path found by the graph pane's path finder is passed on to the drawing, and
  // sent again when the drawing frame loads; only identifiers (strings) are passed.
  var path = [];
  function forwardPath(nodes) {
    path = nodes.filter(function (n) { return typeof n === 'string' && n; }).slice(0, 5000);
    var target = frames.drawing.contentWindow;
    if (target) { target.postMessage({ type: 'dexpi-kg-path', nodes: path }, '*'); }
  }
  frames.drawing.addEventListener('load', function () { if (path.length) { forwardPath(path); } });

  // The piping route: the two route ends a pane reports are passed on to the other
  // pane, and sent again when a frame loads, so that both panes show the same route. Only
  // identifiers (strings) are passed; the other pane checks that they are possible route ends.
  var routeEnds = { from: '', to: '' };
  function forwardRoute(from, ends) {
    routeEnds = {
      from: typeof ends.from === 'string' ? ends.from.slice(0, 2000) : '',
      to: typeof ends.to === 'string' ? ends.to.slice(0, 2000) : ''
    };
    ['drawing', 'graph'].forEach(function (name) {
      var target = frames[name].contentWindow;
      if (name !== from && target) { target.postMessage({ type: 'dexpi-kg-route', from: routeEnds.from, to: routeEnds.to }, '*'); }
    });
  }
  ['drawing', 'graph'].forEach(function (name) {
    frames[name].addEventListener('load', function () {
      var target = frames[name].contentWindow;
      if ((routeEnds.from || routeEnds.to) && target) {
        target.postMessage({ type: 'dexpi-kg-route', from: routeEnds.from, to: routeEnds.to }, '*');
      }
    });
  });

  window.addEventListener('message', function (event) {
    var from = null;
    ['drawing', 'graph'].forEach(function (name) {
      if (event.source && event.source === frames[name].contentWindow) { from = name; }
    });
    var message = event.data;
    if (from === 'drawing' && message && typeof message === 'object' &&
        message.type === 'dexpi-kg-describe' && typeof message.node === 'string') {
      describe(message);
      return;
    }
    if (from && message && typeof message === 'object' && message.type === 'dexpi-kg-route') {
      forwardRoute(from, message);
      return;
    }
    if (from === 'graph' && message && typeof message === 'object' &&
        message.type === 'dexpi-kg-path' && Array.isArray(message.nodes)) {
      forwardPath(message.nodes);
      return;
    }
    if (!from || !message || typeof message !== 'object' || message.type !== 'dexpi-kg-select' ||
        typeof message.node !== 'string' || !message.node) { return; }
    // The frame that reported the selection already shows it and is left alone: the drawing keeps
    // its zoom, and the graph keeps its arrangement and filter (no re-filter around every tap).
    // A selection from the drawing or a new fragment still moves the graph to the neighbourhood.
    shown[from] = message.node;
    if (message.node === current) { return; }
    window.location.hash = 'node=' + encodeURIComponent(message.node);
  });
  window.addEventListener('hashchange', update);
  update();
  document.body.setAttribute('data-ready', 'true');
}());
