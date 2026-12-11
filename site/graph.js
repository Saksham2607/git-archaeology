const PALETTE = ["#4e79a7", "#f28e2b", "#59a14f", "#e15759", "#b07aa1", "#76b7b2", "#edc948", "#9c755f"];
const folderOf = p => p.split("/").slice(0, -1).slice(0, 2).join("/") || "(top level)";
let graphSim = null;

// click a line: list the commits that changed both files
function showEdge(a, b) {
  const box = $("edgeinfo");
  box.textContent = "";
  const hits = data.log.filter(c => !c.big && c.files.some(f => f.path === a) && c.files.some(f => f.path === b));
  box.appendChild(el("div", "subject", a + "  and  " + b));
  if (!hits.length) {
    box.appendChild(el("div", "", "None of the " + data.log.length + " newest commits changed both; they changed together earlier in the history."));
    return;
  }
  box.appendChild(el("div", "", "Among the newest " + data.log.length + " commits, these changed both:"));
  hits.slice(0, 8).forEach(c => box.appendChild(el("div", "", c.hash + "  " + c.date + "  " + c.author + ": " + c.subject)));
  if (hits.length > 8) box.appendChild(el("div", "", "+" + (hits.length - 8) + " more"));
}

function drawGraph() {
  if (graphSim) graphSim.stop();
  const box = $("graph");
  box.textContent = "";
  $("edgeinfo").textContent = "";
  const byPath = new Map(data.files.map(f => [f.path, f]));
  const edges = data.edges.filter(e => byPath.has(e.a) && byPath.has(e.b))
    .map(e => ({ source: e.a, target: e.b, shared: e.shared }));
  if (!edges.length) {
    $("graphcap").textContent = "";
    box.appendChild(el("p", "muted", "No two files changed together often enough to draw. The change flow above has no minimum, so use that."));
    return;
  }
  $("graphcap").textContent = "Each dot is a file (bigger = changed more often). A line joins two files changed in the same commit at least " +
    data.settings.min_shared_commits + " times; thicker = more times. Click a line to see those commits, click a dot to filter the timeline, " +
    "drag dots to rearrange. Only the most-changed files are named; hover a dot to see any name. " +
    "This comes from history only, not from how the code calls itself.";

  const nodes = [...new Set(edges.flatMap(e => [e.source, e.target]))].map(p => ({ path: p, f: byPath.get(p) }));
  const colors = d3.scaleOrdinal(PALETTE);
  const w = Math.max(box.clientWidth - 20, 320), h = 560;
  const r = d3.scaleSqrt().domain([0, d3.max(nodes, n => n.f.churn)]).range([5, 24]);
  const lw = d3.scaleLinear().domain([0, d3.max(edges, e => e.shared)]).range([2, 8]);
  const svg = d3.select(box).append("svg").attr("width", w).attr("height", h);

  const link = svg.append("g").selectAll("line").data(edges).join("line")
    .attr("class", "edge").attr("stroke-width", e => lw(e.shared));
  link.append("title").text(e => e.source + " and " + e.target + ": changed together in " + e.shared + " commits");

  graphSim = d3.forceSimulation(nodes)
    .force("link", d3.forceLink(edges).id(n => n.path).distance(95))
    .force("charge", d3.forceManyBody().strength(nodes.length > 60 ? -140 : -320))   // big projects: pack tighter
    .force("x", d3.forceX(w / 2).strength(nodes.length > 60 ? 0.07 : 0.03))          // pull loose groups back toward the middle
    .force("y", d3.forceY(h / 2).strength(nodes.length > 60 ? 0.12 : 0.06))
    .force("collide", d3.forceCollide(n => r(n.f.churn) + 6));
  const sim = graphSim;
  link.on("click", (ev, e) => showEdge(e.source.path, e.target.path));

  const node = svg.append("g").selectAll("circle").data(nodes).join("circle")
    .attr("r", n => r(n.f.churn)).attr("fill", n => colors(folderOf(n.path)))
    .attr("stroke", "#fff").attr("stroke-width", 1.5).style("cursor", "pointer")
    .on("click", (ev, n) => focusFile(n.path))
    .call(d3.drag()
      .on("start", (ev, n) => { if (!ev.active) sim.alphaTarget(0.3).restart(); n.fx = n.x; n.fy = n.y; })
      .on("drag", (ev, n) => { n.fx = ev.x; n.fy = ev.y; })
      .on("end", (ev, n) => { if (!ev.active) sim.alphaTarget(0); n.fx = null; n.fy = null; }));
  node.append("title").text(n => n.path + "\n" + n.f.churn + " commits");

  const labs = svg.append("g").selectAll("text").data(nodes).join("text")
    .attr("class", "node-lab").attr("text-anchor", "middle").text(n => n.path.split("/").pop());

  // decide which labels fit: biggest (most changed) files first, skip any label that would overlap one already placed
  let labelled = new Set();
  const placeLabels = () => {
    const boxes = [];
    labelled = new Set();
    [...nodes].sort((a, b) => b.f.churn - a.f.churn).forEach(n => {
      if (labelled.size >= 18) return;
      const half = n.path.split("/").pop().length * 3.5 + 3;
      const top = n.y + r(n.f.churn) + 1;
      const b = { x0: n.x - half, x1: n.x + half, y0: top, y1: top + 14 };
      if (boxes.some(o => b.x0 < o.x1 && o.x0 < b.x1 && b.y0 < o.y1 && o.y0 < b.y1)) return;
      boxes.push(b);
      labelled.add(n);
    });
    labs.style("display", n => labelled.has(n) ? null : "none");
  };
  node.on("mouseenter", (ev, n) => labs.filter(d => d === n).style("display", null))
      .on("mouseleave", () => labs.style("display", n => labelled.has(n) ? null : "none"));

  const draw = () => {
    nodes.forEach(n => {                      // keep every dot inside the box
      n.x = Math.max(r(n.f.churn) + 40, Math.min(w - r(n.f.churn) - 40, n.x));   // room at the sides for names
      n.y = Math.max(r(n.f.churn) + 8, Math.min(h - r(n.f.churn) - 22, n.y));
    });
    link.attr("x1", e => e.source.x).attr("y1", e => e.source.y).attr("x2", e => e.target.x).attr("y2", e => e.target.y);
    node.attr("cx", n => n.x).attr("cy", n => n.y);
    labs.attr("x", n => n.x).attr("y", n => n.y + r(n.f.churn) + 11);
  };

  sim.stop();
  for (let i = 0; i < 300; i++) sim.tick();   // let the layout settle first, so the picture does not jump around
  draw();
  placeLabels();
  sim.on("tick", draw).on("end", placeLabels);  // dragging a dot restarts the layout
}

function drawMap() {
  const box = $("map");
  box.textContent = "";
  const root = { name: "", children: [] };
  for (const f of data.files) {
    const parts = f.path.split("/");
    let node = root;
    for (const part of parts.slice(0, -1)) {
      let c = node.children.find(x => x.name === part && x.children);
      if (!c) { c = { name: part, children: [] }; node.children.push(c); }
      node = c;
    }
    node.children.push({ name: parts[parts.length - 1], f: f, value: f.churn });
  }
  const w = Math.max(box.clientWidth - 20, 320), h = 460;
  const hier = d3.hierarchy(root).sum(d => d.value || 0).sort((a, b) => b.value - a.value);
  d3.treemap().size([w, h]).paddingInner(2).paddingOuter(2).paddingTop(d => d.depth ? 14 : 2)(hier);
  const colors = d3.scaleOrdinal(PALETTE);
  const svg = d3.select(box).append("svg").attr("width", w).attr("height", h);

  const cell = svg.selectAll("g").data(hier.leaves()).join("g")
    .attr("transform", d => "translate(" + d.x0 + "," + d.y0 + ")");
  cell.append("rect").attr("class", "tile")
    .attr("width", d => d.x1 - d.x0).attr("height", d => d.y1 - d.y0)
    .attr("fill", d => colors(folderOf(d.data.f.path)))
    .on("click", (ev, d) => focusFile(d.data.f.path))
    .append("title").text(d => d.data.f.path + "\n" + d.data.f.churn + " commits, " + d.data.f.authors + " people");
  cell.append("text").attr("class", "tlab").attr("x", 3).attr("y", 12)
    .text(d => (d.x1 - d.x0 > d.data.name.length * 6.5 + 6 && d.y1 - d.y0 > 16) ? d.data.name : "");
  svg.selectAll("text.fold").data(hier.descendants().filter(d => d.children && d.depth && d.x1 - d.x0 > 50))
    .join("text").attr("class", "fold").attr("x", d => d.x0 + 3).attr("y", d => d.y0 + 11)
    .text(d => d.data.name + "/");
}