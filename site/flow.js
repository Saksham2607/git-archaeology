// makes one SVG element (SVG needs createElementNS, plain createElement would not draw)
function svgEl(tag, attrs, text) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  return e;
}

function drawFlow() {
  const box = $("flow");
  box.textContent = "";
  const onlySrc = $("onlySrc").checked;

  // the 40 newest commits that list files, flipped so the oldest is on the left
  const commits = data.log.filter(c => !c.big && c.files.length).slice(0, 40).reverse();

  // how many of those commits touched each file
  const count = new Map();
  commits.forEach(c => c.files.forEach(f => {
    if (onlySrc && !f.src) return;
    count.set(f.path, (count.get(f.path) || 0) + 1);
  }));
  const rows = [...count.keys()].sort((a, b) => count.get(b) - count.get(a)).slice(0, 25);

  if (!rows.length) {
    $("flowcap").textContent = "";
    box.appendChild(el("p", "muted", "No files to show."));
    return;
  }

  $("flowcap").textContent = "Each column is a commit (oldest on the left), each row is a file. " +
    "A colored square means that commit changed that file: green added, yellow modified, " +
    "red deleted, purple renamed. Showing the " + commits.length + " newest commits and the " +
    rows.length + " most-changed files. Click a square or a file name to filter the timeline.";

  const LAB = 230, CELL = 16, GAP = 3, TOP = 6;
  const w = LAB + commits.length * (CELL + GAP) + 10;
  const h = TOP + rows.length * (CELL + GAP) + 22;
  const svg = svgEl("svg", { width: w, height: h });

  // for each commit: file path -> status letter, so lookups are quick
  const statuses = commits.map(c => new Map(c.files.map(f => [f.path, f.status])));

  rows.forEach((path, i) => {
    const y = TOP + i * (CELL + GAP);
    const label = svgEl("text", { x: LAB - 8, y: y + 12, "text-anchor": "end", class: "lab" },
      path.length > 32 ? "\u2026" + path.slice(-31) : path);
    label.appendChild(svgEl("title", {}, path));
    label.addEventListener("click", () => focusFile(path));
    svg.appendChild(label);

    commits.forEach((c, j) => {
      const status = statuses[j].get(path);
      const rect = svgEl("rect", {
        x: LAB + j * (CELL + GAP), y: y, width: CELL, height: CELL, rx: 3,
        class: status ? "cell c-" + status : "c-none"
      });
      if (status) {
        rect.appendChild(svgEl("title", {},
          c.hash + "  " + c.date + "  " + c.author + "\n" + c.subject + "\n" + path));
        rect.addEventListener("click", () => focusFile(c.hash));
      }
      svg.appendChild(rect);
    });
  });

  // dates under the first and last column
  svg.appendChild(svgEl("text", { x: LAB, y: h - 6 }, commits[0].date));
  svg.appendChild(svgEl("text", { x: w - 10, y: h - 6, "text-anchor": "end" },
    commits[commits.length - 1].date));
  box.appendChild(svg);
}