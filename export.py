import json
import os
import sys
from history import parse_log_status
from pipeline import build_result

# usage: python export.py <n>
# reads repos/<n>_log2.txt (git log) and repos/<n>_files.txt (files at HEAD)
name = sys.argv[1]
commits = parse_log_status(f"repos/{name}_log2.txt")
with open(f"repos/{name}_files.txt", encoding="utf-8") as f:
    existing = set(line.rstrip("\n") for line in f)

# the same analysis the live server uses.
# The last value is the cloned repo folder, so the import lines can be read from it.
result = build_result(name, commits, existing, f"repos/{name}")

os.makedirs("site/data", exist_ok=True)
with open(f"site/data/{name}.json", "w", encoding="utf-8") as f:
    json.dump(result, f, separators=(",", ":"))     # compact: smaller files to download
print(f"{name}: {len(result['files'])} files, {len(result['edges'])} edges, "
      f"{len(result['log'])} commits in log, {len(result['imports'])} import links, "
      f"written to site/data/{name}.json")