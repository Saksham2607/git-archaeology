import random
import re
import sys
from history import parse_log_status
from filters import is_code

PATTERN = re.compile(
    r"\b(fix|fixes|fixed|bug|bugs|issue|crash|regression|broken)\b",
    re.IGNORECASE)

# messages with these words are probably not real bug fixes
NOT_BUG = re.compile(
    r"\b(typo|typos|doc|docs|documentation|docstring|docstrings|grammar|"
    r"grammatical|comment|comments|spelling|pre-commit|changelog)\b",
    re.IGNORECASE)

commits = parse_log_status(sys.argv[1])
flagged = []
docs_only = 0
excluded = 0
for c in commits:
    if not PATTERN.search(c["subject"]):
        continue
    if not any(is_code(ch["path"]) for ch in c["changes"]):
        docs_only += 1
        continue
    if NOT_BUG.search(c["subject"]):
        excluded += 1
        continue
    flagged.append(c)

print(f"commits: {len(commits)}")
print(f"matched a keyword but touch no source file: {docs_only}")
print(f"dropped by the typo/docs word list: {excluded}")
print(f"flagged as bug fixes: {len(flagged)}")

random.seed(1)
print("\n30 random flagged commits:")
for c in random.sample(flagged, 30):
    print(c["hash"], c["date"], c["subject"][:90])