/* The piping route finder shared by drawing.html and graph.html (dexpi_kg/viz/routes.py).
 * One search and one list for both pages, so a route set in one pane of view.html reads the same in
 * the other. The data is the "route-data" block of the page (nodes, links, segments, nozzles).
 *
 * Rules of the search: an end is any node of the route data: an equipment
 * item (the route starts or ends at any of its nozzles with a piping connection), a nozzle with a
 * piping connection, an off page connector or any other piping item. A route follows the
 * CONNECTED_TO links between piping items and may pass through an equipment item that is not an
 * end: in by one of its nozzles and out by another (a pass, two steps: into and out of the
 * equipment item, flow unknown). A nozzle of an equipment item that is not an end is entered only
 * to pass through its equipment item, or left only after passing through it. A route never passes
 * through an off page connector (a route covers one file; a connector may be an end). The route
 * follows the flow: the route with the fewest steps against the flow the file states is found
 * first, then the one with the fewest passes through equipment, then the one with the fewest
 * steps; among routes alike in all three the one with the lowest identifiers. So a route from an
 * equipment item leaves it by a nozzle the flow leaves it by, and a route that stays in the piping
 * is preferred when one exists. A step of unknown, dual or contradictory flow counts as along the
 * flow; a route against the flow is shown only when no route along it joins the two ends.
 * Every text is written with textContent; no eval, no event handler attributes. */
var dexpiRoutes = (function () {
  'use strict';

  var EVIDENCE_WORDS = {
    stated: 'stated by the file', fileOrder: 'taken from the file order',
    unknown: 'unknown', contradicted: 'not reliable'
  };
  var EVIDENCE_ORDER = ['stated', 'fileOrder', 'unknown', 'contradicted'];
  var FLOW_WORDS = ['flow unknown', 'with the flow', 'against the flow', 'both ways (dual flow)',
    'direction contradictory in the file'];
  var NO_ROUTE_NOTE = 'No route possible: this equipment item has no nozzle with a piping connection.';
  var NOT_ON_PIPING_NOTE = 'No route possible: this element is not on a piping connection in this file.';
  var CONTRADICTED_WARNING = 'This route uses a link the file does not support: a segment on it states an end that lies inside the segment, so the link between two of its items may not exist. Check the marked steps on the drawing.';
  var PIPE_NOTE = 'The place of the pipe pieces between components follows the order of the elements in the file; the order evidence of a segment is judged on its components only.';
  var FILE_NOTE = 'A route covers one file: it cannot continue on another drawing.';
  var ORDER_NOTE = 'The order evidence of a segment says how the order of its items is known: \u201cstated by the file\u201d when the segment\u2019s connection names both ends and at most one component lies between them; \u201ctaken from the file order\u201d when it follows the order of the elements in the file, which DEXPI 1.3 does not state explicitly (check it on the drawing); \u201cunknown\u201d when the file does not state where the segment starts or ends; \u201cnot reliable\u201d when a stated end of the segment lies inside it.';
  var ABOUT = 'About this route';
  // a pass through an equipment item outweighs any number of steps: fewest passes first
  var PASS = 1000000;
  // a step against the stated flow outweighs any number of passes and steps: flow first
  var AGAINST = 1000000000;
  var AGAINST_NOTE = 'No route along the flow joins the two ends, so this route takes the fewest steps against the flow the file states.';

  function create(data) {
    var model = { available: false, nodes: [], index: {}, links: [], segments: [], adj: [],
      owner: {}, nozzlesOf: {}, connectors: {} };
    if (!data || !Array.isArray(data.nodes) || !data.nodes.length) { return wrap(model); }
    var prefix = data.prefix || '';
    data.nodes.forEach(function (row, i) {
      var node = { iri: prefix + row[0], kind: row[1], cls: data.classes[row[2]] || '', tag: row[3] || '',
        own: row[4] || [] };
      model.nodes.push(node);
      model.index[node.iri] = i;
      model.adj.push([]);
    });
    model.links = data.links;
    model.segments = data.segments.map(function (s) {
      return { number: s[0], line: s[1], evidence: s[2] };
    });
    data.links.forEach(function (link, k) {
      model.adj[link[0]].push({ to: link[1], link: k });
      model.adj[link[1]].push({ to: link[0], link: k });
    });
    model.adj.forEach(function (list) {
      list.sort(function (x, y) {
        return x.to === y.to ? x.link - y.link : (model.nodes[x.to].iri < model.nodes[y.to].iri ? -1 : 1);
      });
    });
    data.nozzles.forEach(function (pair) {
      model.owner[pair[1]] = pair[0];
      (model.nozzlesOf[pair[0]] = model.nozzlesOf[pair[0]] || []).push(pair[1]);
    });
    (data.connectors || []).forEach(function (c) { model.connectors[c[0]] = { drawing: c[1], number: c[2], fromAttribute: c[3] === 1 }; });
    model.available = true;
    return wrap(model);
  }

  function wrap(model) {
    function name(i) {
      var node = model.nodes[i];
      return node.cls + (node.tag ? ' ' + node.tag : ' (untagged)');
    }
    // the name of a route end: a nozzle is told apart by its equipment item (many nozzles are
    // called "Nozzle N1"); every other name is as in name()
    function endName(i) {
      var node = model.nodes[i];
      return node.kind === 'n' && has(model.owner, i) ? name(i) + ' of ' + name(model.owner[i]) : name(i);
    }
    function indexOf(iri) { return Object.prototype.hasOwnProperty.call(model.index, iri) ? model.index[iri] : -1; }
    function isEquipment(iri) { var i = indexOf(iri); return i >= 0 && model.nodes[i].kind === 'e'; }
    // an element can be an end of a route when it is on a piping connection: an equipment item
    // only when one of its nozzles has one, any other node of the route data when it has a link
    function routable(i) {
      return model.nodes[i].kind === 'e' ? connectedNozzles(i).length > 0 : model.adj[i].length > 0;
    }
    function canRoute(iri) { var i = indexOf(iri); return i >= 0 && routable(i); }
    // the one line shown instead of the buttons on an element that cannot be an end ('' when none)
    function noteFor(iri) {
      if (canRoute(iri)) { return ''; }
      return isEquipment(iri) ? NO_ROUTE_NOTE : NOT_ON_PIPING_NOTE;
    }
    // the nodes where a route from or to this end begins: the piped nozzles of an equipment item,
    // else the node itself
    function endNodes(i) { return model.nodes[i].kind === 'e' ? connectedNozzles(i) : [i]; }
    function onEquipment(nozzle, equipment) { return has(model.owner, nozzle) && model.owner[nozzle] === equipment; }
    function flowFrom(link, from) {
      var code = model.links[link][3];
      return model.links[link][0] === from || code === 0 || code >= 3 ? code : (code === 1 ? 2 : 1);
    }
    function connectedNozzles(equipment) {
      return (model.nozzlesOf[equipment] || []).filter(function (n) { return model.adj[n].length > 0; });
    }
    function has(object, key) { return Object.prototype.hasOwnProperty.call(object, key); }

    // the off page connectors reachable from one end without passing through any equipment item
    function connectorsFrom(end) {
      var seen = {}, queue = [], found = [];
      endNodes(end).forEach(function (n) { seen[n] = true; queue.push(n); });
      for (var c = 0; c < queue.length; c += 1) {
        var x = queue[c];
        model.adj[x].forEach(function (edge) {
          var y = edge.to;
          if (seen[y]) { return; }
          var node = model.nodes[y];
          if (node.kind === 'o') {
            seen[y] = true;
            var info = model.connectors[y] || { drawing: '', number: '', fromAttribute: false };
            found.push({ node: y, drawing: info.drawing, number: info.number, fromAttribute: info.fromAttribute, segment: model.links[edge.link][2] });
            return;
          }
          if (node.kind === 'e' || (node.kind === 'n' && has(model.owner, y))) { return; }
          seen[y] = true; queue.push(y);
        });
      }
      return found.sort(function (a, b) { return model.nodes[a.node].iri < model.nodes[b.node].iri ? -1 : 1; });
    }

    function failure(from, to, reason, text, extra) {
      var result = { ok: false, reason: reason, text: text, from: from, to: to,
        connectors: [connectorsFrom(from), connectorsFrom(to)] };
      Object.keys(extra || {}).forEach(function (k) { result[k] = extra[k]; });
      return result;
    }

    function find(fromIri, toIri) {
      var from = indexOf(fromIri), to = indexOf(toIri);
      if (from < 0 || to < 0 || !(model.nodes[from].kind === 'e' || model.adj[from].length) ||
          !(model.nodes[to].kind === 'e' || model.adj[to].length)) {
        return { ok: false, reason: 'notEnd', text: 'A route runs between two elements on a piping connection.', connectors: [[], []] };
      }
      if (from === to) {
        return { ok: false, reason: 'sameEnd', from: from, to: to, connectors: [[], []],
          text: 'The start and the end are the same element.' };
      }
      if (onEquipment(from, to) || onEquipment(to, from)) {
        var inner = onEquipment(from, to) ? from : to, outer = inner === from ? to : from;
        return { ok: false, reason: 'onEnd', from: from, to: to, connectors: [[], []],
          text: 'No route: ' + name(inner) + ' is a nozzle of ' + name(outer) + ', so one end lies on the other.' };
      }
      var goals = endNodes(to), starts = endNodes(from);
      if (!starts.length || !goals.length) {
        var lacking = [];
        if (!starts.length) { lacking.push(name(from)); }
        if (!goals.length) { lacking.push(name(to)); }
        return failure(from, to, 'noNozzle', 'No route: ' + lacking.join(' and ') +
          (lacking.length > 1 ? ' have' : ' has') + ' no nozzle with a piping connection in this file.', {});
      }
      var ctx = context(from, to, starts);
      var search = costsToEnd(ctx, goals);
      var dist = search.dist, ways = search.ways;
      var reached = starts.filter(function (n) { return has(dist, n * 2); });
      if (!reached.length) {
        return failure(from, to, 'noConnection', 'No route: there is no piping connection between ' + endName(from) +
          ' and ' + endName(to) + ' in this file.', {});
      }
      reached.sort(function (a, b) {
        return dist[a * 2] - dist[b * 2] || (model.nodes[a].iri < model.nodes[b].iri ? -1 : 1);
      });
      var best = dist[reached[0] * 2], count = 0;
      reached.forEach(function (n) { if (dist[n * 2] === best) { count = Math.min(2, count + ways[n * 2]); } });
      // the walk from the start side: at each state the first move (lowest next identifier) that
      // keeps to a cheapest route
      var state = reached[0] * 2, path = [reached[0]], steps = [];
      while (dist[state] > 0) {
        var here = Math.floor(state / 2), chosen = null;
        var moves = movesFrom(here, state % 2, ctx);
        for (var k = 0; k < moves.length && !chosen; k += 1) {
          var target = moves[k].to * 2 + moves[k].mode;
          if (has(dist, target) && dist[target] + moves[k].cost === dist[state]) { chosen = moves[k]; state = target; }
        }
        if (chosen.link >= 0) {
          var linkSegment = model.links[chosen.link][2];
          steps.push({ a: here, b: chosen.to, segment: linkSegment, flow: flowFrom(chosen.link, here),
            contradicted: linkSegment >= 0 && model.segments[linkSegment].evidence === 'contradicted' });
          path.push(chosen.to);
        } else {
          // a pass: into the equipment item and out by another nozzle; the nozzle links state no
          // flow, so both steps count as flow unknown
          steps.push({ a: here, b: chosen.next, segment: -1, flow: 0, contradicted: false, pass: true });
          steps.push({ a: chosen.next, b: chosen.to, segment: -1, flow: 0, contradicted: false, pass: true });
          path.push(chosen.next, chosen.to);
        }
      }
      return summarise({ ok: true, from: from, to: to, path: path, steps: steps, several: count > 1 });
    }

    // what the moves of one search depend on: the ends, the start nodes and the sealed nozzles (a
    // nozzle of an equipment item that is not an end, and not an end itself: it is entered only to
    // pass through its equipment item and left only after passing through it)
    function context(from, to, starts) {
      var ctx = { from: from, to: to, start: {}, sealed: {} };
      starts.forEach(function (n) { ctx.start[n] = true; });
      model.nodes.forEach(function (node, y) {
        if (node.kind === 'n' && has(model.owner, y) && model.owner[y] !== from && model.owner[y] !== to &&
            y !== from && y !== to) { ctx.sealed[y] = true; }
      });
      return ctx;
    }

    // the moves from the state (x, mode) of a search; mode 1 means x was reached by a pass (it
    // matters only for a sealed nozzle). A move is a link to a piping node or a pass through the
    // equipment item of x to another of its nozzles; next is the next node of the route (the
    // equipment item for a pass). A route never re-enters a start node, never enters an off page
    // connector that is not an end and never passes through an equipment item that is an end.
    function movesFrom(x, mode, ctx) {
      var list = [], sealed = ctx.sealed[x] === true;
      if (!(sealed && mode === 0)) {
        model.adj[x].forEach(function (edge) {
          var y = edge.to, kind = model.nodes[y].kind;
          if (kind === 'e' || ctx.start[y] || (kind === 'o' && y !== ctx.from && y !== ctx.to)) { return; }
          list.push({ next: y, to: y, mode: 0, cost: flowFrom(edge.link, x) === 2 ? AGAINST + 1 : 1, link: edge.link });
        });
      }
      var owner = has(model.owner, x) ? model.owner[x] : -1;
      if (owner >= 0 && owner !== ctx.from && owner !== ctx.to && !(sealed && mode === 1)) {
        connectedNozzles(owner).forEach(function (y) {
          if (y === x || ctx.start[y]) { return; }
          list.push({ next: owner, to: y, mode: ctx.sealed[y] ? 1 : 0, cost: PASS + 2, link: -1 });
        });
      }
      return list.sort(function (p, q) {
        var a = model.nodes[p.next].iri, b = model.nodes[q.next].iri;
        if (a !== b) { return a < b ? -1 : 1; }
        if (p.link >= 0 && q.link >= 0) { return p.link - q.link; }
        if (p.link >= 0 || q.link >= 0) { return p.link >= 0 ? -1 : 1; }
        return model.nodes[p.to].iri < model.nodes[q.to].iri ? -1 : 1;
      });
    }

    // the cost of the cheapest route from every state to an end node (steps against the flow,
    // then passes, then steps), and the
    // number of cheapest routes (at most 2); a state is node * 2 + mode
    function costsToEnd(ctx, goals) {
      var back = {};
      model.nodes.forEach(function (node, x) {
        (ctx.sealed[x] ? [0, 1] : [0]).forEach(function (mode) {
          movesFrom(x, mode, ctx).forEach(function (move) {
            var target = move.to * 2 + move.mode;
            (back[target] = back[target] || []).push({ state: x * 2 + mode, cost: move.cost });
          });
        });
      });
      var dist = {}, ways = {}, done = {}, heap = [];
      goals.forEach(function (g) { dist[g * 2] = 0; ways[g * 2] = 1; push(heap, 0, g * 2); });
      while (heap.length) {
        var top = pop(heap), x = top[1];
        if (done[x] || top[0] !== dist[x]) { continue; }
        done[x] = true;
        (back[x] || []).forEach(function (edge) {
          var cost = dist[x] + edge.cost, w = edge.state;
          if (!has(dist, w) || cost < dist[w]) { dist[w] = cost; ways[w] = ways[x]; push(heap, cost, w); }
          else if (cost === dist[w]) { ways[w] = Math.min(2, ways[w] + ways[x]); }
        });
      }
      return { dist: dist, ways: ways };
    }

    // a binary heap of [cost, state], the lowest cost (then the lowest state) on top
    function before(a, b) { return a[0] < b[0] || (a[0] === b[0] && a[1] < b[1]); }
    function push(heap, cost, state) {
      heap.push([cost, state]);
      for (var i = heap.length - 1; i > 0;) {
        var parent = (i - 1) >> 1;
        if (!before(heap[i], heap[parent])) { break; }
        var t = heap[i]; heap[i] = heap[parent]; heap[parent] = t; i = parent;
      }
    }
    function pop(heap) {
      var top = heap[0], last = heap.pop();
      if (heap.length) {
        heap[0] = last;
        for (var i = 0; ;) {
          var l = 2 * i + 1, r = l + 1, m = i;
          if (l < heap.length && before(heap[l], heap[m])) { m = l; }
          if (r < heap.length && before(heap[r], heap[m])) { m = r; }
          if (m === i) { break; }
          var t = heap[i]; heap[i] = heap[m]; heap[m] = t; i = m;
        }
      }
      return top;
    }

    // groups by segment, order evidence counts and the flow summary. A component is listed under
    // the segment it belongs to: when the route enters it by a link of the segment before, but it is
    // an item of the segment the route passes into next, it opens that next segment's group.
    // A pass through an equipment item is not in a group: it is kept in result.passes with the
    // number of the group before it (-1: before the first group), and the group after it starts anew.
    function summarise(result) {
      var spans = [], spanOf = [], passes = [], fresh = false;
      result.steps.forEach(function (step, i) {
        if (step.pass) {
          if (model.nodes[step.b].kind === 'e') {
            passes.push({ equipment: step.b, into: step.a, out: result.steps[i + 1].b, after: spans.length - 1 });
          }
          spanOf.push(-1);
          fresh = true;
          return;
        }
        var last = spans[spans.length - 1];
        if (fresh || !last || last.segment !== step.segment) { last = { segment: step.segment, entries: [] }; spans.push(last); }
        fresh = false;
        spanOf.push(spans.length - 1);
      });
      var last = result.steps.length - 1;
      // an end that is a piping item other than a nozzle is listed inside its segment
      result.startInside = insideSegment(result.path[0]);
      result.endInside = insideSegment(result.path[result.path.length - 1]);
      result.steps.forEach(function (step, i) {
        if (i === last) {
          result.endFlow = step.flow; result.endContradicted = step.contradicted;
          return;
        }
        if (step.pass) {
          // the nozzle the route leaves an equipment item by opens the group after the pass; the
          // step out of the equipment item has no flow of its own, so none is shown
          if (model.nodes[step.b].kind !== 'e' && spanOf[i + 1] >= 0) {
            spans[spanOf[i + 1]].entries.push({ node: step.b, own: model.nodes[step.b].own });
          }
          return;
        }
        var here = spans[spanOf[i]], next = spanOf[i + 1] >= 0 ? spans[spanOf[i + 1]] : here, own = model.nodes[step.b].own;
        var target = here;
        if (next !== here && own.indexOf(next.segment) >= 0 && own.indexOf(here.segment) < 0) { target = next; }
        target.entries.push({ node: step.b, flow: step.flow, contradicted: step.contradicted, own: own });
      });
      // an end that is a piping item lies in the group of its own segment: in the adjacent group
      // when that is its segment, else in a group of its own (like a junction component)
      if (result.startInside) {
        var firstNode = result.steps[0].a, firstOwn = model.nodes[firstNode].own;
        var startEntry = { node: firstNode, own: firstOwn, word: 'Start: ' };
        if (!firstOwn.length || firstOwn.indexOf(spans[0].segment) >= 0) { spans[0].entries.unshift(startEntry); }
        else {
          spans.unshift({ segment: firstOwn[0], entries: [startEntry] });
          passes.forEach(function (p) { p.after += 1; });
        }
      }
      if (result.endInside) {
        var lastStep = result.steps[last], lastOwn = model.nodes[lastStep.b].own;
        var endEntry = { node: lastStep.b, flow: lastStep.flow, contradicted: lastStep.contradicted, own: lastOwn, word: 'End: ' };
        var tail = spans[spans.length - 1];
        if (!lastOwn.length || lastOwn.indexOf(tail.segment) >= 0) { tail.entries.push(endEntry); }
        else { spans.push({ segment: lastOwn[0], entries: [endEntry] }); }
      }
      result.groups = spans;
      result.passes = passes;
      var seen = {}, counts = {};
      spans.forEach(function (g) {
        if (g.segment < 0 || seen[g.segment]) { return; }
        seen[g.segment] = true;
        var kind = model.segments[g.segment].evidence;
        counts[kind] = (counts[kind] || 0) + 1;
      });
      result.segmentCount = Object.keys(seen).length;
      result.evidenceCounts = counts;
      var flow = [0, 0, 0, 0, 0];
      result.steps.forEach(function (s) { flow[s.flow] += 1; });
      result.flowCounts = flow;
      result.contradictedSteps = result.steps.filter(function (s) { return s.contradicted; }).length;
      return result;
    }

    function insideSegment(i) { return model.nodes[i].kind !== 'e' && model.nodes[i].kind !== 'n'; }

    function iris(result) {
      if (!result.ok) { return []; }
      var list = result.path.map(function (n) { return model.nodes[n].iri; });
      if (model.nodes[result.from].kind === 'e') { list.unshift(model.nodes[result.from].iri); }
      if (model.nodes[result.to].kind === 'e') { list.push(model.nodes[result.to].iri); }
      return list;
    }

    function flowSummary(result) {
      var f = result.flowCounts, total = result.steps.length;
      if (f[1] === total) { return 'Flow: with the route, from the start to the end, on every step.'; }
      if (f[2] === total) { return 'Flow: against the route (from the end to the start) on every step.'; }
      if (f[3] === total) { return 'Flow: both ways (dual flow) on every step.'; }
      if (f[4] === total) { return 'Flow: the directions the file states contradict each other on every step.'; }
      if (f[0] === total) { return 'Flow: the file does not state a direction on any step of this route.'; }
      var parts = [];
      [[1, 'with the flow'], [2, 'against the flow'], [3, 'both ways (dual flow)'], [4, 'direction contradictory in the file'], [0, 'direction unknown']].forEach(function (p) {
        if (f[p[0]]) { parts.push(f[p[0]] + ' ' + (f[p[0]] === 1 ? 'step' : 'steps') + ' ' + p[1]); }
      });
      return 'Flow is mixed along the route: ' + parts.join(', ') + '.';
    }

    function evidenceSummary(result) {
      var parts = [];
      EVIDENCE_ORDER.forEach(function (kind) {
        if (result.evidenceCounts[kind]) { parts.push(result.evidenceCounts[kind] + ' ' + EVIDENCE_WORDS[kind]); }
      });
      var unplaced = result.groups.filter(function (g) { return g.segment < 0; }).length;
      if (unplaced) { parts.push(unplaced + ' not identified'); }
      var n = result.segmentCount;
      return 'Order evidence of the ' + n + (n === 1 ? ' segment' : ' segments') + ' on the route: ' +
        (parts.length ? parts.join(', ') : 'none') + '.';
    }

    function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }

    function node(tag, text, className) {
      var item = document.createElement(tag);
      if (text) { item.textContent = text; }
      if (className) { item.className = className; }
      return item;
    }

    // Replace the children of container by the route (or the reason there is none). onSelect(iri)
    // is called when an entry is pressed; labels (optional) maps a segment to extra words.
    function render(result, container, onSelect) {
      while (container.firstChild) { container.removeChild(container.firstChild); }
      // the segments are told apart by their number along the route: several segments often share
      // one line tag, so the tag alone does not say which one is meant
      var total = result.ok ? result.groups.length : 0;
      function numbersOf(segment) {
        var found = [];
        result.groups.forEach(function (g, k) { if (g.segment === segment && segment >= 0) { found.push(k + 1); } });
        return found;
      }
      function sameLine(a, b) {
        if (a < 0 || b < 0) { return ''; }
        var x = model.segments[a], y = model.segments[b];
        if (x.number && x.number === y.number && x.line === y.line) { return ' (same line tag)'; }
        return '';
      }
      function entry(i, prefixText, flow, extra, marked, full) {
        var text = prefixText + (full ? endName(i) : name(i)) + (flow === undefined ? '' : ' \u2014 ' + FLOW_WORDS[flow]) +
          (marked ? ' \u2014 MARKED: this step uses a link of a contradicted segment' : '') + (extra || '');
        return pressable(i, text, 'route-entry');
      }
      // a list entry that selects node i when pressed
      function pressable(i, text, className) {
        var item = node('li');
        var press = node('button', text, className);
        press.setAttribute('type', 'button');
        press.addEventListener('click', function () { if (onSelect) { onSelect(model.nodes[i].iri); } });
        item.appendChild(press);
        return item;
      }
      if (!result.ok) {
        container.appendChild(node('p', result.text, 'route-text'));
        [result.from, result.to].forEach(function (end, k) {
          if (end === undefined) { return; }
          var list = result.connectors[k];
          if (!list.length) { return; }
          container.appendChild(node('p', 'Off page connectors reachable from ' + endName(end) + ' (the route may continue on another sheet):', 'route-text'));
          var ul = node('ul', '', 'route-connectors');
          list.forEach(function (c) {
            var seg = c.segment >= 0 ? model.segments[c.segment] : null;
            var line = seg ? 'in segment' + (seg.number ? ' ' + seg.number : '') + (seg.line ? ', piping system line number ' + seg.line : '')
              : 'in an unidentified segment';
            ul.appendChild(node('li', name(c.node) + ', ' + line + ', ' +
              (c.drawing ? 'target drawing ' + c.drawing + (c.fromAttribute ? ' (from a generic attribute with an empty name, not a DEXPI attribute)' : '')
                : 'target drawing not in a DEXPI attribute') +
              (c.number ? ', connector ' + c.number : '')));
          });
          container.appendChild(ul);
        });
        container.appendChild(node('p', FILE_NOTE, 'muted route-text'));
        return;
      }
      var passes = result.passes;
      var head = 'Route from ' + endName(result.from) + ' to ' + endName(result.to) + ': ' +
        plural(result.steps.length, 'step', 'steps') + ' in ' + plural(result.segmentCount, 'segment', 'segments') +
        (passes.length ? ', through ' + plural(passes.length, 'equipment item', 'equipment items') : '') + '.';
      container.appendChild(node('p', head, 'route-text route-head'));
      if (result.contradictedSteps) {
        container.appendChild(node('p', CONTRADICTED_WARNING + ' (' + plural(result.contradictedSteps, 'step', 'steps') + ' marked.)', 'route-text route-warning'));
      }
      var list = node('ol', '', 'route-list');
      function passesAfter(k) {
        passes.forEach(function (p) {
          if (p.after !== k) { return; }
          list.appendChild(pressable(p.equipment, 'Passes through equipment item ' + name(p.equipment) + ' (in by ' +
            name(p.into) + ', out by ' + name(p.out) + ')', 'route-entry route-through'));
        });
      }
      if (model.nodes[result.from].kind === 'e') {
        list.appendChild(entry(result.from, 'Start: '));
        list.appendChild(entry(result.path[0], ''));
      } else if (!result.startInside) {
        list.appendChild(entry(result.path[0], 'Start: ', undefined, '', false, true));
      }
      passesAfter(-1);
      result.groups.forEach(function (g, index) {
        if (index > 0) {
          var through = passes.some(function (p) { return p.after === index - 1; });
          if (through) { passesAfter(index - 1); }
          else {
            list.appendChild(node('li', 'The route passes from segment ' + index + ' into segment ' + (index + 1) +
              sameLine(result.groups[index - 1].segment, g.segment) + '.', 'muted route-pass'));
          }
        }
        var item = node('li', '', 'route-segment');
        var seg = g.segment >= 0 ? model.segments[g.segment] : null;
        var head = 'Segment ' + (index + 1) + ' of ' + total +
          (!seg ? ': not identified' : seg.number ? ', line tag ' + seg.number : '');
        item.appendChild(node('strong', head, 'route-segment-head'));
        var inner = node('ol', '', 'route-components');
        g.entries.forEach(function (e) {
          var own = e.own.filter(function (s) { return s !== g.segment; });
          var extra = '';
          if (own.length) {
            var others = [];
            own.forEach(function (s) {
              var numbers = numbersOf(s).filter(function (n) { return n !== index + 1; });
              var text = numbers.length ? (numbers.length > 1 ? 'segments ' : 'segment ') + numbers.join(' and ') + ' of the route'
                : 'a segment not on this route';
              if (others.indexOf(text) < 0) { others.push(text); }
            });
            extra = (e.own.indexOf(g.segment) >= 0 ? ' \u2014 also an item of ' : ' \u2014 an item of ') + others.join(' and ');
          }
          inner.appendChild(entry(e.node, e.word || '', e.flow, extra, e.contradicted));
        });
        if (!g.entries.length) { inner.appendChild(node('li', 'The route passes this segment without a component of its own.', 'muted')); }
        item.appendChild(inner);
        list.appendChild(item);
      });
      if (result.groups.length) { passesAfter(result.groups.length - 1); }
      if (model.nodes[result.to].kind === 'e') {
        list.appendChild(entry(result.path[result.path.length - 1], '', result.endFlow, '', result.endContradicted));
        list.appendChild(entry(result.to, 'End: '));
      } else if (!result.endInside) {
        list.appendChild(entry(result.path[result.path.length - 1], 'End: ', result.endFlow, '', result.endContradicted, true));
      }
      container.appendChild(list);
      container.appendChild(about(result, container));
    }

    // "About this route": the general comments, below the list, closed. It keeps its open or closed
    // state when the same route is rendered again into the same container; a new route starts closed.
    var aboutShown = [];
    function about(result, container) {
      var key = result.path.map(function (n) { return model.nodes[n].iri; }).concat([model.nodes[result.from].iri, model.nodes[result.to].iri]).join('\n');
      var open = false, slot = null;
      aboutShown.forEach(function (shown) { if (shown.container === container) { slot = shown; } });
      if (slot) { open = slot.key === key && slot.details.open === true; }
      else { slot = { container: container }; aboutShown.push(slot); }
      var details = document.createElement('details');
      details.className = 'route-about';
      details.appendChild(node('summary', ABOUT));
      details.appendChild(node('p', result.several
        ? 'This is the shortest of several routes with the same number of steps (the one with the lowest identifiers is shown); longer routes may exist.'
        : 'This is the shortest route found; longer routes may exist.', 'route-text'));
      if (result.flowCounts[2]) { details.appendChild(node('p', AGAINST_NOTE, 'route-text')); }
      if (result.passes.length) {
        details.appendChild(node('p', 'The route passes through ' + plural(result.passes.length, 'equipment item', 'equipment items') +
          ', in by one nozzle and out by another, because no route with fewer passes through equipment joins the two ends. ' +
          'The steps into and out of an equipment item have no stated flow; they count as flow unknown.', 'route-text'));
      }
      if (result.groups.length) {
        details.appendChild(node('p', evidenceSummary(result), 'route-text'));
        details.appendChild(node('p', ORDER_NOTE, 'muted route-text'));
      }
      details.appendChild(node('p', flowSummary(result), 'route-text'));
      details.appendChild(node('p', FILE_NOTE, 'muted route-text'));
      if (result.path.some(function (n) { return model.nodes[n].cls === 'Pipe'; })) {
        details.appendChild(node('p', PIPE_NOTE, 'muted route-text'));
      }
      details.open = open;
      slot.key = key;
      slot.details = details;
      return details;
    }

    return { available: model.available, isEquipment: isEquipment, canRoute: canRoute, noteFor: noteFor, noRouteNote: NO_ROUTE_NOTE, find: find, iris: iris, render: render,
      name: function (iri) { var i = indexOf(iri); return i < 0 ? iri : name(i); },
      endName: function (iri) { var i = indexOf(iri); return i < 0 ? iri : endName(i); },
      flowSummary: flowSummary, evidenceSummary: evidenceSummary };
  }

  // the route data block of a page (none: a model with neither equipment nor piping links)
  function fromPage() {
    var block = document.getElementById('route-data');
    var data = null;
    try { data = block ? JSON.parse(block.textContent) : null; } catch (error) { data = null; }
    return create(data);
  }

  return { create: create, fromPage: fromPage };
}());
