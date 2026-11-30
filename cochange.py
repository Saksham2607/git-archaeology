import os
import sys
from collections import Counter
from itertools import combinations
from history import parse_log_status, resolve_identities, apply_fallback
from filters import is_code

MAX_FILES = 30
MIN_SHARED = 5

commits = parse_log_status(sys.argv[1])
with open(sys.argv[2], encoding="utf-8") as f:
    existing = set(line.rstrip("\n") for line in f)
touches, _ = apply_fallback(commits, resolve_identities(commits), existing)

tracked = {p for p in existing if is_code(p)}
print(f"files today: {len(existing)}, of which source code: {len(tracked)}")
dropped = Counter(os.path.splitext(p)[1] or p for p in existing - tracked)
print("excluded by extension:", dropped.most_common(8))

file_commits = Counter()
pair_commits = Counter()
used = skipped = 0
i = 0
for c in commits:
    n = len(c["changes"])
    ids = sorted({ident for ident, _ in touches[i:i + n] if ident in tracked})
    i += n
    if n > MAX_FILES:
        skipped += 1
        continue
    used += 1
    file_commits.update(ids)
    pair_commits.update(combinations(ids, 2))
assert i == len(touches)

print(f"commits used: {used}, skipped as too big: {skipped}")
print(f"distinct pairs seen: {len(pair_commits)}")
kept = [(p, s) for p, s in pair_commits.items() if s >= MIN_SHARED]
print(f"pairs with at least {MIN_SHARED} shared commits: {len(kept)}")

rows = []
for (a, b), shared in kept:
    degree = shared / ((file_commits[a] + file_commits[b]) / 2)
    rows.append((shared, degree, a, b))
rows.sort(reverse=True)
for shared, degree, a, b in rows[:15]:
    print(f"{shared:4d} shared  {degree:4.0%} coupling  {a}  <->  {b}")