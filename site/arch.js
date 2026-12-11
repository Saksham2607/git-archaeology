function drawArch() {
  const box = $("arch");
  box.textContent = "";
  if (!data.all_files) {
    box.appendChild(el("p", "muted", "This result has no file list. Re-run the export."));
    return;
  }
  const churnOf = new Map(data.files.map(f => [f.path, f.churn]));
  const root = { name: data.repo.split("/").pop(), path: "", isFolder: true, kids: [], files: 0, churn: 0, open: true };

  // build the tree from every file path: folders hold files and other folders
  for (const p of data.all_files) {
    const parts = p.split("/");
    const c = churnOf.get(p) || 0;
    let node = root;
    node.files++; node.churn += c;
    parts.slice(0, -1).forEach((part, i) => {
      let k = node.kids.find(x => x.isFolder && x.name === part);
      if (!k) {
        k = { name: part, path: parts.slice(0, i + 1).join("/"), isFolder: true, kids: [], files: 0, churn: 0, open: false };
        node.kids.push(k);
      }
      k.files++; k.churn += c;
      node = k;
    });
    node.kids.push({ name: parts[parts.length - 1], path: p, isFolder: false, churn: c });
  }

  // merge a folder into its only child folder (src > flask becomes src/flask)
  const collapse = n => {
    if (!n.isFolder) return;
    n.kids.forEach(collapse);
    while (n !== root && n.kids.length === 1 && n.kids[0].isFolder) {
      const c = n.kids[0];
      n.name += "/" + c.name; n.path = c.path; n.kids = c.kids;
    }
  };
  collapse(root);

  // folders first, then files, each in alphabetical order
  const sortKids = n => {
    if (!n.isFolder) return;
    n.kids.sort((a, b) => (b.isFolder - a.isFolder) || a.name.localeCompare(b.name));
    n.kids.forEach(sortKids);
  };
  sortKids(root);

  // a small repo starts fully open; a big one starts with only the top level open
  const small = data.all_files.length <= 60;
  const setOpen = n => { if (n.isFolder) { n.open = small || n === root; n.kids.forEach(setOpen); } };
  setOpen(root);

  $("archcap").textContent = "How the project is laid out. Click a dot to open or close a folder and see the files inside. " +
    "Click a name to see its commits. A darker, bigger dot means more changes to source code; a grey dot has no source-code history " +
    "(for example configuration files). This shows the layout, not which parts call each other." +
    (data.total_files > data.all_files.length ? " Only the first " + data.all_files.length + " of " + data.total_files + " files are listed." : "");

  const render = () => {
    box.textContent = "";
    const h = d3.hierarchy(root, n => (n.isFolder && n.open) ? n.kids : null);
    const rowH = 22, w = Math.max(box.clientWidth - 20, 600);
    const height = Math.max(h.leaves().length * rowH + 20, 80);
    d3.tree().size([height - 20, Math.max(w - 340, 200)])(h);

    const all = h.descendants().slice(1);
    const maxF = d3.max(all.filter(d => d.data.isFolder), d => d.data.churn) || 1;
    const maxL = d3.max(all.filter(d => !d.data.isFolder), d => d.data.churn) || 1;
    const heatF = d3.scaleSequentialSqrt(d3.interpolateOranges).domain([0, maxF]);
    const heatL = d3.scaleSequentialSqrt(d3.interpolateOranges).domain([0, maxL]);
    const rF = d3.scaleSqrt().domain([0, root.churn || 1]).range([5, 16]);
    const rad = d => d.data.isFolder ? rF(d.data.churn) : 4 + 4 * Math.sqrt(d.data.churn / maxL);
    const fill = d => d === h ? "var(--accent)"
      : !d.data.churn ? "var(--muted)"
      : d.data.isFolder ? heatF(d.data.churn) : heatL(d.data.churn);

    const svg = d3.select(box).append("svg").attr("width", w).attr("height", height);
    const g = svg.append("g").attr("transform", "translate(20,10)");
    g.selectAll("path").data(h.links()).join("path").attr("class", "alink")
      .attr("d", d3.linkHorizontal().x(d => d.y).y(d => d.x));

    const node = g.selectAll("g").data(h.descendants()).join("g")
      .attr("transform", d => "translate(" + d.y + "," + d.x + ")");
    node.append("circle").attr("class", "anode").attr("r", rad).attr("fill", fill)
      .on("click", (ev, d) => {
        if (d.data.isFolder && d !== h) { d.data.open = !d.data.open; render(); }
        else if (!d.data.isFolder) focusFile(d.data.path);
      })
      .append("title").text(d => (d.data.path || data.repo) + "\n" +
        (d.data.isFolder ? d.data.files + " files, " : "") + d.data.churn + " source-file changes");
    node.append("text").attr("class", "alab").attr("x", d => rad(d) + 6).attr("y", 4)
      .on("click", (ev, d) => { if (d.data.path) focusFile(d.data.isFolder ? d.data.path + "/" : d.data.path); })
      .text(d => d === h ? d.data.name + "  (" + d.data.files + ")"
        : d.data.isFolder ? d.data.name + "/  (" + d.data.files + ")" + (d.data.open ? "  \u25BE" : "  \u25B8")
        : d.data.name);
  };
  render();
}