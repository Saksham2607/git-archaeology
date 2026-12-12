import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from itertools import combinations
from history import parse_log_status, resolve_identities, apply_fallback
from filters import is_code, is_test, is_bugfix
from imports import find_imports

MAX_FILES = 30          # skip commits that touch more files than this
MIN_SHARED = 5          # start by asking for this many shared commits per pair
FLOOR_SHARED = 2        # never go below this: one shared commit is not a pattern
ENOUGH_EDGES = 10       # if we have fewer connections than this, relax the rule
MAX_EDGES = 150         # keep the data small for the page
LOG_MAX = 300           # list at most this many of the newest commits
MAX_REPO_KB = 300_000   # refuse repositories bigger than about 300 MB
CLONE_TIMEOUT = 180     # give up on a download after this many seconds

URL_PATTERN = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")

# file identities of deleted files look like "path (deleted in 1a2b3c4)"
GHOST_SUFFIX = re.compile(r" \(deleted in [0-9a-f]+\)$")


class AnalysisError(Exception):
    """A problem we can explain to the visitor in plain words."""


def parse_url(url):
    match = URL_PATTERN.match(url.strip())
    if not match:
        raise AnalysisError("Please paste a link like https://github.com/owner/name")
    return match.group(1), match.group(2)


def repo_size_kb(owner, name):
    """Ask GitHub how big the repository is (in KB).

    Returns None when GitHub cannot tell us (busy, rate limit, no network).
    That is on purpose: the check is only a safety net, so a failed check
    must not block the analysis. The download has its own time limit.
    """
    headers = {"User-Agent": "git-archaeology"}
    # Optional: a GitHub token with NO permissions raises the allowed number
    # of questions per hour from 60 to 5000. Only used if the setting exists.
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        f"https://api.github.com/repos/{owner}/{name}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)["size"]
    except urllib.error.HTTPError as err:
        if err.code == 404:
            raise AnalysisError("That repository was not found. Is it public?")
        return None   # rate limit or GitHub trouble: skip the size check
    except Exception:
        return None   # no network answer: skip the size check


def analyze_url(url):
    owner, name = parse_url(url)
    size = repo_size_kb(owner, name)
    if size is not None and size > MAX_REPO_KB:
        raise AnalysisError(
            f"This repository is about {size // 1000} MB, which is over the "
            f"{MAX_REPO_KB // 1000} MB limit for this free demo.")

    work = tempfile.mkdtemp(prefix="gitarch_")
    try:
        repo_dir = os.path.join(work, "repo.git")
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")  # never ask for a password
        try:
            subprocess.run(
                ["git", "clone", "--bare", "--quiet",
                 f"https://github.com/{owner}/{name}.git", repo_dir],
                check=True, timeout=CLONE_TIMEOUT, capture_output=True, env=env)
        except subprocess.TimeoutExpired:
            raise AnalysisError("Downloading this repository took too long.")
        except subprocess.CalledProcessError:
            raise AnalysisError("Could not download this repository.")

        log_path = os.path.join(work, "log.txt")
        try:
            with open(log_path, "w", encoding="utf-8") as log_file:
                subprocess.run(
                    ["git", "-c", "core.quotePath=false", "log", "--no-merges",
                     "--name-status", "-M", "--date=short",
                     "--pretty=format:--%h|%aN|%ad|%s"],
                    cwd=repo_dir, stdout=log_file, check=True, timeout=120)
            listing = subprocess.run(
                ["git", "-c", "core.quotePath=false", "ls-tree", "-r",
                 "--name-only", "HEAD"],
                cwd=repo_dir, capture_output=True, text=True, check=True, timeout=60)
        except Exception:
            raise AnalysisError("Could not read this repository's history.")

        existing = set(listing.stdout.splitlines())
        commits = parse_log_status(log_path)
        if not commits:
            raise AnalysisError("This repository has no commits to analyze.")
        return build_result(f"{owner}/{name}", commits, existing, repo_dir)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def build_result(label, commits, existing, git_dir=None):
    touches, _ = apply_fallback(commits, resolve_identities(commits), existing)
    tracked = {p for p in existing if is_code(p)}

    churn = Counter()
    authors = defaultdict(Counter)
    bugfixes = Counter()
    pair_commits = Counter()
    log = []            # the newest commits and the files each one touched
    log_total = 0       # how many commits touch at least one file
    skipped_big = 0     # commits left out of the statistics for being too big
    i = 0
    for c in commits:
        n = len(c["changes"])
        group = touches[i:i + n]
        i += n
        fix = is_bugfix(c["subject"])
        if n:
            log_total += 1

        if n > MAX_FILES:
            # too big for the statistics, but it still happened: list it without files
            skipped_big += 1
            if len(log) < LOG_MAX:
                log.append({
                    "hash": c["hash"], "author": c["author"], "date": c["date"],
                    "subject": c["subject"][:120], "fix": fix,
                    "big": n, "files": [],
                })
            continue

        # first status letter (A, M, D, R) seen for each file identity in this commit
        status_of = {}
        for (ident, _), change in zip(group, c["changes"]):
            if ident not in status_of:
                status_of[ident] = change["status"]

        # the statistics use source files that exist today, exactly as before
        ids = sorted(p for p in status_of if p in tracked)
        for p in ids:
            churn[p] += 1
            authors[p][c["author"]] += 1
            if fix:
                bugfixes[p] += 1
        pair_commits.update(combinations(ids, 2))

        # the log lists every file the commit touched
        if status_of and len(log) < LOG_MAX:    # commits arrive newest first
            log.append({
                "hash": c["hash"], "author": c["author"], "date": c["date"],
                "subject": c["subject"][:120], "fix": fix,
                "files": [{
                    "path": GHOST_SUFFIX.sub("", p),
                    "status": status_of[p],
                    "src": is_code(GHOST_SUFFIX.sub("", p)),
                    "gone": p not in existing,
                } for p in sorted(status_of)],
            })
    assert i == len(touches)

    # every file at HEAD, of any type, counted per folder (three levels deep) for the structure diagram
    folder_counts = Counter()
    for p in existing:
        parts = p.split("/")[:-1]
        for depth in range(1, min(3, len(parts)) + 1):
            folder_counts["/".join(parts[:depth])] += 1

    if not churn:
        raise AnalysisError("No source-code files with history were found in this repository.")

    files = []
    for p in sorted(churn):
        counts = authors[p]
        top_author, top_count = counts.most_common(1)[0]
        files.append({
            "path": p,
            "churn": churn[p],
            "authors": len(counts),
            "top_author": top_author,
            "top_share": round(top_count / churn[p], 3),
            "bugfixes": bugfixes[p],
            "is_test": is_test(p),
        })

    min_shared = MIN_SHARED
    while True:
        edges = []
        for (a, b), shared in pair_commits.items():
            if shared < min_shared:
                continue
            degree = shared / ((churn[a] + churn[b]) / 2)
            edges.append({"a": a, "b": b, "shared": shared, "coupling": round(degree, 3)})
        if len(edges) >= ENOUGH_EDGES or min_shared <= FLOOR_SHARED:
            break
        min_shared -= 1
    edges.sort(key=lambda e: (-e["shared"], e["a"], e["b"]))

    # which file imports which (for the architecture flowchart)
    imports, import_support = [], {}
    if git_dir:
        try:
            imports, import_support = find_imports(git_dir, tracked)
        except Exception:
            pass    # no arrows is better than no result

    return {
        "repo": label,
        "commits": len(commits),
        "first_commit": commits[-1]["date"],
        "last_commit": commits[0]["date"],
        "settings": {"max_files_per_commit": MAX_FILES, "min_shared_commits": min_shared},
        "files": files,
        "edges": edges[:MAX_EDGES],
        "log": log,
        "log_total": log_total,
        "skipped_big_commits": skipped_big,
        "folders": dict(folder_counts),
        "all_files": sorted(existing)[:3000],
        "total_files": len(existing),
        "imports": imports[:6000],
        "import_support": import_support,
    }


if __name__ == "__main__":
    import sys
    started = time.time()
    try:
        result = analyze_url(sys.argv[1])
    except AnalysisError as err:
        print("Refused:", err)
        sys.exit(1)
    print(f"{result['repo']}: {len(result['files'])} files, {len(result['edges'])} edges, "
          f"{result['commits']} commits, {len(result['log'])} in log of {result['log_total']} "
          f"({result['skipped_big_commits']} too big for the statistics), "
          f"{time.time() - started:.1f}s")
    for entry in result["log"][:4]:
        if entry.get("big"):
            names = f"{entry['big']} files (too many to list)"
        else:
            names = ", ".join(
                f["status"] + " " + f["path"] + ("" if f["src"] else "*")
                for f in entry["files"][:4])
        print(f"  {entry['hash']} {entry['date']} {entry['author']}: "
              f"{entry['subject'][:40]}  [{names}]")
    print("  (* = not a source file)")
    print("  imports:", result["import_support"])