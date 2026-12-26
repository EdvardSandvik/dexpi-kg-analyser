"""The Rules page of the local user interface: write, check, try and keep own rules.

Like the other pages it is self-contained, and its script sets every text with ``textContent``.
"""

from __future__ import annotations

import html

from dexpi_kg.ui.pages import Page, document

__all__ = ["rules_page"]

_SCRIPT = r"""
(function () {
  "use strict";
  var token = document.querySelector("meta[name='dexpi-token']").content;
  function get(id) { return document.getElementById(id); }
  var text = get("text"), state = get("state"), results = get("results");
  var drawing = get("drawing"), save = get("save"), tryIt = get("try"), remove = get("remove");
  var fileName = "my-rules.yaml", saved = "", names = null, busy = false;

  function el(tag, value, cls) {
    var node = document.createElement(tag);
    if (value !== undefined && value !== null) { node.textContent = String(value); }
    if (cls) { node.className = cls; }
    return node;
  }
  function clear(node) { while (node.firstChild) { node.removeChild(node.firstChild); } }
  function say(node, value, cls) {
    clear(node);
    var p = el("p", value, cls);
    if (cls === "error") { p.setAttribute("role", "alert"); }
    node.appendChild(p);
  }
  function request(method, url, body, name) {
    var headers = {};
    if (method !== "GET") { headers["X-Dexpi-Token"] = token; }
    if (body) {
      headers["Content-Type"] = "application/octet-stream";
      headers["X-Dexpi-Files"] = encodeURIComponent(
        JSON.stringify([{ name: name, size: body.size }]));
    }
    return fetch(url, { method: method, headers: headers, body: body || undefined,
                        credentials: "same-origin" }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (!response.ok) {
          var error = new Error(data.error || ("The server answered " + response.status + "."));
          error.problems = data.problems;
          throw error;
        }
        return data;
      });
    });
  }
  function dirty() { return text.value !== saved; }
  function buttons() {
    save.disabled = busy || !text.value.trim() || !dirty();
    tryIt.disabled = busy || !text.value.trim() || !drawing.files.length;
    remove.disabled = busy || !saved;
    get("download").hidden = !saved;
    get("unsaved").hidden = !dirty();
  }
  function showProblems(problems) {
    clear(state);
    var p = el("p", "Not saved: the file has " + problems.length + " mistake(s).", "error");
    p.setAttribute("role", "alert");
    state.appendChild(p);
    var list = el("ul");
    problems.forEach(function (problem) {
      var item = el("li"), found = /^line (\d+): /.exec(problem);
      if (found) {
        var jump = el("button", "line " + found[1], "link");
        jump.type = "button";
        jump.addEventListener("click", function () { goTo(Number(found[1])); });
        item.appendChild(jump);
        item.appendChild(document.createTextNode(": " + problem.slice(found[0].length)));
      } else { item.textContent = problem; }
      list.appendChild(item);
    });
    state.appendChild(list);
  }
  function goTo(line) {
    var lines = text.value.split("\n"), start = 0;
    for (var i = 0; i < line - 1 && i < lines.length; i += 1) { start += lines[i].length + 1; }
    text.focus();
    text.setSelectionRange(start, start + (lines[line - 1] || "").length);
    text.scrollTop = Math.max(0, (line - 4) * (text.scrollHeight / Math.max(1, lines.length)));
  }
  function changeText(change) {
    var parts = [];
    if (change.enabled !== undefined) { parts.push(change.enabled ? "on" : "off"); }
    if (change.severity) { parts.push("severity " + change.severity); }
    return parts.join(", ");
  }
  function show(active) {
    clear(state);
    if (!active) {
      state.appendChild(el("p", "No rule file is kept yet. Start from the example, or choose a " +
                                "file that someone gave you.", "muted"));
      return;
    }
    if (active.problems.length) { showProblems(active.problems); return; }
    state.appendChild(el("p", active.file + " is saved (" + active.name + "). The home screen " +
                              "uses it for new analyses."));
    var list = el("ul");
    active.rules.forEach(function (rule) {
      var item = el("li", rule.id + ": " + rule.title + " (");
      item.appendChild(el("span", rule.severity, rule.severity));
      item.appendChild(document.createTextNode(rule.enabled ? ")" : ", switched off)"));
      list.appendChild(item);
    });
    Object.keys(active.builtIn).forEach(function (id) {
      list.appendChild(el("li", "Built-in rule " + id + ": " + changeText(active.builtIn[id])));
    });
    state.appendChild(list);
  }
  function load(active) {
    if (active) { fileName = active.file; text.value = active.text; }
    saved = active ? text.value : "";  // the text area may have changed the line ends
    show(active);
    buttons();
  }
  function store() {
    busy = true; buttons();
    var sent = text.value;
    return request("POST", "/api/rules", new Blob([sent]), fileName).then(function (data) {
      busy = false; saved = sent; fileName = data.active.file; show(data.active); buttons();
    }).catch(function (error) {
      busy = false;
      if (error.problems) { showProblems(error.problems); }
      else { say(state, "Not saved: " + error.message, "error"); }
      buttons();
      throw error;
    });
  }
  function replaceText(value, name) {
    if (dirty() && text.value.trim() &&
        !window.confirm("Replace the text and lose your unsaved changes?")) { return false; }
    text.value = value; fileName = name;
    return true;
  }

  text.addEventListener("input", buttons);
  drawing.addEventListener("change", function () {
    get("drawing-name").textContent = drawing.files.length ? drawing.files[0].name : "";
    buttons();
  });
  save.addEventListener("click", function () { store().catch(function () {}); });
  get("file").addEventListener("change", function (event) {
    var file = event.target.files[0];
    event.target.value = "";
    if (!file) { return; }
    if (file.size > 262144) { say(state, "The rule file is larger than 256 kB.", "error"); return; }
    file.text().then(function (value) {
      if (replaceText(value, file.name)) { store().catch(function () {}); }
    });
  });
  get("example").addEventListener("click", function () {
    request("GET", "/api/rules/starter").then(function (data) {
      if (replaceText(data.text, data.file)) {
        say(state, "This is the example. Change it, then save it.");
        buttons();
      }
    }).catch(function (error) { say(state, error.message, "error"); });
  });
  get("download").addEventListener("click", function () {
    var a = el("a"); a.href = URL.createObjectURL(new Blob([saved], { type: "text/yaml" }));
    a.download = fileName; a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  });
  remove.addEventListener("click", function () {
    if (!window.confirm("Remove " + fileName + " from the analyser? Earlier runs keep their " +
                        "copy.")) { return; }
    request("DELETE", "/api/rules").then(function () { text.value = ""; load(null); })
      .catch(function (error) { say(state, error.message, "error"); });
  });

  function showTrial(trial) {
    clear(results);
    if (trial.problem) { say(results, trial.problem, "error"); return; }
    if (!trial.rules.length) { say(results, "The file has no own rules to try."); return; }
    var box = el("div", null, "scroll"), table = el("table"), head = el("tr");
    ["Rule", "Looked at", "Findings", "What it found in " + trial.file].forEach(function (name) {
      var cell = el("th", name); cell.scope = "col"; head.appendChild(cell);
    });
    table.appendChild(head);
    trial.rules.forEach(function (rule) {
      var row = el("tr"), found = el("td");
      row.appendChild(el("td", rule.id + ": " + rule.title));
      row.appendChild(el("td", rule.lookedAt));
      row.appendChild(el("td", rule.findings, rule.findings ? rule.severity : ""));
      rule.notes.forEach(function (note) { found.appendChild(el("p", "Note: " + note, "muted")); });
      if (rule.shown.length) {
        var list = el("ul", null, "files");
        rule.shown.forEach(function (item) {
          list.appendChild(el("li", item.message + (item.line ? " (line " + item.line + ")" : "")));
        });
        found.appendChild(list);
      }
      if (rule.findings > rule.shown.length) {
        found.appendChild(el("p", "and " + (rule.findings - rule.shown.length) + " more"));
      }
      row.appendChild(found);
      table.appendChild(row);
    });
    box.appendChild(table); results.appendChild(box);
  }
  tryIt.addEventListener("click", function () {
    var file = drawing.files[0];
    clear(results);
    (dirty() ? store() : Promise.resolve()).then(function () {
      busy = true; buttons();
      say(results, "Trying the rules on " + file.name + " …");
      return request("POST", "/api/rules/try", file, file.name).then(showTrial)
        .catch(function (error) { say(results, error.message, "error"); })
        .then(function () { busy = false; buttons(); });
    }).catch(function () {
      say(results, "Correct the mistakes in the rule file first.", "error");
    });
  });

  function search() {
    var wanted = get("search").value.trim().toLowerCase(), box = get("names");
    clear(box);
    if (!names || wanted.length < 2) { return; }
    [["classes", "Classes, for for_each and to"], ["properties", "Properties"],
     ["links", "Links"]].forEach(function (group) {
      var all = Object.keys(names[group[0]]).filter(function (name) {
        return name.toLowerCase().indexOf(wanted) >= 0;
      });
      if (!all.length) { return; }
      box.appendChild(el("h3", group[1] + " (" + all.length + ")"));
      var list = el("ul");
      all.slice(0, 40).forEach(function (name) {
        var item = el("li"); item.appendChild(el("code", name));
        var note = names[group[0]][name];
        if (note) { item.appendChild(el("span", " " + note, "muted")); }
        list.appendChild(item);
      });
      if (all.length > 40) { list.appendChild(el("li", "and more; type more letters", "muted")); }
      box.appendChild(list);
    });
    if (!box.firstChild) { say(box, "No name contains this text.", "muted"); }
  }
  get("search").addEventListener("input", search);
  window.addEventListener("beforeunload", function (event) {
    if (dirty() && text.value.trim()) { event.preventDefault(); }
  });

  request("GET", "/api/rules").then(function (data) { load(data.active); })
    .catch(function (error) { say(state, error.message, "error"); });
  request("GET", "/api/rules/names").then(function (data) { names = data; search(); });
}());
"""


def rules_page(token: str) -> Page:
    """The Rules page; ``token`` is the session token its requests carry."""
    body = (
        "<p><a href='/'>Back to the home screen</a></p>"
        "<section aria-labelledby='rules-title'><h2 id='rules-title'>Your own rules</h2>"
        "<p>Write what your drawings must follow, in the text below. Findings of your own rules "
        "are marked <b>own</b> in the report, apart from what DEXPI itself requires. A rule file "
        "is only read, never run as a program, so you can also use one from someone else.</p>"
        "<div class='row'><button id='example' type='button'>Start from the example</button>"
        "<input id='file' class='visually-hidden' type='file' accept='.yaml,.yml'>"
        "<label for='file' class='button'>Choose a rule file</label></div>"
        "<label class='above' for='text'>Rule file</label>"
        "<textarea id='text' class='code' rows='22' spellcheck='false' autocapitalize='off' "
        "autocomplete='off' wrap='off'></textarea>"
        "<div class='row'><button id='save' type='button' class='primary' disabled>Check and save"
        "</button><button id='download' type='button' hidden>Download</button>"
        "<button id='remove' type='button' class='danger' disabled>Remove</button>"
        "<span id='unsaved' class='muted' hidden>Unsaved changes</span></div>"
        "<div id='state' aria-live='polite'></div></section>"
        "<section aria-labelledby='try-title'><h2 id='try-title'>Try the rules on a drawing</h2>"
        "<p class='muted'>Shows what each rule looked at and found. Nothing is kept.</p>"
        "<div class='row'><input id='drawing' class='visually-hidden' type='file' "
        "accept='.xml,.XML'><label for='drawing' class='button'>Choose a drawing</label>"
        "<span id='drawing-name'></span>"
        "<button id='try' type='button' class='primary' disabled>Try the rules</button></div>"
        "<div id='results' aria-live='polite'></div></section>"
        "<section aria-labelledby='names-title'><h2 id='names-title'>Find a name</h2>"
        "<div class='row'><label for='search'>Class, property or link</label>"
        "<input id='search' type='search' placeholder='for example: nozzle'></div>"
        "<div id='names'></div></section>"
        "<noscript><p>This page needs JavaScript.</p></noscript>"
    )
    page, policy = document("Your own rules", body, script=_SCRIPT)
    meta = f"<meta name='dexpi-token' content='{html.escape(token, quote=True)}'>"
    return page.replace("{meta}", meta, 1), policy
