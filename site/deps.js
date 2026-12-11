// The short line above the chart, plus the long explanation hidden behind a "How to read this chart" toggle.
function setDepsCaption(cap, short, longText) {
  const old = $("depshelp");
  if (old) old.remove();
  cap.textContent = short;
  if (!longText) return;
  const help = el("details", "muted");
  help.id = "depshelp";
  help.append(el("summary", "", "How to read this chart"), el("p", "", longText));
  cap.after(help);
}

// Architecture flowchart: folders are dots, an arrow means "files in this folder import files in that folder".
function drawDeps() {
  const box = $("deps");
  const cap = $("depscap");
  box.textContent = "";

  // 1. is there any import data to draw?
  if (!data.imports) {
    setDepsCaption(cap, "", "");
    box.appendChild(el("p", "muted", "This result has no import data. Re-run the export (or restart the analysis server)."));
    return;
  }
  const support = data.import_support || {};
  const langText = Object.keys(support).map(k => {
    const s = support[k];
    let t = k + ": " + s.files + " files, " + s.links + " links";
    if (s.local) t += ", " + Math.round(100 * s.resolved / s.local) + "% of the imports inside the project matched to a file";
    return t;
  }).join("; ");
  const weak = Object.keys(support).filter(k => support[k].local >= 20 && support[k].resolved / support[k].local < 0.8);
  const shortBase = "Arrows point from a folder to the folders it imports from. Hover a dot to see only its arrows.";
  const baseText = "Each dot is a folder (or a file). An arrow points from the folder that imports to the folder it imports from. " +
    "A thicker arrow means more files import across it. This is approximate: it only reads import lines, " +
    "and only for Python, JavaScript/TypeScript, Go, Rust, C/C++ and Java/Kotlin. Imports that cannot be matched to a file " +
    "in the project (generated code, unusual setups) are missing; the percentage says how many were matched. " +
    (support.Go ? "In Go an import means a whole folder, so its arrow points at one file of that folder. " : "") +
    "Hover a dot to see only its arrows: blue arrows go to the files it imports, green arrows come from the files that import it.";
  if (!data.imports.length) {
    setDepsCaption(cap, shortBase, baseText);
    box.appendChild(el("p", "muted", "No import lines were recognised in this project, so there are no arrows to draw " +
      "(the language may not be supported yet)."));
    return;
  }

  // 2. ignore test, demo and sample files (they import the code, which would drown out the real structure)
  const demoDir = /(^|\/)(playgrounds?|samples?|integration|fixtures?|e2e|demos?|benchmarks?|bench)(\/|$)/i;
  const testFile = new Set(data.files.filter(f => f.is_test).map(f => f.path));
  const left = p => testFile.has(p) || demoDir.test(p);
  const pairs = data.imports.filter(([a, b]) => !left(a) && !left(b));
  const MAX_DOTS = 16;
  if (!pairs.length) {
    setDepsCaption(cap, shortBase, baseText);
    box.appendChild(el("p", "muted", "Only test, demo or sample files import each other here, so there are no arrows to draw."));
    return;
  }
  const paths = new Set();
  pairs.forEach(([a, b]) => { paths.add(a); paths.add(b); });

  // 3. group files into folders. Start with the top-level folders, then keep splitting the biggest folder
  //    into its sub-folders while there are fewer than 8 dots or it holds over 30% of all files (never more than 24 dots).
  //    If one flat folder is left (fewer than 3 dots), draw single files instead.
  const folderOf = (p, depth) => {
    const dirs = p.split("/").slice(0, -1);
    return dirs.length ? dirs.slice(0, depth).join("/") : "(top level)";
  };
  const keyOf = new Map();                       // file path -> the folder (dot) it belongs to
  for (const p of paths) keyOf.set(p, folderOf(p, 1));
  const stuck = new Set();                       // folders that cannot be split further
  for (let round = 0; round < 30; round++) {
    const size = new Map();
    for (const k of keyOf.values()) size.set(k, (size.get(k) || 0) + 1);
    const big = [...size.entries()].filter(([k]) => !stuck.has(k)).sort((a, b) => b[1] - a[1])[0];
    if (!big || (size.size >= 8 && big[1] < paths.size * 0.3)) break;
    const members = [...paths].filter(p => keyOf.get(p) === big[0]);
    let split = null;
    for (let d = 2; d <= 8 && !split; d++) {
      const keys = new Map(members.map(p => [p, folderOf(p, d)]));
      if (new Set(keys.values()).size >= 2) split = keys;
    }
    if (!split || size.size - 1 + new Set(split.values()).size > 24) { stuck.add(big[0]); continue; }
    split.forEach((k, p) => keyOf.set(p, k));
  }
  const fileMode = new Set(keyOf.values()).size < 3;
  const groupOf = fileMode ? (p => p) : (p => keyOf.get(p));

  // 4. count files and changes per dot, and imports between dots
  const churnOf = new Map(data.files.map(f => [f.path, f.churn]));
  const groups = new Map();
  for (const p of paths) {
    const g = groupOf(p);
    if (!groups.has(g)) groups.set(g, { name: g, files: 0, churn: 0, links: 0 });
    const x = groups.get(g);
    x.files++; x.churn += churnOf.get(p) || 0;
  }
  let nodes = [...groups.values()];
  if (fileMode) {
    for (const [a, b] of pairs) {
      if (groupOf(a) !== groupOf(b)) { groups.get(groupOf(a)).links++; groups.get(groupOf(b)).links++; }
    }
  }
  const trimmed = nodes.length > MAX_DOTS;
  if (trimmed) nodes = nodes.sort((a, b) => fileMode ? b.links - a.links : b.files - a.files).slice(0, MAX_DOTS);
  const keep = new Set(nodes.map(n => n.name));
  nodes.sort((a, b) => a.name.localeCompare(b.name));   // neighbours in the ring share a name start

  const counts = new Map();
  for (const [a, b] of pairs) {
    const ga = groupOf(a), gb = groupOf(b);
    if (ga === gb || !keep.has(ga) || !keep.has(gb)) continue;
    const key = ga + "\u0000" + gb;
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const links = [...counts.entries()].map(([key, n]) => {
    const [a, b] = key.split("\u0000");
    return { a, b, n };
  });

  setDepsCaption(cap,
    shortBase + " Found: " + langText + "." +
      (weak.length ? " Warning: only part of the " + weak.join(" and ") + " imports could be matched to files, so this chart is incomplete." : ""),
    baseText + " Test, demo and sample files are left out. " +
      (fileMode ? "All the code sits in one folder, so each dot is a single file" + (trimmed ? " (only the " + MAX_DOTS + " most connected are shown)" : "") + "."
        : "Big folders are split into their sub-folders so the dots stay readable" +
          (trimmed ? " (only the " + MAX_DOTS + " biggest are shown)" : "") + "."));

  if (!links.length) {
    box.appendChild(el("p", "muted", "Imports were found, but they all stay inside the same folder, so there are no arrows between folders."));
    return;
  }

  // 4. draw: dots on a ring, curved arrows between them
  const w = Math.max(box.clientWidth - 20, 800), h = 560;
  const cx = w / 2, cy = h / 2, R = Math.min(w / 2 - 200, h / 2 - 40);
  const maxFiles = d3.max(nodes, n => n.files) || 1;
  const maxChurn = d3.max(nodes, n => n.churn) || 1;
  const maxLink = d3.max(links, l => l.n) || 1;
  const heat = d3.scaleSequentialSqrt(d3.interpolateOranges).domain([0, maxChurn]);
  const rad = n => 6 + 14 * Math.sqrt(n.files / maxFiles);
  nodes.forEach((n, i) => {
    const ang = (i / nodes.length) * 2 * Math.PI - Math.PI / 2;
    n.x = cx + R * Math.cos(ang);
    n.y = cy + R * Math.sin(ang);
    n.ang = ang;
  });
  const byName = new Map(nodes.map(n => [n.name, n]));

  // a point `dist` pixels from a, heading toward b
  const toward = (a, b, dist) => {
    const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
    return { x: a.x + dx / len * dist, y: a.y + dy / len * dist };
  };

  const svg = d3.select(box).append("svg").attr("width", w).attr("height", h);
  const defs = svg.append("defs");
  const addHead = (id, color) => defs.append("marker").attr("id", id)
    .attr("viewBox", "0 0 8 8").attr("refX", 7).attr("refY", 4)
    .attr("markerWidth", 8).attr("markerHeight", 8).attr("markerUnits", "userSpaceOnUse").attr("orient", "auto")
    .append("path").attr("d", "M0,0 L8,4 L0,8 z").style("fill", color);
  addHead("arrowhead", "var(--muted)");
  addHead("arrow-out", "var(--accent)");   // used while hovering: what the hovered file imports
  addHead("arrow-in", "var(--A)");         // used while hovering: who imports the hovered file

  const edgeSel = svg.append("g").selectAll("path").data(links).join("path").attr("class", "dedge")
    .attr("stroke-width", l => 1 + 3 * Math.sqrt(l.n / maxLink))
    .attr("marker-end", "url(#arrowhead)")
    .attr("d", l => {
      const p = byName.get(l.a), q = byName.get(l.b);
      // control point: halfway, pulled toward the middle, pushed sideways so A>B and B>A do not overlap
      const mx = (p.x + q.x) / 2, my = (p.y + q.y) / 2;
      const dx = q.x - p.x, dy = q.y - p.y, len = Math.hypot(dx, dy) || 1;
      const c = { x: cx + (mx - cx) * 0.35 - dy / len * 18, y: cy + (my - cy) * 0.35 + dx / len * 18 };
      const s = toward(p, c, rad(p)), e = toward(q, c, rad(q) + 3);
      return "M" + s.x + "," + s.y + " Q" + c.x + "," + c.y + " " + e.x + "," + e.y;
    });
  edgeSel.append("title").text(l => l.a + "  \u2192  " + l.b + ": " + l.n + " import" + (l.n > 1 ? "s" : ""));

  const dot = svg.append("g").selectAll("g").data(nodes).join("g")
    .attr("transform", n => "translate(" + n.x + "," + n.y + ")");
  dot.append("circle").attr("class", "anode").attr("r", rad)
    .attr("fill", n => n.churn ? heat(n.churn) : "var(--muted)")
    .on("click", (ev, n) => tap(ev, n))
    .append("title").text(n => n.name + "\n" + (fileMode ? "" : n.files + " files with imports, ") + n.churn + " source-file changes");
  const open = n => { if (n.name !== "(top level)") focusFile(fileMode ? n.name : n.name + "/"); };
  // on a touch screen there is no hover: first tap highlights a dot, a second tap on it opens its commits
  const touchOnly = window.matchMedia && window.matchMedia("(hover: none)").matches;
  let pinned = null;
  const tap = (ev, n) => {
    if (!touchOnly) { open(n); return; }
    ev.stopPropagation();
    if (pinned === n.name) { open(n); return; }
    pinned = n.name;
    focusOn(n);
  };
  svg.on("click", () => { pinned = null; focusOff(); });   // tapping empty space clears the highlight
  const short = s => s.length > 24 ? "\u2026" + s.slice(-23) : s;
  dot.append("text").attr("class", "alab")
    .attr("x", n => Math.cos(n.ang) * (rad(n) + 8))
    .attr("y", n => Math.sin(n.ang) * (rad(n) + 8) + 4)
    .attr("text-anchor", n => Math.cos(n.ang) > 0.05 ? "start" : Math.cos(n.ang) < -0.05 ? "end" : "middle")
    .on("click", (ev, n) => tap(ev, n))
    .text(n => fileMode ? n.name.split("/").pop() : short(n.name) + "  (" + n.files + ")");

  // hover: fade everything except the hovered dot's own arrows (blue = it imports, green = imports it)
  const focusOn = n => {
    const linked = new Set([n.name]);
    edgeSel.each(l => { if (l.a === n.name) linked.add(l.b); if (l.b === n.name) linked.add(l.a); });
    edgeSel
      .style("stroke", l => l.a === n.name ? "var(--accent)" : l.b === n.name ? "var(--A)" : null)
      .style("stroke-opacity", l => (l.a === n.name || l.b === n.name) ? 1 : null)
      .style("opacity", l => (l.a === n.name || l.b === n.name) ? 1 : 0.06)   // opacity (not stroke-opacity) so the arrowhead fades too
      .attr("marker-end", l => l.a === n.name ? "url(#arrow-out)" : l.b === n.name ? "url(#arrow-in)" : "url(#arrowhead)");
    dot.style("opacity", d => linked.has(d.name) ? 1 : 0.25);
  };
  const focusOff = () => {
    edgeSel.style("stroke", null).style("stroke-opacity", null).style("opacity", null).attr("marker-end", "url(#arrowhead)");
    dot.style("opacity", null);
  };
  // hover only on devices with a mouse; on a touch screen the taps above control the highlight
  dot.on("mouseenter", (ev, n) => { if (!touchOnly) focusOn(n); })
     .on("mouseleave", () => { if (!touchOnly) focusOff(); });
  box.scrollLeft = Math.max(0, (box.scrollWidth - box.clientWidth) / 2);   // narrow screen: start with the ring in view
}