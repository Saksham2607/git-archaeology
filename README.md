# Git Archaeology

Paste a public GitHub link and see how a project really changed: which files change most, which files change
together, how the folders depend on each other, and who touched what, all read from the commit history and the
`import` lines of the source files.

![Overview of the Vue core repository](screenshots/overview.png)

> **What it is, and what it is not.** It shows *where change happens*. It does **not** show where bugs are.
> I tested that claim on 14 open-source projects and it did not hold (see [What I tested](#what-i-tested-and-what-i-found)).

## Live demo

**<https://git-archaeology.vercel.app>**. The 14 examples load instantly. You can also paste any public GitHub link.

Pasting a link runs on a free server, so please expect some limits. If nobody used it for about 15 minutes the
server is asleep and the first analysis can take around a minute longer. In my own tests, my own repository
finished in a couple of seconds and `pallets/jinja` (a few thousand commits) in under 30 seconds, but I tried only
a handful of projects. Very large repositories can be refused or fail, because the free server has little memory.

## What you get

- **Files that changed most**, with how many commits and how many different people touched each.
- **Commit timeline** you can filter by file, person or message. Click any file name to see every commit that touched it.
- **Change flow**, **project structure** and **map** views of where the changes sit in the folder tree.
- **Connections flowchart**: files that were changed in the same commit again and again. Only the most-changed
  files are named, hover a dot to see any name.
- **Architecture flowchart**: folders as dots, an arrow when files in one folder import files in another. Hover a
  dot to see only its arrows (blue = what it imports, green = who imports it). On a phone, tap once to highlight
  and tap again to open its commits.

![Architecture flowchart of Vue core, with runtime-core hovered](screenshots/flowchart.png)

![Connections flowchart of Vue core](screenshots/connections.png)

The page ships with 14 ready-made examples (flask, requests, click, httpx, black, pytest, express, axios,
vuecore, gin, cobra, ripgrep, gson, redis) that work without any server.

## Run it on your computer

You need **Git** and **Python 3.11 or newer**.

```bash
git clone https://github.com/Saksham2607/git-archaeology.git
cd git-archaeology
python -m pip install -r requirements.txt
```

Open two terminal windows in that folder.

```bash
# window 1: the analysis server (needed only to analyze a link you paste)
python -m uvicorn server:app --port 9000

# window 2: the web page
cd site
python -m http.server 8000
```

Then open <http://localhost:8000>. The 14 examples work with window 2 alone.

Limits of the analysis server: public GitHub repositories only, up to about 300 MB, and a download time limit of
3 minutes. It asks the GitHub API for the repository size without a login, so GitHub's anonymous rate limit
(60 requests per hour per address) applies; if that check fails, the analysis goes ahead without the size
check (an optional `GITHUB_TOKEN` setting raises the limit). The repository is downloaded to a temporary folder
and deleted when the analysis finishes. Finished results are kept in memory for an hour.

## How it is hosted

- **The page** (`site/`) is plain files on Vercel's free plan.
- **The analysis server** (`server.py`) runs from the `Dockerfile` on Render's free plan, which has 512 MB of
  memory and a small share of one CPU. It falls asleep when idle, which is why the first request can be slow.
  The page tells the server to wake up as soon as it opens.
- The server only accepts browser requests from the addresses listed in its `ALLOWED_ORIGINS` setting.
- On your own computer none of this is needed, see the section above.

## What I tested and what I found

**Question:** if you rank files by how often they changed in the past, do the top files also receive the later
changes, and in particular the later bug fixes?

**Method:** for each of 14 repositories, split the history 70% past and 30% future. Rank files using only the
past. Then measure what share of the future changes landed in the top 10% and top 20% of files. Repositories:
flask, requests, click, httpx, black, pytest (Python); express, axios, vuecore (JavaScript/TypeScript); gin,
cobra (Go); ripgrep (Rust); gson (Java); redis (C). Random ranking is the baseline (20% of files get about 20%
of changes). A commit counts as a "bug fix" if its message has words like *fix*, *bug*, *issue*, *crash*,
*regression* (the "strict" variant requires an issue or pull-request number).

| Share of later changes in the 20% most-changed files | Median over 14 repos | Range |
|---|---|---|
| Random ranking (baseline) | 20% | 19 to 20% |
| **All later changes** | **59%** | 39 to 84% |
| **Later bug-fix changes** | **60%** | 35 to 85% |
| Later bug-fix changes, strict labels | 55% | 35 to 85% |
| Later bug-fix changes, test files excluded | 53% (vs 54% for all changes) | 39 to 82% |

**What this says**

- Past churn is a good guide to where future change lands: about three times better than chance.
- **Bug fixes are not concentrated in those files more than other changes are.** The bug-fix share was higher
  than the all-changes share in 7 of 14 repositories (8 of 14 without tests, 5 of 14 with strict labels). That is
  a coin flip. So the tool says "where change happens", never "where bugs are".
- Counting authors did not help consistently. "Churn x all authors" beat plain churn in 5 repositories, lost in 5
  and tied in 4. Ranking by "significant authors" was worse in 9 of 14.
- The top 10% sometimes did little: ripgrep's top 10% held 11% of later bug fixes (baseline 9%).

**Weak spots, stated plainly**

- Bug-fix labels are noisy. I checked 30 flagged Flask commits by hand and roughly 55 to 75% were real fixes. The
  method also misses real fixes whose message has none of the keywords.
- Some repositories are small or have few bug-fix commits (httpx has 18, cobra 28), so their numbers are shaky.
- Commits touching more than 30 files (mass reformatting, license-year bumps) are left out of the statistics but
  still shown in the timeline. I did **not** test how sensitive the results are to the 30-file cutoff.
- The vendored-code filter (`VENDORED_PATHS` in `filters.py`) was added after I saw the first results for
  `requests`, whose history includes old copies of third-party libraries. I added it because those files are not
  the project's own code, but it was decided after seeing the numbers.
- Co-change coupling in Flask is weak (the strongest source-to-source pair co-changes about 25% of the time). The
  Connections chart and the bus-factor style numbers are **descriptive, not validated predictors**.

**Data problems I hit and fixed** (each one changed results until fixed):

1. Merge commits counted every pull request twice. Fixed with `git log --no-merges`.
2. File renames split one file's history in two. Fixed with a time-aware rename map in `history.py`.
3. Commits on side branches that never saw a rename kept the old path. Fixed with a fallback map (about 89 of
   9,322 file touches in Flask). Git's default `git log -- file`, with or without `--follow`, hides such commits.
4. Vendored third-party code inflated `requests` (see above).
5. Files deleted before the split point must not be ranked. My first attempt did, and inflated scores.
6. Test files and non-source files: an allowlist of code extensions, a list of non-source folders, and tests
   analysed both with and without.
7. A few huge commits made 53% of Flask's co-change pairs, hence the 30-file cutoff.

## How good is the architecture flowchart?

It reads `import` / `require` / `#include` / `use` lines, so it is **approximate**. Supported: Python, JavaScript
and TypeScript (including monorepo package names and `tsconfig` path aliases), Go, Rust, C and C++, Java and
Kotlin. Other languages (Ruby, PHP, C#, Swift ...) get the history views but no arrows, and the page says so.

For every project the page shows what share of the imports *inside the project* it could match to a file, and
warns if that is low. Test, demo and sample folders are left out of the chart and of that percentage. On the 20
projects I tried it on, the share was 88 to 100% (for example Vue 96%, Django 100%, ripgrep 99%, FreeRTOS 90%).
"Matched" means "a file with that name was found", and I only spot-checked that the matches are the right ones
(this found and fixed several false links, such as `import types` being matched to a project file named
`types.py`).

Known gaps: it cannot evaluate `#if` branches or generated code; in Go an import means a whole folder, so its
arrow points at one file of that folder; imports written with unusual build setups are missed.

## Project layout

| File | What it does |
|---|---|
| `history.py` | Reads `git log` output, resolves renames and identities |
| `filters.py` | What counts as source code, test files, vendored code and bug-fix commits |
| `imports.py` | Finds which file imports which (per-language readers) |
| `pipeline.py` | Downloads a repository and builds the result the page shows |
| `server.py` | Small FastAPI server around the pipeline (`/api/analyze`, `/api/health`) |
| `Dockerfile`, `.dockerignore` | Recipe to run the server online (Python plus git) |
| `export.py`, `run_export.sh` | Rebuild the 14 example files in `site/data/` (needs the clones in `repos/`) |
| `validate.py`, `run_repo.sh`, `run_all.sh`, `run_strict.sh` | The validation experiment, results in `results.txt` and `results_strict.txt` |
| `analyze.py`, `bugfix.py`, `cochange.py`, `commit_sizes.py`, `metrics.py` | Earlier experiment scripts, kept for reference |
| `old_results/` | Earlier rounds of the experiment |
| `site/` | The web page: plain HTML, CSS and JavaScript (d3 loaded from a CDN), no build step |

To rerun the validation: `bash run_all.sh` (clones the 14 repositories into `repos/`, which takes a while and
several GB of disk) and `bash run_strict.sh`. The repositories keep changing, so new runs will give slightly
different numbers from the table above.

## Credit and how this was built

The idea of reading a codebase through its history comes from Adam Tornhill's *Your Code as a Crime Scene* and
tools such as code-maat and CodeScene. This is a small implementation built as a learning project.
The validation numbers above are computed from `results.txt` and `results_strict.txt` in this repository.
