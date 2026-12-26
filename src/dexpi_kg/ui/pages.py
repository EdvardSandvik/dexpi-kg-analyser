"""The pages of the local user interface: the home screen, the run page and the error page.

Every page is self-contained: inline style and script, nothing from the network. Text from a run
(file names, messages) is escaped with :func:`html.escape` on the server, as in ``report.html``,
and set with ``textContent`` in the browser. The session token is handed out in a ``meta``
element of the home page; the scripts never build markup from strings.
"""

from __future__ import annotations

import html
from collections.abc import Mapping, Sequence
from typing import Any

from dexpi_kg import __version__
from dexpi_kg.ui.security import content_security_policy, inline_script_hashes, style_hash

__all__ = ["Page", "document", "error_page", "home_page", "run_page"]

#: Rendered markup and the ``Content-Security-Policy`` that goes with it.
Page = tuple[str, str]

#: The rule packs offered on the home screen; the server accepts every pack.
OFFERED_PACKS = (
    ("default", "default: the rules for every drawing"),
    ("full", "full: every implemented rule"),
)

_STYLE = """
:root{color-scheme:light dark;--fg:#1d1d1f;--muted:#5f6368;--bg:#fafafa;--panel:#fff;
--line:#d0d4d9;--accent:#1f5fae;--critical:#b3261e;--important:#b26a00;--minor:#2e6b30}
@media (prefers-color-scheme:dark){:root{--fg:#e8eaed;--muted:#a0a4a8;--bg:#17181a;
--panel:#202124;--line:#3c4043;--accent:#8ab4f8;--critical:#f28b82;--important:#fdd663;
--minor:#81c995}}
*{box-sizing:border-box}
body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--fg);
background:var(--bg)}
header{padding:16px 24px;border-bottom:1px solid var(--line);background:var(--panel)}
header h1{margin:0;font-size:20px}
header p{margin:2px 0 0;color:var(--muted)}
main{max-width:1100px;margin:0 auto;padding:16px 24px}
main.wide{max-width:none}
section{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:16px;
margin-bottom:16px}
h2{margin:0 0 12px;font-size:17px}
a{color:var(--accent)}
#drop{border:2px dashed var(--line);border-radius:8px;padding:24px;text-align:center}
#drop.over{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 8%,transparent)}
#drop p{margin:0 0 8px}
.visually-hidden{position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;
clip:rect(0 0 0 0);white-space:nowrap;border:0}
label.button{display:inline-block;cursor:pointer;padding:6px 14px;border-radius:6px;
border:1px solid var(--accent);color:var(--accent);background:var(--panel)}
#picker:focus-visible+label.button{outline:3px solid var(--accent);outline-offset:2px}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
progress{width:min(420px,100%);height:10px;vertical-align:middle}
.scroll{overflow-x:auto}
.status-finished{color:var(--minor)}.status-failed,.status-interrupted,.status-unreadable{
color:var(--critical)}
button.danger{color:var(--critical);border-color:var(--critical);padding:2px 10px}
.row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-top:12px}
button,select{font:inherit;padding:6px 14px;border-radius:6px;border:1px solid var(--line);
background:var(--panel);color:var(--fg)}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
button:disabled{opacity:.5}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;color:var(--muted)}
.muted{color:var(--muted)}
.error{color:var(--critical)}
.critical{color:var(--critical)}.important{color:var(--important)}.minor{color:var(--minor)}
ul.files{margin:0;padding-left:18px}
ul.files:empty{display:none}
#chosen{display:inline-block;text-align:left;margin-top:8px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font-size:13px}
table.facts th{width:11em}
table.facts td,table.facts th{padding:4px 8px}
details{margin-top:12px}
summary{cursor:pointer;font-weight:600}
#file:focus-visible+label.button,#drawing:focus-visible+label.button{outline:3px solid
var(--accent);outline-offset:2px}
label.above{display:block;margin:12px 0 4px;font-weight:600}
textarea.code{width:100%;font:13px/1.5 ui-monospace,Menlo,Consolas,monospace;color:var(--fg);
background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px;resize:vertical}
input[type=search]{font:inherit;padding:6px 10px;border-radius:6px;border:1px solid var(--line);
background:var(--panel);color:var(--fg);min-width:16em}
button.link{border:0;background:none;padding:0;color:var(--accent);text-decoration:underline;
cursor:pointer}
h3{margin:12px 0 4px;font-size:15px}
[hidden]{display:none!important}
nav.pages{display:flex;flex-wrap:wrap;gap:8px 16px;margin-bottom:8px}
iframe{width:100%;height:78vh;border:1px solid var(--line);border-radius:8px;background:#fff}
"""

_HOME_SCRIPT = r"""
(function () {
  "use strict";
  var token = document.querySelector("meta[name='dexpi-token']").content;
  var limit = Number(document.body.dataset.maxUpload);
  var picker = document.getElementById("picker");
  var drop = document.getElementById("drop");
  var chosen = document.getElementById("chosen");
  var start = document.getElementById("start");
  var pack = document.getElementById("pack");
  var mine = document.getElementById("mine");
  var progress = document.getElementById("progress");
  var files = [];
  var busy = false;

  function el(tag, text, cls) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) { node.textContent = String(text); }
    if (cls) { node.className = cls; }
    return node;
  }
  function link(href, text) { var a = el("a", text); a.href = href; return a; }
  function clear(node) { while (node.firstChild) { node.removeChild(node.firstChild); } }
  function say(text, cls) {
    clear(progress);
    var p = el("p", text, cls);
    if (cls === "error") { p.setAttribute("role", "alert"); }
    progress.appendChild(p);
  }
  function working(text, since) {
    clear(progress);
    var p = el("p", text + (since ? " (" + Math.round((Date.now() - since) / 1000) + " s)" : ""));
    var bar = el("progress"); bar.setAttribute("aria-label", text);
    p.appendChild(document.createTextNode(" ")); p.appendChild(bar);
    progress.appendChild(p);
  }
  function size(bytes) {
    return bytes < 1048576 ? Math.ceil(bytes / 1024) + " kB"
      : (bytes / 1048576).toFixed(1) + " MB";
  }

  function choose(list) {
    files = Array.prototype.slice.call(list);
    clear(chosen);
    var bad = files.filter(function (f) { return !/\.xml$/i.test(f.name); });
    var total = files.reduce(function (s, f) { return s + f.size; }, 0);
    files.forEach(function (f) {
      chosen.appendChild(el("li", f.name + " (" + size(f.size) + ")"));
    });
    if (bad.length) {
      say("Only DEXPI files ending in .xml can be analysed: " +
          bad.map(function (f) { return f.name; }).join(", "), "error");
    } else if (total > limit) {
      say("The files are larger than the upload limit of " +
          Math.round(limit / 1048576) + " MB together.", "error");
    } else { clear(progress); }
    start.disabled = busy || !files.length || bad.length > 0 || total > limit;
  }

  picker.addEventListener("change", function () { choose(picker.files); });
  drop.addEventListener("dragover", function (e) {
    e.preventDefault(); drop.classList.add("over");
  });
  drop.addEventListener("dragleave", function () { drop.classList.remove("over"); });
  drop.addEventListener("drop", function (e) {
    e.preventDefault(); drop.classList.remove("over"); choose(e.dataTransfer.files);
  });

  function request(method, url, body, headers) {
    var options = { method: method, headers: headers || {}, credentials: "same-origin" };
    if (body !== undefined) { options.body = body; }
    return fetch(url, options).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (!response.ok) {
          throw new Error(data.error || ("The server answered " + response.status + "."));
        }
        return data;
      });
    });
  }

  function showRun(run) {
    clear(progress);
    var status = run.status === "finished"
      ? "Finished with exit status " + run.exitCode + "."
      : "Status: " + run.status + ".";
    progress.appendChild(el("p", status));
    if (run.errors) { progress.appendChild(el("pre", run.errors, "error")); }
    var nav = el("nav", null, "pages");
    nav.appendChild(link("/runs/" + run.id + "/", "Open the run page"));
    (run.pages || []).forEach(function (page) {
      nav.appendChild(link("/runs/" + run.id + "/out/" + page, page));
    });
    progress.appendChild(nav);
  }

  function done() { busy = false; start.disabled = !files.length; loadRuns(); }

  function poll(id, since) {
    request("GET", "/api/runs/" + encodeURIComponent(id)).then(function (run) {
      if (run.status === "uploading" || run.status === "running") {
        working("Analysing " + run.files.join(", "), since);
        setTimeout(function () { poll(id, since); }, 700);
      } else {
        showRun(run); done();
      }
    }).catch(function (error) { say(error.message, "error"); done(); });
  }

  start.addEventListener("click", function () {
    if (!files.length || busy) { return; }
    busy = true;
    start.disabled = true;
    var since = Date.now();
    working("Uploading " + files.length + " file(s)", 0);
    var described = files.map(function (f) { return { name: f.name, size: f.size }; });
    request("POST", "/api/runs", new Blob(files), {
      "Content-Type": "application/octet-stream",
      "X-Dexpi-Token": token,
      "X-Dexpi-Pack": pack.value,
      "X-Dexpi-My-Rules": mine && mine.checked ? "yes" : "no",
      "X-Dexpi-Files": encodeURIComponent(JSON.stringify(described))
    }).then(function (run) { loadRuns(); poll(run.id, since); })
      .catch(function (error) {
        say("The upload was refused: " + error.message, "error"); done();
      });
  });

  function counts(run) {
    var cell = el("td");
    if (!run.counts) { cell.appendChild(el("span", "none", "muted")); return cell; }
    cell.appendChild(el("span", run.counts.total + " total: "));
    ["critical", "important", "minor"].forEach(function (s, i) {
      cell.appendChild(el("span", (i ? ", " : "") + s + " " + (run.counts[s] || 0),
                          run.counts[s] ? s : "muted"));
    });
    return cell;
  }

  function loadRuns() {
    var body = document.getElementById("runs");
    request("GET", "/api/runs").then(function (data) {
      clear(body);
      if (!data.runs.length) {
        var row = el("tr"); var cell = el("td", "No runs yet.", "muted"); cell.colSpan = 6;
        row.appendChild(cell); body.appendChild(row); return;
      }
      data.runs.forEach(function (run) {
        var row = el("tr");
        row.appendChild(el("td", (run.started || run.created || "")
          .replace("T", " ").replace("Z", "")));
        var names = el("td"); var list = el("ul", null, "files");
        (run.files || []).forEach(function (f) { list.appendChild(el("li", f)); });
        names.appendChild(list); row.appendChild(names);
        row.appendChild(el("td", (run.pack || "") + (run.myRules ? " + " + run.myRules : "")));
        row.appendChild(el("td", run.status === "finished"
          ? "finished, exit status " + run.exitCode : run.status, "status-" + run.status));
        row.appendChild(counts(run));
        var names = (run.files || []).join(", ");
        var actions = el("td");
        var open = link("/runs/" + run.id + "/", "Open");
        open.setAttribute("aria-label", "Open the run of " + names);
        actions.appendChild(open);
        actions.appendChild(document.createTextNode(" "));
        var remove = el("button", "Delete", "danger");
        remove.type = "button";
        remove.setAttribute("aria-label", "Delete the run of " + names);
        if (run.status === "uploading" || run.status === "running") { remove.disabled = true; }
        remove.addEventListener("click", function () {
          if (!window.confirm("Delete the run of " + names + " and all its files?")) { return; }
          remove.disabled = true;
          request("DELETE", "/api/runs/" + encodeURIComponent(run.id), undefined,
                  { "X-Dexpi-Token": token }).then(function () {
            say("Deleted the run of " + names + ".");
            loadRuns();
          }).catch(function (error) {
            remove.disabled = false; say("Not deleted: " + error.message, "error");
          });
        });
        actions.appendChild(remove);
        row.appendChild(actions);
        body.appendChild(row);
      });
    }).catch(function (error) { say(error.message, "error"); });
  }
  loadRuns();
}());
"""

_RUN_SCRIPT = r"""
(function () {
  "use strict";
  var id = document.body.dataset.run;
  var status = document.body.dataset.status;
  if (status !== "uploading" && status !== "running") { return; }
  function poll() {
    fetch("/api/runs/" + encodeURIComponent(id), { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (run) {
        if (run.status !== status) { window.location.reload(); }
        else { setTimeout(poll, 700); }
      }).catch(function () { setTimeout(poll, 2000); });
  }
  setTimeout(poll, 700);
}());
"""


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def document(
    title: str, body: str, *, body_attributes: str = "", script: str = "", wide: bool = False
) -> Page:
    """A whole page. The caller replaces the text ``{meta}`` in its head."""
    scripts = f"<script>{script}</script>" if script else ""
    page = (
        "<!DOCTYPE html>\n<html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{_e(title)}</title><style>{_STYLE}</style>"
        "{meta}</head>"
        f"<body{body_attributes}>\n<header><h1>DEXPI knowledge graph analyser</h1>"
        f"<p>Local user interface, version {_e(__version__)}. Nothing leaves this computer.</p>"
        f"</header>\n<main{' class=wide' if wide else ''}>{body}</main>\n{scripts}</body></html>\n"
    )
    policy = content_security_policy(
        inline_script_hashes(page), style_hashes=(style_hash(_STYLE),), frame_ancestors="'none'"
    )
    return page, policy


def home_page(token: str, max_upload_bytes: int, my_rules: str | None = None) -> Page:
    """The home screen: choose files and a rule pack, start the analysis, see earlier runs.

    ``my_rules`` is the name of the user's rule file; new analyses use it unless it is unticked.
    """
    own = (
        f"<label><input id='mine' type='checkbox' checked> Also use my rules ({_e(my_rules)})"
        "</label><a href='/rules'>Change my rules</a>"
        if my_rules is not None
        else "<a href='/rules'>Add your own rules</a>"
    )
    options = "".join(
        f"<option value='{_e(value)}'>{_e(label)}</option>" for value, label in OFFERED_PACKS
    )
    body = (
        "<section aria-labelledby='analyse-title'><h2 id='analyse-title'>Analyse DEXPI files</h2>"
        "<div id='drop'><p>Drop DEXPI files (.xml) here, or choose them.</p>"
        "<input id='picker' class='visually-hidden' type='file' multiple accept='.xml,.XML'>"
        "<label for='picker' class='button'>Choose DEXPI files</label>"
        "<div><ul id='chosen' class='files' aria-label='Chosen files'></ul></div></div>"
        "<div class='row'><label for='pack'>Rule pack</label>"
        f"<select id='pack'>{options}</select>{own}"
        "<button id='start' type='button' class='primary' disabled>Start the analysis</button>"
        f"<span class='muted'>Upload limit: {max_upload_bytes // (1024 * 1024)} MB.</span></div>"
        "<div id='progress' aria-live='polite'></div></section>"
        "<section aria-labelledby='runs-title'><h2 id='runs-title'>Earlier runs</h2>"
        "<p class='muted'>Stored in the working folder of this server. Deleting a run removes "
        "its uploaded files and outputs.</p>"
        "<div class='scroll'><table><thead><tr><th scope='col'>Date (UTC)</th>"
        "<th scope='col'>Files</th><th scope='col'>Rule pack</th><th scope='col'>Status</th>"
        "<th scope='col'>Findings</th><th scope='col'><span class='muted'>Actions</span></th>"
        "</tr></thead><tbody id='runs'></tbody></table></div>"
        "<noscript><p>The home screen needs JavaScript.</p></noscript></section>"
    )
    page, policy = document(
        "DEXPI knowledge graph analyser",
        body,
        body_attributes=f" data-max-upload='{int(max_upload_bytes)}'",
        script=_HOME_SCRIPT,
    )
    meta = f"<meta name='dexpi-token' content='{_e(token)}'>"
    return page.replace("{meta}", meta, 1), policy


def _counts_text(counts: Mapping[str, Any] | None) -> str:
    if not counts:
        return "<span class='muted'>none</span>"
    parts = [
        f"<span class='{severity}'>{_e(severity)} {_e(counts.get(severity, 0))}</span>"
        for severity in ("critical", "important", "minor")
    ]
    return f"{_e(counts.get('total', 0))} in total: " + ", ".join(parts)


def _page_links(run_id: str, pages: Sequence[str]) -> str:
    links = []
    for page in pages:
        href = f"out/{_e(page)}"
        links.append(
            f"<a href='{href}' target='viewer'>{_e(page)}</a> "
            f"<a class='muted' href='{href}' target='_blank' rel='noopener'>(new tab)</a>"
        )
    return "<nav class='pages'>" + "".join(f"<span>{link}</span>" for link in links) + "</nav>"


def run_page(record: Mapping[str, Any]) -> Page:
    """The page of one run: its facts, the analyser's messages, and its pages in a frame."""
    run_id = str(record["id"])
    status = str(record.get("status", "unknown"))
    pages: Sequence[str] = record.get("pages", [])
    outputs: Sequence[str] = record.get("outputs", [])
    files = "".join(f"<li>{_e(name)}</li>" for name in record.get("files", []))
    if status == "finished":
        state = f"finished with exit status {_e(record.get('exitCode'))}"
    else:
        state = _e(status)
    rows = (
        ("Files", f"<ul class='files'>{files}</ul>"),
        ("Rule pack", _e(record.get("pack", ""))),
        *((("My rules", _e(record["myRules"])),) if record.get("myRules") else ()),
        ("Status", state),
        ("Findings", _counts_text(record.get("counts"))),
        ("Started (UTC)", _e(record.get("started", ""))),
        ("Finished (UTC)", _e(record.get("finished", ""))),
        ("Analyser version", _e(record.get("analyserVersion", ""))),
    )
    facts = (
        "<table class='facts'>"
        + "".join(f"<tr><th scope='row'>{name}</th><td>{cell}</td></tr>" for name, cell in rows)
        + "</table>"
    )
    messages = ""
    if record.get("messages") or record.get("errors"):
        failed = bool(record.get("errors")) or record.get("exitCode") not in (0, None) or not pages
        messages = (
            f"<details{' open' if failed else ''}><summary>Messages of the analyser</summary>"
            f"<pre>{_e(record.get('messages', ''))}</pre>"
            f"<pre class='error'>{_e(record.get('errors', ''))}</pre></details>"
        )
    if pages:
        viewer = (
            "<section><h2>Pages</h2>"
            + _page_links(run_id, pages)
            + f"<iframe name='viewer' title='Page of the run' src='out/{_e(pages[0])}'></iframe>"
            "</section>"
        )
    elif status in ("uploading", "running"):
        viewer = "<section><p>The analysis is running; this page updates itself.</p></section>"
    else:
        viewer = "<section><p class='muted'>This run wrote no pages.</p></section>"
    downloads = ""
    if outputs:
        downloads = (
            "<section><h2>Other output files</h2><ul class='files'>"
            + "".join(f"<li><a href='out/{_e(path)}'>{_e(path)}</a></li>" for path in outputs)
            + "</ul></section>"
        )
    body = (
        "<p><a href='/'>Back to the home screen</a></p>"
        f"<section><h2>Run {_e(run_id)}</h2>{facts}{messages}</section>{viewer}{downloads}"
    )
    page, policy = document(
        f"Run {run_id}",
        body,
        body_attributes=f" data-run='{_e(run_id)}' data-status='{_e(status)}'",
        script=_RUN_SCRIPT,
        wide=True,
    )
    return page.replace("{meta}", "", 1), policy


def error_page(status: int, message: str) -> Page:
    """A short page for a refused or failed request."""
    body = (
        f"<section><h2>Error {int(status)}</h2><p class='error'>{_e(message)}</p>"
        "<p><a href='/'>Back to the home screen</a></p></section>"
    )
    page, policy = document(f"Error {int(status)}", body)
    return page.replace("{meta}", "", 1), policy
