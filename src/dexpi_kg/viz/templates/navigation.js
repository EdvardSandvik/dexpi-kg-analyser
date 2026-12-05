/* Links between the views of an element or a finding (dexpi_kg/viz/navigation.py).
 * The order, the words and the fragment rule come from that module (VIEWS, FINDING_VIEWS), so the
 * report and the four script pages offer the same set: Report, Graph, Drawing, Side by side, XML.
 * A view whose address is missing is not offered (switched off, or not written). Inside a pane of
 * view.html (frame names "dexpi-kg-view-...") the links replace the side-by-side page
 * (target="_parent"), as the header links do. Every text is written with textContent;
 * no eval, no event handler attributes. */
var dexpiNavigation = (function () {
  'use strict';
  var VIEWS = %%NAV_VIEWS%%;
  var FINDING_VIEWS = %%NAV_FINDING_VIEWS%%;
  var IN_PANE = /^dexpi-kg-view-/.test(window.name || '');

  function fragment(view, node, finding) {
    var parts = [];
    if (finding && FINDING_VIEWS.indexOf(view) >= 0) { parts.push('finding=' + encodeURIComponent(finding)); }
    if (node) { parts.push('node=' + encodeURIComponent(node)); }
    return parts.length ? '#' + parts.join('&') : '';
  }

  // The links for an element (node) or a finding (finding and its node, if it has one). pages maps a view key to
  // the page address relative to this page; current is the key of this page: it is shown as text,
  // except inside a pane, where it opens the page alone.
  function build(pages, node, finding, current) {
    var box = document.createElement('span');
    box.className = 'views';
    VIEWS.forEach(function (view) {
      var key = view[0];
      var page = pages[key];
      if (typeof page !== 'string' || !page) { return; }
      // a finding without an element opens only in the views that can show a finding
      if (finding && !node && FINDING_VIEWS.indexOf(key) < 0) { return; }
      var item;
      if (key === current && !IN_PANE) {
        item = document.createElement('span');
        item.className = 'current ' + view[2];
        item.setAttribute('aria-current', 'page');
      } else {
        item = document.createElement('a');
        item.className = view[2];
        item.setAttribute('href', page + fragment(key, node, finding));
        if (IN_PANE) { item.setAttribute('target', '_parent'); }
      }
      item.textContent = view[1];
      box.appendChild(item);
    });
    return box;
  }

  // Replace the children of container by the links (an empty container when none is offered).
  function fill(container, pages, node, finding, current) {
    if (!container) { return; }
    while (container.firstChild) { container.removeChild(container.firstChild); }
    var box = build(pages, node, finding, current);
    if (box.firstChild) { container.appendChild(box); }
  }

  return { VIEWS: VIEWS, fragment: fragment, build: build, fill: fill, inPane: IN_PANE };
}());
