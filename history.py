import sys
from collections import Counter, defaultdict


def parse_log_status(path):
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
                           "subject": subject, "changes": []}
            elif line.strip() == "":
                continue
            else:
                parts = line.split("\t")
                status = parts[0][0]
                if status == "R":
                    old_path, new_path = parts[1], parts[2]
                    similarity = int(parts[0][1:])
                else:
                    old_path, new_path = None, parts[1]
                    similarity = None
                current["changes"].append({"status": status, "old": old_path,
                                           "path": new_path,
                                           "similarity": similarity})
    if current is not None:
        commits.append(current)
    return commits


def resolve_identities(commits):
    canon = {}
    touches = []
    for c in commits:
        resolved = []
        for ch in c["changes"]:
            if ch["status"] == "D":
                identity = f'{ch["path"]} (deleted in {c["hash"]})'
            else:
                identity = canon.get(ch["path"], ch["path"])
            resolved.append(identity)
            touches.append((identity, c["author"]))
        for ch, identity in zip(c["changes"], resolved):
            if ch["status"] == "D":
                canon[ch["path"]] = identity
            elif ch["status"] == "A":
                canon.pop(ch["path"], None)
            elif ch["status"] == "R":
                canon[ch["old"]] = identity
                canon.pop(ch["path"], None)
    return touches


def apply_fallback(commits, touches, existing):
    rename_to = {}
    deleted_as = {}
    for c in commits:
        for ch in c["changes"]:
            if ch["status"] == "R":
                rename_to.setdefault(ch["old"], ch["path"])
            elif ch["status"] == "D":
                deleted_as.setdefault(
                    ch["path"], f'{ch["path"]} (deleted in {c["hash"]})')

    def final_identity(path):
        seen = set()
        while path in rename_to and path not in seen:
            seen.add(path)
            path = rename_to[path]
        if path in existing:
            return path
        return deleted_as.get(path, path)

    fixed = {}
    result = []
    remapped = 0
    for identity, author in touches:
        if identity in existing or "(deleted in" in identity:
            result.append((identity, author))
            continue
        if identity not in fixed:
            fixed[identity] = final_identity(identity)
        if fixed[identity] != identity:
            remapped += 1
        result.append((fixed[identity], author))
    return result, remapped


def main():
    commits = parse_log_status(sys.argv[1])
    touches = resolve_identities(commits)
    assert len(touches) == sum(len(c["changes"]) for c in commits)

    with open(sys.argv[2], encoding="utf-8") as f:
        existing = set(line.rstrip("\n") for line in f)

    touches, remapped = apply_fallback(commits, touches, existing)
    print(f"touches re-attributed by fallback: {remapped}")

    authors = defaultdict(Counter)
    for identity, author in touches:
        authors[identity][author] += 1

    ghosts = [i for i in authors if i not in existing]
    unexplained = [i for i in ghosts if "(deleted in" not in i]
    never_seen = existing - set(authors)

    print(f"file identities: {len(authors)}")
    print(f"  existing today: {len(authors) - len(ghosts)}")
    print(f"  deleted ghosts: {len(ghosts) - len(unexplained)}")
    print(f"  unexplained (should be 0): {len(unexplained)}")
    print(f"files in repo today with no history entry: {len(never_seen)}")
    for i in unexplained[:10]:
        print("   unexplained:", i)

    print("\nTop 10 existing files by commits:")
    ranked = sorted((i for i in authors if i in existing),
                    key=lambda i: sum(authors[i].values()), reverse=True)
    for i in ranked[:10]:
        total = sum(authors[i].values())
        top_author, top_count = authors[i].most_common(1)[0]
        print(f"{total:5d} commits  {len(authors[i]):3d} authors  "
              f"top author {top_count / total:.0%}  {i}")

    print()
    for p in ("src/flask/app.py", "src/flask/sansio/app.py"):
        print(f"{p}: {sum(authors[p].values())} commits")


if __name__ == "__main__":
    main()