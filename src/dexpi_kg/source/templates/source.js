/* source.html: the text of the input file with line numbers, a highlight read from
 * #node=<identifier> or #line=<n> / #line=<n>-<m>, a plain-text search and "go to line".
 * Only the rows in view are in the document (a virtual list). Runs under a Content-Security-Policy
 * that allows this script by its hash: no eval, no new Function, no event handler attributes;
 * every text is written with textContent. */
(function () {
  'use strict';

  var ROW = 18;              /* the row height in pixels; the same as --row in the style sheet */
  var MAX_HEIGHT = 15000000; /* browsers cap an element's height; taller files scroll scaled */
  var LONG = 4000;           /* characters of a line shown before "show the whole line" */
  var SPARE = 4;             /* rows rendered above and below the visible ones */
  var SEVERITY_RANK = { critical: 0, important: 1, minor: 2 };

  var data = JSON.parse(document.getElementById('source-data').textContent);
  var textBlock = document.getElementById('source-text');
  var meta = data.meta;
  var lines = meta.lineCount ? JSON.parse(textBlock.textContent).split('\n') : [];
  textBlock.textContent = '';
  var total = lines.length;
  var colours = data.severityColours || {};

  var viewport = document.getElementById('viewport');
  var spacer = document.getElementById('spacer');
  var rows = document.getElementById('rows');
  var focusLine = document.getElementById('focus');
  var popup = document.getElementById('popup');

  /* ------------------------------------------------------------------ the data */

  function rank(severity) {
    return Object.prototype.hasOwnProperty.call(SEVERITY_RANK, severity) ? SEVERITY_RANK[severity] : 9;
  }

  var marks = {};
  (data.findings || []).forEach(function (finding) {
    var mark = marks[finding.first];
    if (!mark) { mark = marks[finding.first] = { severity: finding.severity, items: [] }; }
    if (rank(finding.severity) < rank(mark.severity)) {
      mark.severity = finding.severity;
    }
    mark.items.push(finding);
  });

  var nodeIndex = new Map();
  var nodes = data.nodes || { prefix: '', keys: [], ranges: [] };
  nodes.keys.forEach(function (key, i) { nodeIndex.set(key, i); });

  function indexOfNode(identifier) {
    var prefix = nodes.prefix || '';
    if (typeof identifier !== 'string' || identifier.slice(0, prefix.length) !== prefix) { return -1; }
    var i = nodeIndex.get(identifier.slice(prefix.length));
    return i === undefined ? -1 : i;
  }

  function nodeRange(identifier) {
    var i = indexOfNode(identifier);
    if (i < 0) { return null; }
    return { first: nodes.ranges[2 * i], last: nodes.ranges[2 * i + 1] };
  }

  /* The readable title of an element ("S1 — PipingNetworkSegment"), else its identifier. */
  var titles = data.titles || { names: [], index: [] };
  function titleOf(identifier) {
    var i = indexOfNode(identifier);
    var t = i >= 0 ? titles.index[i] : -1;
    return t !== undefined && t >= 0 ? titles.names[t] : identifier;
  }

  /* The innermost element whose lines hold line n (the shortest range; the later start on a tie). */
  function elementAt(n) {
    var best = -1;
    for (var i = 0; i < nodes.keys.length; i += 1) {
      var first = nodes.ranges[2 * i], last = nodes.ranges[2 * i + 1];
      if (first > n || last < n) { continue; }
      if (best < 0 || last - first < nodes.ranges[2 * best + 1] - nodes.ranges[2 * best] ||
          (last - first === nodes.ranges[2 * best + 1] - nodes.ranges[2 * best] && first > nodes.ranges[2 * best])) {
        best = i;
      }
    }
    return best < 0 ? null : (nodes.prefix || '') + nodes.keys[best];
  }

  var findingById = new Map();
  (data.findings || []).forEach(function (finding) { findingById.set(finding.findingId, finding); });

  /* ------------------------------------------------------------------ the virtual list */

  var digits = String(Math.max(total, 1)).length;
  var scale = total * ROW > MAX_HEIGHT ? MAX_HEIGHT / (total * ROW) : 1;
  var expanded = {};
  var highlight = null;   /* {first, last}, 1-based and inclusive */
  var match = null;       /* {line (0-based), col, length} of the current search match */
  var pending = false;

  function longest() {
    var most = 0;
    for (var i = 0; i < total; i += 1) {
      var length = expanded[i + 1] ? lines[i].length : Math.min(lines[i].length, LONG + 40);
      if (length > most) { most = length; }
    }
    return most;
  }

  function sizeSpacer() {
    spacer.style.height = (total * ROW * scale) + 'px';
    spacer.style.width = 'calc(' + (digits + longest() + 8) + 'ch + 3rem)';
    spacer.style.overflow = 'hidden';
  }

  function element(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined) { node.textContent = text; }
    return node;
  }

  function shown(text) { return text.replace(/\r/g, '␍'); }

  function fillCode(code, index) {
    var number = index + 1;
    var text = lines[index];
    var cut = text.length > LONG && !expanded[number];
    var visible = cut ? text.slice(0, LONG) : text;
    if (match && match.line === index && match.col + match.length <= visible.length) {
      code.appendChild(document.createTextNode(shown(visible.slice(0, match.col))));
      code.appendChild(element('mark', '', shown(visible.slice(match.col, match.col + match.length))));
      code.appendChild(document.createTextNode(shown(visible.slice(match.col + match.length))));
    } else {
      code.textContent = shown(visible);
    }
    if (cut) {
      var more = element('button', 'more', 'show the whole line (' + text.length + ' characters)');
      more.type = 'button';
      more.setAttribute('data-expand', String(number));
      code.appendChild(more);
    }
  }

  function makeRow(index) {
    var number = index + 1;
    var row = element('div', 'row');
    if (highlight && number >= highlight.first && number <= highlight.last) {
      row.classList.add('hl');
      if (number === highlight.first) { row.classList.add('hl-first'); }
      if (number === highlight.last) { row.classList.add('hl-last'); }
    }
    if (match && match.line === index) { row.classList.add('current'); }
    var gutter = element('span', 'gutter');
    gutter.style.width = 'calc(' + (digits + 1) + 'ch + 26px)';
    gutter.setAttribute('data-line', String(number));
    var info = marks[number];
    var mark = element('span', info ? 'mark' : 'mark none');
    if (info) {
      mark.textContent = info.severity.charAt(0).toUpperCase();
      mark.style.background = colours[info.severity] || '#555';
      mark.title = info.items.map(function (f) {
        return f.severity + ' ' + f.ruleId + ': ' + f.title;
      }).join('\n');
      mark.setAttribute('data-mark', String(number));
      mark.setAttribute('role', 'button');
      mark.setAttribute('aria-label', info.items.length + ' finding(s) on line ' + number);
    }
    gutter.appendChild(mark);
    gutter.appendChild(element('span', 'num', String(number)));
    var code = element('span', 'code');
    fillCode(code, index);
    row.appendChild(gutter);
    row.appendChild(code);
    return row;
  }

  function render() {
    pending = false;
    if (!total) { rows.replaceChildren(); return; }
    var top = viewport.scrollTop;
    var at = top / (ROW * scale);
    var first = Math.floor(at);
    var visible = Math.ceil(viewport.clientHeight / ROW) + 1;
    var start = Math.max(0, first - SPARE);
    var end = Math.min(total, first + visible + SPARE);
    rows.style.transform = 'translateY(' + (top - (at - start) * ROW) + 'px)';
    var fragment = document.createDocumentFragment();
    for (var i = start; i < end; i += 1) { fragment.appendChild(makeRow(i)); }
    rows.replaceChildren(fragment);
  }

  function schedule() {
    if (!pending) { pending = true; window.requestAnimationFrame(render); }
  }

  /* Put line number `line` (1-based) at about a quarter of the viewport height. */
  function scrollToLine(line, column) {
    var height = viewport.clientHeight;
    var place = (highlight && (highlight.last - highlight.first + 1) * ROW < height * 0.7)
      ? height * 0.2 : height * 0.25;
    viewport.scrollTop = Math.max(0, (line - 1 - place / ROW) * ROW * scale);
    if (column !== undefined) {
      var x = (digits + 4 + column) * 7.2;
      if (x < viewport.scrollLeft || x > viewport.scrollLeft + viewport.clientWidth - 40) {
        viewport.scrollLeft = Math.max(0, x - viewport.clientWidth / 3);
      }
    }
    render();
  }

  /* ------------------------------------------------------------------ the highlight */

  /* The element in focus: the header links to the other views carry it. */
  var focusNode = '';
  function setNodeLinks(identifier) {
    focusNode = identifier || '';
    dexpiNavigation.fill(document.getElementById('links'), meta.pages || {}, focusNode || null, null, 'source');
  }

  function linesText(range) {
    return 'line' + (range.first === range.last ? ' ' + range.first : 's ' + range.first + ' to ' + range.last);
  }

  /* When the selected lines lie inside another element than the one in focus, offer to use it. */
  function offerElement(range) {
    var inner = range ? elementAt(range.first) : null;
    if (!inner || inner === focusNode) { return; }
    var lines = nodeRange(inner);
    focusLine.appendChild(document.createTextNode(' Line ' + range.first + ' is inside ' + titleOf(inner) +
      (lines ? ' (' + linesText(lines) + ')' : '') + '. '));
    var use = element('button', 'use-element', 'use this element');
    use.type = 'button';
    use.setAttribute('data-node', inner);
    focusLine.appendChild(use);
  }

  function show(range, label, identifier, wholeElement) {
    highlight = range;
    focusLine.textContent = range ? label + ': ' + linesText(range) + '.' : label;
    setNodeLinks(identifier || '');
    if (!wholeElement) { offerElement(range); }
    if (range) { scrollToLine(range.first); } else { render(); }
  }

  /* Lines chosen on this page (line numbers, "go to line", a finding's "show lines") keep the
     element in focus in the address, so the links to the other views stay on it. */
  function goToLines(value) {
    window.location.hash = (focusNode ? 'node=' + encodeURIComponent(focusNode) + '&' : '') + 'line=' + value;
  }

  function lineRange(text) {
    var found = /^\s*(\d+)\s*(?:-\s*(\d+))?\s*$/.exec(text);
    if (!found || !total) { return null; }
    var first = Math.min(Math.max(1, parseInt(found[1], 10)), total);
    var last = found[2] ? Math.min(Math.max(first, parseInt(found[2], 10)), total) : first;
    return { first: first, last: last };
  }

  function fromHash() {
    closePopup();
    var raw = window.location.hash.replace(/^#/, '');
    var values = {};
    raw.split('&').forEach(function (part) {
      var at = part.indexOf('=');
      if (at < 0) { return; }
      try { values[part.slice(0, at)] = decodeURIComponent(part.slice(at + 1)); } catch (e) { /* ignored */ }
    });
    // #finding=<finding identifier> (the links of a finding): its lines are highlighted
    // and the element it belongs to is in focus; #line= given with it wins (the report knows them)
    var finding = values.finding !== undefined ? findingById.get(values.finding) : undefined;
    var node = values.node !== undefined ? values.node : (finding && finding.node) || undefined;
    var lines = values.line !== undefined ? lineRange(values.line) : null;
    if (finding) {
      var where = node ? ' at ' + titleOf(node) : '';
      show(lines || { first: finding.first, last: finding.last },
        'Finding ' + finding.ruleId + ' (' + finding.severity + ')' + where, node);
      return;
    }
    // #node=<identifier>&line=<n>-<m>: the element stays in focus, the lines are highlighted
    if (node !== undefined && lines) {
      show(lines, titleOf(node) + ' in focus; selected', node);
      return;
    }
    if (node !== undefined) {
      var range = nodeRange(node);
      if (range) { show(range, titleOf(node), node, true); return; }
      show(null, titleOf(node) + ' has no element with lines in this file.', node);
      return;
    }
    if (values.line !== undefined) {
      if (lines) { show(lines, 'Selected'); return; }
      show(null, 'There is no line ' + values.line + ' in this file (it has ' + total + ' lines).');
      return;
    }
    show(null, '');
  }

  /* ------------------------------------------------------------------ findings popup */

  function closePopup() { popup.hidden = true; }

  function openPopup(line, x, y) {
    var info = marks[line];
    if (!info) { return; }
    document.getElementById('popup-title').textContent =
      info.items.length + (info.items.length === 1 ? ' finding' : ' findings') + ' on line ' + line;
    var list = document.getElementById('popup-list');
    list.replaceChildren();
    info.items.forEach(function (finding) {
      var item = element('li');
      var severity = element('span', 'sev', finding.severity);
      severity.style.color = colours[finding.severity] || '';
      item.appendChild(severity);
      item.appendChild(document.createTextNode(' ' + finding.ruleId + ': ' + finding.title));
      item.appendChild(element('div', 'muted', finding.message || ''));
      var button = element('button', '', finding.first === finding.last
        ? 'Show line ' + finding.first : 'Show lines ' + finding.first + ' to ' + finding.last);
      button.type = 'button';
      button.setAttribute('data-range', finding.first + '-' + finding.last);
      item.appendChild(button);
      // the same finding in the other views
      var links = element('div', 'nav');
      dexpiNavigation.fill(links, meta.pages || {}, finding.node || null, finding.findingId, 'source');
      if (links.firstChild) { item.appendChild(links); }
      list.appendChild(item);
    });
    popup.hidden = false;
    var width = popup.offsetWidth;
    var height = popup.offsetHeight;
    popup.style.left = Math.max(4, Math.min(x + 8, window.innerWidth - width - 8)) + 'px';
    popup.style.top = Math.max(4, Math.min(y + 8, window.innerHeight - height - 8)) + 'px';
  }

  /* ------------------------------------------------------------------ search */

  var search = document.getElementById('search');
  var caseBox = document.getElementById('search-case');
  var status = document.getElementById('search-status');
  var counted = null;

  function needleOf() {
    var query = search.value;
    return caseBox.checked ? query : query.toLowerCase();
  }

  function hay(index) { return caseBox.checked ? lines[index] : lines[index].toLowerCase(); }

  function countMatches(needle) {
    var key = (caseBox.checked ? '1' : '0') + needle;
    if (counted && counted.key === key) { return counted.count; }
    var count = 0;
    for (var i = 0; i < total && count < 100000; i += 1) {
      var text = hay(i);
      var at = text.indexOf(needle);
      while (at >= 0 && count < 100000) { count += 1; at = text.indexOf(needle, at + needle.length); }
    }
    counted = { key: key, count: count };
    return count;
  }

  function find(forward) {
    var needle = needleOf();
    if (!needle || !total) { match = null; status.textContent = ''; render(); return; }
    var line;
    var column;
    if (match && match.length === needle.length) {
      line = match.line;
      column = forward ? match.col + 1 : match.col - 1;
    } else {
      line = Math.min(total - 1, Math.floor(viewport.scrollTop / (ROW * scale)));
      column = forward ? 0 : Infinity;
    }
    for (var step = 0; step <= total; step += 1) {
      var text = hay(line);
      var at = -1;
      if (forward) { at = text.indexOf(needle, Math.max(0, column)); }
      else if (column >= 0) { at = text.lastIndexOf(needle, column); }
      if (at >= 0) {
        match = { line: line, col: at, length: needle.length };
        var count = countMatches(needle);
        status.textContent = (count >= 100000 ? 'more than 100 000' : count) +
          (count === 1 ? ' match' : ' matches') + '; this one on line ' + (line + 1) + '.';
        scrollToLine(line + 1, at);
        return;
      }
      line = forward ? (line + 1) % total : (line - 1 + total) % total;
      column = forward ? 0 : Infinity;
    }
    match = null;
    status.textContent = 'Not found.';
    render();
  }

  document.getElementById('search-form').addEventListener('submit', function (event) {
    event.preventDefault();
    find(true);
  });
  document.getElementById('search-previous').addEventListener('click', function () { find(false); });
  search.addEventListener('keydown', function (event) {
    if (event.key === 'Enter' && event.shiftKey) { event.preventDefault(); find(false); }
  });
  search.addEventListener('input', function () { match = null; status.textContent = ''; });
  caseBox.addEventListener('change', function () { match = null; status.textContent = ''; });

  /* ------------------------------------------------------------------ go to line, clear */

  document.getElementById('goto-form').addEventListener('submit', function (event) {
    event.preventDefault();
    var value = document.getElementById('goto').value.replace(/\s+/g, '');
    if (value) { goToLines(encodeURIComponent(value)); }
  });

  document.getElementById('clear').addEventListener('click', function () {
    match = null;
    status.textContent = '';
    if (window.location.hash) { window.location.hash = ''; } else { show(null, ''); }
  });

  /* ------------------------------------------------------------------ clicks and keys */

  rows.addEventListener('click', function (event) {
    var target = event.target;
    if (!(target instanceof Element)) { return; }
    var more = target.closest('[data-expand]');
    if (more) {
      expanded[more.getAttribute('data-expand')] = true;
      sizeSpacer();
      render();
      return;
    }
    var mark = target.closest('[data-mark]');
    if (mark) {
      openPopup(parseInt(mark.getAttribute('data-mark'), 10), event.clientX, event.clientY);
      return;
    }
    var gutter = target.closest('[data-line]');
    if (gutter) {
      var line = parseInt(gutter.getAttribute('data-line'), 10);
      var value = String(line);
      if (event.shiftKey && highlight) {
        var first = Math.min(highlight.first, line);
        var last = Math.max(highlight.last, line);
        value = first === last ? String(first) : first + '-' + last;
      }
      goToLines(value);
    }
  });

  focusLine.addEventListener('click', function (event) {
    var target = event.target;
    if (target instanceof Element && target.hasAttribute('data-node')) {
      window.location.hash = 'node=' + encodeURIComponent(target.getAttribute('data-node'));
    }
  });

  popup.addEventListener('click', function (event) {
    var target = event.target;
    if (!(target instanceof Element)) { return; }
    if (target.id === 'popup-close') { closePopup(); return; }
    var range = target.closest('[data-range]');
    if (range) {
      closePopup();
      goToLines(range.getAttribute('data-range'));
    }
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') { closePopup(); }
    if ((event.ctrlKey || event.metaKey) && (event.key === 'f' || event.key === 'F') && total) {
      event.preventDefault();
      search.focus();
      search.select();
    }
  });

  viewport.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);
  window.addEventListener('hashchange', fromHash);

  document.getElementById('info').textContent = total
    ? total + (total === 1 ? ' line' : ' lines') + (meta.encoding ? ', ' + meta.encoding : '') +
      ', ' + (data.findings || []).length + ' finding(s) on lines'
    : '';
  sizeSpacer();
  fromHash();
  render();
}());
