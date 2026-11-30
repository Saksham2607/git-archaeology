import sys
import statistics
from collections import Counter, defaultdict
from history import parse_log_status, resolve_identities, apply_fallback
from filters import is_code

MAX_FILES = 30
SIGNIFICANT_SHARE = 0.10

commits = parse_log_status(sys.argv[1])
with open(sys.argv[2], encoding="utf-8") as f:
    existing = set(line.rstrip("\n") for line in f)
touches, _ = apply_fallback(commits, resolve_identities(commits), existing)
tracked = {p for p in existing if is_code(p)}

authors = defaultdict(Counter)
i = 0
for c in commits:
    n = len(c["changes"])
    group = touches[i:i + n]
    i += n
    if n > MAX_FILES:
        continue
    for ident, author in group:
        if ident in tracked:
            authors[ident][author] += 1
assert i == len(touches)

rows = []
for path, counts in authors.items():
    churn = sum(counts.values())
    raw = len(counts)
    significant = sum(1 for k in counts.values() if k / churn >= SIGNIFICANT_SHARE)
    top_share = counts.most_common(1)[0][1] / churn
    rows.append((path, churn, raw, significant, top_share))

churns = [r[1] for r in rows]
raws = [r[2] for r in rows]
sigs = [r[3] for r in rows]
print(f"files with history: {len(rows)}")
print("rank correlation, churn vs raw authors: "
      f"{statistics.correlation(churns, raws, method='ranked'):.2f}")
print("rank correlation, churn vs significant authors: "
      f"{statistics.correlation(churns, sigs, method='ranked'):.2f}")

rows.sort(key=lambda r: r[1], reverse=True)
for path, churn, raw, sig, top in rows[:12]:
    print(f"{churn:5d} commits  {raw:3d} authors  {sig:2d} significant  "
          f"top {top:.0%}  {path}")