import os
import re

CODE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".go", ".java", ".kt",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rs", ".rb", ".php",
    ".swift", ".scala", ".sh",
}

# folders that hold generated, vendored, docs or example code, not the project's own source
NON_SOURCE_DIRS = {
    "dist", "build", "vendor", "node_modules", "third_party", "thirdparty",
    "generated", "__generated__", "deps", "external",
    "docs", "doc", "examples", "example",
}

# exact path fragments of third-party code copied into a repo (found by inspection)
VENDORED_PATHS = (
    "requests/packages/",
)

# folder names that usually hold tests
TEST_DIRS = {"test", "tests", "testing", "__tests__", "spec"}

# words that suggest a commit fixes a bug
BUGFIX_WORDS = re.compile(
    r"\b(fix|fixes|fixed|bug|bugs|issue|crash|regression|broken)\b",
    re.IGNORECASE)

# words that suggest the "fix" is only a typo or a docs change
NOT_BUG_WORDS = re.compile(
    r"\b(typo|typos|doc|docs|documentation|docstring|docstrings|grammar|"
    r"grammatical|comment|comments|spelling|pre-commit|changelog)\b",
    re.IGNORECASE)


def is_code(path):
    lowered = path.lower()
    if any(v in lowered for v in VENDORED_PATHS):
        return False
    parts = lowered.split("/")
    if any(p in NON_SOURCE_DIRS for p in parts[:-1]):
        return False
    name = parts[-1]
    if name.endswith(".min.js"):
        return False
    return os.path.splitext(name)[1] in CODE_EXTENSIONS


def is_test(path):
    parts = path.lower().split("/")
    name = parts[-1]
    return (any(p in TEST_DIRS for p in parts[:-1])
            or name.startswith("test_")
            or name == "conftest.py"
            or "_test." in name
            or ".test." in name
            or ".spec." in name)


def is_bugfix(subject):
    return bool(BUGFIX_WORDS.search(subject)) and not NOT_BUG_WORDS.search(subject)


# a stricter bug-fix test: a fix word AND an issue/PR reference like #123
ISSUE_REF = re.compile(r"#\d+")


def is_strict_bugfix(subject):
    return is_bugfix(subject) and bool(ISSUE_REF.search(subject))