import sys
from collections import Counter, defaultdict
from history import parse_log_status, resolve_identities, apply_fallback
from filters import is_code, is_test, is_bugfix, is_strict_bugfix

MAX_FILES = 30            # skip commits that touch more files than this
TEST_FRACTION = 0.30      # the newest 30% of commits are "the future"
SIGNIFICANT_SHARE = 0.10  # an author counts if they made 10%+ of a file's commits

commits = parse_log_status(sys.argv[1])
with open(sys.argv[2], encoding="utf-8") as f:
    existing = set(line.rstrip("\n") for line in f)
touches, _ = apply_fallback(commits, resolve_identities(commits), existing)

exclude_tests = "notests" in sys.argv[3:]
strict = "strict" in sys.argv[3:]
fixer = is_strict_bugfix if strict else is_bugfix


def is_tracked(ident):
    # deleted files carry a label like "path (deleted in abc123)"; strip it
    path = ident.split(" (deleted in ")[0]
    return is_code(path) and not (exclude_tests and is_test(path))


# give every commit its own slice of the touches list
per_commit = []
i = 0
for c in commits:
    n = len(c["changes"])
    per_commit.append(touches[i:i + n])
    i += n
assert i == len(touches)

# the log is newest-first, so the newest 30% of commits come first
cut = int(len(commits) * TEST_FRACTION)
future = list(zip(commits[:cut], per_commit[:cut]))
past = list(zip(commits[cut:], per_commit[cut:]))
print(f"past:   {len(past)} commits, {past[-1][0]['date']} to {past[0][0]['date']}")
print(f"future: {len(future)} commits, {future[-1][0]['date']} to {future[0][0]['date']}")

past_hashes = {c["hash"] for c, _ in past}


def alive_at_split(ident):
    # a file deleted by a commit in the past half was already gone at the split
    if " (deleted in " not in ident:
        return True
    deleted_by = ident.split(" (deleted in ")[1].rstrip(")")
    return deleted_by not in past_hashes


# step 1: learn from the past only
churn = Counter()
authors = defaultdict(Counter)
for c, group in past:
    if len(c["changes"]) > MAX_FILES:
        continue
    for ident in {ident for ident, _ in group if is_tracked(ident)}:
        churn[ident] += 1
        authors[ident][c["author"]] += 1
dead_before_split = {p for p in churn if not alive_at_split(p)}
eligible = set(churn) - dead_before_split
gone = sum(1 for p in eligible if p not in existing)
print(f"excluded, already deleted before the split: {len(dead_before_split)}")

# step 2: count future changes per file: bug-fix ones, and all of them
bugfix_touches = Counter()
all_touches = Counter()
fix_commits = 0
for c, group in future:
    if len(c["changes"]) > MAX_FILES:
        continue
    files = {ident for ident, _ in group if ident in eligible}
    all_touches.update(files)
    if fixer(c["subject"]) and files:
        fix_commits += 1
        bugfix_touches.update(files)
total = sum(bugfix_touches.values())
total_all = sum(all_touches.values())
assert total > 0
print(f"files ranked: {len(eligible)} ({gone} gone today)")
print(f"future bug-fix commits: {fix_commits}, bug-fix file touches: {total}")


def significant_authors(path):
    counts = authors[path]
    n = sum(counts.values())
    big = sum(1 for k in counts.values() if k / n >= SIGNIFICANT_SHARE)
    return max(1, big)


scores = {
    "churn only (baseline)": {p: churn[p] for p in eligible},
    "churn x significant authors": {p: churn[p] * significant_authors(p) for p in eligible},
    "churn x all authors": {p: churn[p] * len(authors[p]) for p in eligible},
}


def share_in_top(ranking, k):
    return sum(bugfix_touches[p] for p in ranking[:k]) / total


def all_share_in_top(ranking, k):
    return sum(all_touches[p] for p in ranking[:k]) / total_all


N = len(eligible)
hindsight = sorted(eligible, key=lambda p: (-bugfix_touches[p], p))
churn_rank = sorted(eligible, key=lambda p: (-churn[p], p))
for frac in (0.10, 0.20):
    k = max(1, round(N * frac))
    print(f"\nTop {frac:.0%} of files = {k} files")
    print(f"  random picking would capture about {k / N:.0%} of future bug fixes")
    print(f"  best possible, with hindsight:       {share_in_top(hindsight, k):.0%}")
    for name, sc in scores.items():
        ranking = sorted(eligible, key=lambda p: (-sc[p], -churn[p], p))
        print(f"  {name}: {share_in_top(ranking, k):.0%}")
    print(f"  the churn-ranked files' share of ALL future changes: "
          f"{all_share_in_top(churn_rank, k):.0%}")

print("\nTop 8 files by churn, with future bug-fix touches:")
for p in churn_rank[:8]:
    print(f"{churn[p]:5d} past commits  {bugfix_touches[p]:3d} future fixes  {p}")

# one compact line per run, for the results table
repo = sys.argv[1].split("/")[-1].replace("_log2.txt", "")
mode = ("notests" if exclude_tests else "all") + ("+strict" if strict else "")
row = [repo, mode, N, fix_commits]
for frac in (0.10, 0.20):
    k = max(1, round(N * frac))
    row.append(f"{k / N:.0%}")
    row.append(f"{share_in_top(hindsight, k):.0%}")
    for sc in scores.values():
        ranking = sorted(eligible, key=lambda p: (-sc[p], -churn[p], p))
        row.append(f"{share_in_top(ranking, k):.0%}")
row.append(gone)
for frac in (0.10, 0.20):
    k = max(1, round(N * frac))
    row.append(f"{all_share_in_top(churn_rank, k):.0%}")
print("SUMMARY|" + "|".join(str(x) for x in row))