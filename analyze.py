import sys
from collections import Counter, defaultdict


def parse_log(path):
    commits = []
    current = None
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if line.startswith("--"):
                if current is not None:
                    commits.append(current)
                hash_, author, date, subject = line[2:].split("|", 3)
                current = {"hash": hash_, "author": author, "date": date,
                           "subject": subject, "files": []}
            elif line.strip() == "":
                continue
            else:
                current["files"].append(line)
    if current is not None:
        commits.append(current)
    return commits


def file_stats(commits):
    authors_per_file = defaultdict(Counter)
    for commit in commits:
        for path in commit["files"]:
            authors_per_file[path][commit["author"]] += 1

    stats = {}
    for path, author_counts in authors_per_file.items():
        total = sum(author_counts.values())
        top_author, top_count = author_counts.most_common(1)[0]
        stats[path] = {
            "commits": total,
            "authors": len(author_counts),
            "top_author": top_author,
            "top_share": round(top_count / total, 3),
        }
    return stats


def main():
    if len(sys.argv) != 2:
        print("usage: python analyze.py <log file>")
        sys.exit(1)

    commits = parse_log(sys.argv[1])
    stats = file_stats(commits)

    empty = sum(1 for c in commits if not c["files"])
    touches = sum(s["commits"] for s in stats.values())
    assert touches == sum(len(c["files"]) for c in commits)

    print(f"commits: {len(commits)}")
    print(f"commits with no files: {empty}")
    print(f"distinct files ever touched: {len(stats)}")
    print(f"total file touches: {touches}")

    print("\nTop 10 files by number of commits:")
    by_churn = sorted(stats.items(), key=lambda kv: kv[1]["commits"], reverse=True)
    for path, s in by_churn[:10]:
        print(f'{s["commits"]:5d} commits  {s["authors"]:3d} authors  '
              f'top author {s["top_share"]:.0%}  {path}')

    dominated = [(p, s) for p, s in stats.items()
                 if s["commits"] >= 20 and s["top_share"] >= 0.9]
    dominated.sort(key=lambda kv: kv[1]["commits"], reverse=True)
    print(f"\nFiles with 20+ commits where one author made 90%+ of them: {len(dominated)}")
    for path, s in dominated[:10]:
        print(f'{s["commits"]:5d} commits  top author {s["top_author"]} '
              f'({s["top_share"]:.0%})  {path}')


if __name__ == "__main__":
    main()