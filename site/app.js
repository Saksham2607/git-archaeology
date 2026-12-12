// The analysis server. On your own computer it is the local one; on the internet it is the
// free Render server. The Render address is filled in after we create it (until then the
// online page says live analysis is not connected, and the instant examples still work).
const RENDER_URL = "https://git-archaeology.onrender.com";
const IS_LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
const API = IS_LOCAL ? "http://localhost:9000" : RENDER_URL;
const API_READY = IS_LOCAL || !RENDER_URL.includes("REPLACE-ME");
const SAMPLES = ["flask", "requests", "click", "httpx", "black", "pytest", "express",
                 "axios", "vuecore", "gin", "cobra", "ripgrep", "gson", "redis"];
const PAGE = 60;      // how many commits to draw at a time

const $ = id => document.getElementById(id);
let data = null;
let shown = PAGE;

// small helper: make an element with a class and text (textContent is safe against HTML in names)
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

// ---- theme: remembered choice, else the computer's setting ----
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch (e) {}
}
let saved = null;
try { saved = localStorage.getItem("theme"); } catch (e) {}
setTheme(saved || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
$("theme").addEventListener("click", () =>
  setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));

// ---- examples, status, loading ----
SAMPLES.forEach(name => {
  const b = el("button", "sample", name);
  b.addEventListener("click", () => loadSample(name));
  $("samples").appendChild(b);
});

function setStatus(message, isError) {
  $("status").textContent = message || "";
  $("status").className = isError ? "error" : "";
}

function setBusy(busy) {
  $("go").disabled = busy;
  $("go").textContent = busy ? "Working..." : "Analyze";
}

async function loadSample(name) {
  setStatus("");
  try {
    const res = await fetch("data/" + name + ".json");
    if (!res.ok) throw new Error("HTTP " + res.status);
    show(await res.json());
  } catch (err) {
    setStatus("Could not load that example: " + err.message, true);
  }
}

// Free servers fall asleep when nobody uses them. Knocking on the door as soon as the page
// opens starts waking it up, so it is often ready by the time someone pastes a link.
// Errors are ignored on purpose: this is only a nudge.
if (API_READY) {
  fetch(API + "/api/health").catch(() => {});
}

async function analyze() {
  const url = $("url").value.trim();
  if (!url) { setStatus("Paste a GitHub link first.", true); return; }
  if (!API_READY) {
    setStatus("Live analysis is not connected on this page yet. The instant examples above " +
              "still work.", true);
    return;
  }
  setBusy(true);
  setStatus("Downloading the project's history and analyzing it. This usually takes 5 to 60 " +
            "seconds, and up to a couple of minutes if the server was asleep.");
  // if it is still going after 12 seconds, explain why (the free server may be waking up)
  const slowTimer = setTimeout(() => setStatus(
    "Still working. The free server may have been asleep, and waking it takes about a " +
    "minute. Please keep this page open."), 12000);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 240000);
  let result = null;
  try {
    const res = await fetch(API + "/api/analyze?url=" + encodeURIComponent(url),
                            { signal: controller.signal });
    let body = null;
    try { body = await res.json(); } catch (e) { body = null; }
    if (!res.ok) {
      setStatus((body && body.error) || "Something went wrong (code " + res.status + ").", true);
    } else {
      result = body;
    }
  } catch (err) {
    setStatus(err.name === "AbortError"
      ? "This took too long, so we stopped. Try a smaller project."
      : "Could not reach the analysis server. Is it running? The instant examples still work.", true);
  } finally {
    clearTimeout(timer);
    clearTimeout(slowTimer);
    setBusy(false);
  }
  if (result) {
    setStatus("");
    show(result);
  }
}

// ---- drawing the results ----
function show(newData) {
  data = newData;
  shown = PAGE;
  $("filter").value = "";
  if (!data.log) {
    $("results").hidden = true;
    setStatus("This result has no commit log. If this came from the live server, restart it.", true);
    return;
  }
  $("results").hidden = false;
  $("title").textContent = data.repo;
  $("context").textContent = data.commits + " commits, from " + data.first_commit +
    " to " + data.last_commit + ".";
  drawStats();
  drawTop();
  drawTimeline();
  drawFlow();
  drawGraph();
  drawMap();
  drawArch();
  drawDeps();
  $("limits").textContent = "Showing the " + data.log.length + " newest of " + data.log_total +
    " commits that changed files." + (data.skipped_big_commits
      ? " " + data.skipped_big_commits + " very large commits (over " + data.settings.max_files_per_commit +
        " files) in the full history are left out of the statistics; any inside this list appear without a file list."
      : "");
}

function card(label, value, sub) {
  const c = el("div", "card");
  c.append(el("span", "", label), el("b", "", value), el("span", "", sub));
  return c;
}

function drawStats() {
  const people = new Set(data.log.map(c => c.author)).size;
  const box = $("stats");
  box.textContent = "";
  box.append(
    card("Commits", String(data.commits), "non-merge commits"),
    card("Active", data.first_commit.slice(0, 4) + " to " + data.last_commit.slice(0, 4), "first to last commit"),
    card("Source files", String(data.files.length), "that exist today"),
    card("People", String(people), "in the listed commits"));
}

// clicking a file name anywhere filters the timeline to the commits that touched it
function focusFile(path) {
  $("filter").value = path;
  shown = PAGE;
  drawTimeline();
  $("timeline").scrollIntoView({ behavior: "smooth", block: "start" });
}

function drawTop() {
  const box = $("toplist");
  box.textContent = "";
  const top = data.files.filter(f => !f.is_test).sort((a, b) => b.churn - a.churn).slice(0, 8);
  const max = top.length ? top[0].churn : 1;
  top.forEach(f => {
    const row = el("div", "trow");
    const left = el("div");
    const name = el("button", "tname", f.path.split("/").pop());
    name.title = "Show the commits that touched this file";
    name.addEventListener("click", () => focusFile(f.path));
    left.append(name, el("div", "tpath", f.path));
    const right = el("div");
    const bar = el("div", "tbar");
    const fill = el("i");
    fill.style.width = Math.max(3, Math.round(100 * f.churn / max)) + "%";
    bar.appendChild(fill);
    right.append(bar, el("div", "tnote",
      f.churn + " commits, " + f.authors + (f.authors === 1 ? " person" : " people")));
    row.append(left, right);
    box.appendChild(row);
  });
}

// which files of a commit to show, or null if the commit does not match the filters
function visibleFiles(c, q, onlySrc) {
  const files = onlySrc ? c.files.filter(f => f.src) : c.files;
  if (onlySrc && !files.length && !c.big) return null;
  if (q) {
    const hay = (c.subject + " " + c.author + " " + c.hash + " " +
                 files.map(f => f.path).join(" ")).toLowerCase();
    if (!hay.includes(q)) return null;
  }
  return files;
}

function fileChip(f) {
  const b = el("button", "chip" + (f.src ? "" : " dim") + (f.gone ? " gone" : ""));
  b.title = (f.gone ? "No longer in the project. " : "") + "Click to see every commit that touched this file";
  b.append(el("span", "st st-" + f.status, f.status), document.createTextNode(f.path));
  b.addEventListener("click", () => focusFile(f.path));
  return b;
}

function commitCard(c, files) {
  const box = el("article", "commit");
  const head = el("div", "chead");
  head.append(el("code", "hash", c.hash), el("span", "", c.date), el("span", "", c.author));
  const subject = el("div", "subject", c.subject);
  if (c.fix) subject.appendChild(el("span", "tag", "looks like a fix"));
  box.append(head, subject);
  if (c.big) {
    box.appendChild(el("div", "muted", "Touched " + c.big + " files (too many to list)."));
    return box;
  }
  const list = el("div", "files");
  const draw = all => {
    list.textContent = "";
    (all ? files : files.slice(0, 12)).forEach(f => list.appendChild(fileChip(f)));
    if (!all && files.length > 12) {
      const m = el("button", "chip", "+" + (files.length - 12) + " more");
      m.addEventListener("click", () => draw(true));
      list.appendChild(m);
    }
  };
  draw(false);
  box.appendChild(list);
  return box;
}

function drawTimeline() {
  const box = $("timeline");
  box.textContent = "";
  const q = $("filter").value.trim().toLowerCase();
  const onlySrc = $("onlySrc").checked;
  const rows = [];
  for (const c of data.log) {
    const files = visibleFiles(c, q, onlySrc);
    if (files) rows.push([c, files]);
  }
  if (!rows.length) box.appendChild(el("p", "muted", "No commits match."));
  rows.slice(0, shown).forEach(([c, files]) => box.appendChild(commitCard(c, files)));
  if (rows.length > shown) {
    const more = el("button", "more", "Show more (" + (rows.length - shown) + " left)");
    more.addEventListener("click", () => { shown += PAGE; drawTimeline(); });
    box.appendChild(more);
  }
}

$("go").addEventListener("click", analyze);
$("url").addEventListener("keydown", e => { if (e.key === "Enter") analyze(); });
$("filter").addEventListener("input", () => { shown = PAGE; drawTimeline(); });
$("onlySrc").addEventListener("change", () => { shown = PAGE; drawTimeline(); drawFlow(); });