"""Local, self-contained HTML report for an impact map."""

import json

from repo_map.impact import ImpactReport

CONTEXT_LINES = 6

_STATUS_LABELS = {
    "added": "добавлено",
    "modified": "изменено",
    "removed": "удалено",
    "context": "вызывающий",
}

_TEMPLATE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>repo-map impact</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 0; color: #1b1f24; background: #f6f7f9; }}
  header {{ padding: 12px 20px; background: #fff; border-bottom: 1px solid #d0d7de; }}
  header h1 {{ margin: 0 0 6px; font-size: 18px; }}
  #revs {{ font-family: monospace; font-size: 12px; color: #57606a; }}
  #subject {{ margin-top: 4px; font-size: 14px; }}
  #depth-switch {{ margin-top: 8px; }}
  #depth-switch button {{ margin-right: 6px; padding: 4px 10px; cursor: pointer; }}
  #depth-switch button.active {{ background: #0969da; color: #fff; border-color: #0969da; }}
  main {{ display: flex; gap: 16px; padding: 16px 20px; align-items: flex-start; }}
  #map {{ flex: 1 1 45%; min-width: 0; background: #fff; border: 1px solid #d0d7de;
         border-radius: 6px; padding: 12px; }}
  #details {{ flex: 1 1 55%; min-width: 0; background: #fff; border: 1px solid #d0d7de;
              border-radius: 6px; padding: 12px; }}
  ul {{ list-style: none; margin: 0; padding: 0; }}
  .node-tree > li {{ margin-bottom: 6px; }}
  .node-children {{ margin: 6px 0 0 22px; padding-left: 10px;
                    border-left: 2px solid #d0d7de; }}
  .node-children > li {{ margin-bottom: 6px; }}
  .node-children > li:last-child {{ margin-bottom: 0; }}
  .node-btn {{ width: 100%; text-align: left; padding: 8px; border: 1px solid #d0d7de;
               border-radius: 6px; background: #fff; cursor: pointer; }}
  .node-btn:hover, .node-btn.selected {{ border-color: #0969da; background: #ddf4ff; }}
  .badge {{ display: inline-block; padding: 1px 6px; border-radius: 10px; font-size: 11px;
            font-weight: 600; margin-right: 6px; }}
  .badge.added {{ background: #1a7f37; color: #fff; }}
  .badge.modified {{ background: #bc4c00; color: #fff; }}
  .badge.removed {{ background: #cf222e; color: #fff; }}
  .badge.context {{ background: #57606a; color: #fff; }}
  .badge.rev {{ background: #eaeef2; color: #24292f; }}
  .badge.rev-head {{ background: #ddf4ff; color: #0969da; }}
  .badge.rev-base {{ background: #ffebe9; color: #cf222e; }}
  .qname {{ font-family: monospace; font-size: 13px; overflow-wrap: anywhere; }}
  .loc {{ font-size: 12px; color: #57606a; margin-top: 2px; }}
  #edge-list li {{ font-family: monospace; font-size: 12px; margin-bottom: 3px; }}
  pre {{ background: #f6f8fa; border: 1px solid #d0d7de; border-radius: 6px; padding: 8px;
         max-height: 50vh; box-sizing: border-box; overflow: auto;
         font-size: 12px; line-height: 1.45; }}
  .code-line {{ white-space: pre; }}
  .code-line.hit {{ background: #fff8c5; }}
  .code-line.call {{ background: #cce5ff; }}
  .code-num {{ display: inline-block; width: 4em; color: #8c959f; user-select: none; }}
  .field {{ font-size: 13px; margin: 4px 0; }}
  .field b {{ color: #57606a; font-weight: 600; }}
  #empty {{ padding: 24px 0; color: #57606a; }}
</style>
</head>
<body>
<header>
  <h1>repo-map impact</h1>
  <div id="revs"></div>
  <div id="subject"></div>
  <div id="depth-switch">
    Глубина:
    <button type="button" data-depth="1">1 шаг</button>
    <button type="button" data-depth="2">2 шага</button>
  </div>
</header>
<main>
  <section id="map">
    <div id="empty" hidden>Изменений в выбранном пакете нет.</div>
    <ul id="node-list" class="node-tree"></ul>
    <h2 style="font-size:14px">Связи</h2>
    <ul id="edge-list"></ul>
  </section>
  <section id="details"><p>Выберите узел на карте.</p></section>
</main>
<script id="impact-data" type="application/json">{payload}</script>
<script>
(function () {{
  var data = JSON.parse(document.getElementById("impact-data").textContent);
  var labels = {json_labels};
  var depth = 2;
  var selectedId = data.nodes.length ? data.nodes[0].id : null;
  var nodeById = {{}};
  data.nodes.forEach(function (n) {{ nodeById[n.id] = n; }});

  document.getElementById("revs").textContent =
    "BASE " + data.base + "   HEAD " + data.head;
  document.getElementById("subject").textContent =
    data.head_subject ? "HEAD: " + data.head_subject : "";

  function el(tag, text, className) {{
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }}

  function visibleNodes() {{
    return data.nodes.filter(function (n) {{ return n.depth <= depth; }});
  }}

  function renderMap() {{
    var nodes = visibleNodes();
    var visible = {{}};
    nodes.forEach(function (n) {{ visible[n.id] = true; }});
    var children = {{}};
    var attached = {{}};
    data.edges.forEach(function (e) {{
      var caller = nodeById[e.from];
      var callee = nodeById[e.to];
      if (!caller || !callee) return;
      if (!visible[e.from] || !visible[e.to]) return;
      if (caller.depth !== callee.depth + 1) return;
      (children[e.to] = children[e.to] || []).push(caller);
      attached[caller.id] = true;
    }});
    var order = {{}};
    nodes.forEach(function (n, i) {{ order[n.id] = i; }});
    Object.keys(children).forEach(function (key) {{
      children[key].sort(function (a, b) {{ return order[a.id] - order[b.id]; }});
    }});

    function makeItem(n) {{
      var li = el("li");
      var btn = el("button", null, "node-btn" + (n.id === selectedId ? " selected" : ""));
      btn.type = "button";
      btn.appendChild(el("span", labels[n.change] || n.change,
                         "badge " + n.change));
      btn.appendChild(el("span", n.revision.toUpperCase(),
                         "badge rev rev-" + n.revision));
      btn.appendChild(el("span", n.qualified_name, "qname"));
      btn.appendChild(el("div", n.kind + " · " + n.file + ":" + n.line, "loc"));
      btn.addEventListener("click", function () {{
        selectedId = n.id;
        renderMap();
        renderDetails();
      }});
      li.appendChild(btn);
      var kids = children[n.id] || [];
      if (kids.length) {{
        var childList = el("ul", null, "node-children");
        kids.forEach(function (child) {{ childList.appendChild(makeItem(child)); }});
        li.appendChild(childList);
      }}
      return li;
    }}

    var list = document.getElementById("node-list");
    list.replaceChildren();
    document.getElementById("empty").hidden = data.nodes.length !== 0;
    nodes
      .filter(function (n) {{ return n.depth === 0 || !attached[n.id]; }})
      .sort(function (a, b) {{ return order[a.id] - order[b.id]; }})
      .forEach(function (n) {{ list.appendChild(makeItem(n)); }});

    var edges = document.getElementById("edge-list");
    edges.replaceChildren();
    data.edges.forEach(function (e) {{
      if (!visible[e.from] || !visible[e.to]) return;
      var from = nodeById[e.from], to = nodeById[e.to];
      var li = el("li", (from ? from.qualified_name : e.from) + " -> " +
                        (to ? to.qualified_name : e.to));
      edges.appendChild(li);
    }});
  }}

  function revLabel(n) {{
    var commit = n.revision === "base" ? data.base : data.head;
    return n.revision.toUpperCase() + " " + commit;
  }}

  function renderDetails() {{
    var panel = document.getElementById("details");
    panel.replaceChildren();
    var n = nodeById[selectedId];
    if (!n) {{
      panel.appendChild(el("p", "Выберите узел на карте."));
      return;
    }}
    var label = revLabel(n);
    panel.appendChild(el("h2", n.qualified_name, "qname"));
    var fields = [
      ["Статус", labels[n.change] || n.change],
      ["Вид", n.kind],
      ["Ревизия", label],
      ["Файл", n.file],
      ["Строка определения", String(n.line)]
    ];
    fields.forEach(function (pair) {{
      var div = el("div", null, "field");
      div.appendChild(el("b", pair[0] + ": "));
      div.appendChild(document.createTextNode(pair[1]));
      panel.appendChild(div);
    }});
    var snippetNote = "Строка фрагмента: " + n.snippet.line;
    if (n.snippet.line !== n.line) {{
      snippetNote += " (отличается от строки определения " + n.line + ")";
    }} else {{
      snippetNote += " (совпадает со строкой определения)";
    }}
    snippetNote += " · " + label;
    panel.appendChild(el("div", snippetNote, "field"));
    var lines = n.source || n.context || [];
    var blockName = n.source ? "Полный исходник" : "Окружающий контекст";
    panel.appendChild(el("div", blockName + ": " + label, "field fragment-rev"));
    var pre = el("pre");
    var seen = false;
    var callLines = n.call_lines || [];
    lines.forEach(function (item) {{
      var cls = "code-line";
      if (item.line === n.snippet.line) cls += " hit";
      if (callLines.indexOf(item.line) !== -1) cls += " call";
      var row = el("div", null, cls);
      row.appendChild(el("span", String(item.line).padStart(4, " "), "code-num"));
      row.appendChild(document.createTextNode(item.text));
      if (item.line === n.snippet.line) seen = true;
      pre.appendChild(row);
    }});
    if (!seen) {{
      var row = el("div", null, "code-line hit");
      row.appendChild(el("span", String(n.snippet.line).padStart(4, " "), "code-num"));
      row.appendChild(document.createTextNode(n.snippet.text));
      pre.appendChild(row);
    }}
    panel.appendChild(pre);
  }}

  document.querySelectorAll("#depth-switch button").forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      depth = Number(btn.getAttribute("data-depth"));
      document.querySelectorAll("#depth-switch button").forEach(function (b) {{
        b.classList.toggle("active", Number(b.getAttribute("data-depth")) === depth);
      }});
      renderMap();
    }});
  }});

  document.querySelector('#depth-switch button[data-depth="2"]').classList.add("active");
  renderMap();
  renderDetails();
}})();
</script>
</body>
</html>
"""


def _payload(report: ImpactReport) -> str:
    revisions = {"base": report.base, "head": report.head}
    node_by_id = {node.id: node for node in report.nodes}
    higher_targets: dict[str, set[str]] = {}
    for edge in report.edges:
        caller = node_by_id[edge["from"]]
        callee = node_by_id[edge["to"]]
        if callee.depth < caller.depth:
            higher_targets.setdefault(caller.id, set()).add(callee.qualified_name)
    sites: dict[tuple[str, str, str], set[int]] = {}
    for revision_name, revision in (("base", report.base), ("head", report.head)):
        for site in revision.index.all_call_sites():
            if site.resolution == "internal" and site.target:
                sites.setdefault((revision_name, site.scope, site.target), set()).add(site.line)
    nodes = []
    for node in report.nodes:
        revision = revisions[node.revision]
        lines = revision.file_lines(node.file)
        start = max(1, node.snippet_line - CONTEXT_LINES)
        end = min(len(lines), node.snippet_line + CONTEXT_LINES)
        context = [{"line": n, "text": lines[n - 1]} for n in range(start, end + 1)]
        entry = node.json()
        entry["context"] = context
        if node.depth > 0 and node.kind != "module" and node.end_line >= node.start_line > 0:
            start = max(1, node.start_line)
            end = min(len(lines), node.end_line)
            entry["source"] = [{"line": n, "text": lines[n - 1]} for n in range(start, end + 1)]
        call_lines = sorted(
            {
                line
                for target in higher_targets.get(node.id, ())
                for line in sites.get((node.revision, node.qualified_name, target), ())
            }
        )
        if call_lines:
            entry["call_lines"] = call_lines
        nodes.append(entry)
    payload = {
        "base": report.base.commit,
        "head": report.head.commit,
        "head_subject": report.subject,
        "nodes": nodes,
        "edges": report.edges,
    }
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def render_report(report: ImpactReport) -> str:
    return _TEMPLATE.format(
        payload=_payload(report),
        json_labels=json.dumps(_STATUS_LABELS, ensure_ascii=False),
    )
