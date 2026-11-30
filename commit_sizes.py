import sys
from history import parse_log_status

commits = parse_log_status(sys.argv[1])
sizes = sorted(len(c["changes"]) for c in commits)
n = len(sizes)
for pct in (50, 75, 90, 95, 99):
    print(f"{pct}th percentile: {sizes[n * pct // 100 - 1]} files")
print("largest:", sizes[-5:])

big = [c for c in commits if len(c["changes"]) > 30]
print(len(big), "commits touch more than 30 files")
for c in sorted(big, key=lambda c: len(c["changes"]), reverse=True):
    print(len(c["changes"]), c["hash"], c["date"], c["subject"][:60])


def pairs(group):
    return sum(len(c["changes"]) * (len(c["changes"]) - 1) // 2 for c in group)


print(f"co-change pairs: {pairs(commits)} in total, "
      f"{pairs(big)} from the {len(big)} big commits")