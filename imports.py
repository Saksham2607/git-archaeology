import json
import os
import posixpath
import re
import subprocess
from collections import defaultdict

from filters import is_test       # the same test-file rule the rest of the project uses

try:
    import tomllib          # reads Rust's Cargo.toml (built into Python 3.11 and newer)
except ImportError:
    tomllib = None

JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
C_EXT = (".c", ".h", ".cc", ".cpp", ".hpp", ".cxx", ".hh")
LANGS = {".py": "Python", ".java": "Java/Kotlin", ".kt": "Java/Kotlin", ".go": "Go", ".rs": "Rust"}
LANGS.update({e: "JavaScript/TypeScript" for e in JS_EXT})
LANGS.update({e: "C/C++" for e in C_EXT})

PY = re.compile(r"^\s*(?:from\s+(\.*)([\w.]*)\s+import\s+([\w*, ()]+)|import\s+([\w., ]+))", re.M)
JS = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)['"]([^'"\n]+)['"]""")
INC = re.compile(r'^\s*#\s*include\s*(?:"([^"]+)"|<([^>]+)>)', re.M)
JAVA = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+?)(?:\.\*)?\s*;?\s*$", re.M)
GO_BLOCK = re.compile(r"^\s*import\s*\((.*?)^\s*\)", re.M | re.S)
GO_ITEM = re.compile(r'^\s*(?:[\w.]+\s+)?"([^"\n]+)"', re.M)
GO_ONE = re.compile(r'^\s*import\s+(?:[\w.]+\s+)?"([^"\n]+)"', re.M)
RS_USE = re.compile(r"^([ \t]*)(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);", re.M)
RS_MOD = re.compile(r"^[ \t]*(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*;", re.M)

SYSTEM_HEADERS = set("""assert.h ctype.h errno.h float.h limits.h locale.h math.h setjmp.h signal.h stdarg.h stdbool.h
stddef.h stdint.h stdio.h stdlib.h string.h time.h inttypes.h wchar.h wctype.h complex.h fenv.h iso646.h stdalign.h
stdatomic.h stdnoreturn.h tgmath.h threads.h uchar.h unistd.h fcntl.h pthread.h dirent.h dlfcn.h netdb.h poll.h
sched.h semaphore.h strings.h termios.h utime.h wait.h arpa/inet.h netinet/in.h netinet/tcp.h sys/types.h sys/stat.h
sys/socket.h sys/time.h sys/wait.h sys/mman.h sys/select.h sys/ioctl.h sys/uio.h sys/un.h sys/resource.h
algorithm array atomic chrono condition_variable cstdint cstdio cstdlib cstring deque exception fstream functional
iostream list map memory mutex numeric queue set sstream stack string thread tuple type_traits unordered_map
unordered_set utility vector""".split())

# demo-like folders the architecture chart leaves out (same list as site/deps.js)
DEMO_DIRS = re.compile(r"(^|/)(playgrounds?|samples?|integration|fixtures?|e2e|demos?|benchmarks?|bench)(/|$)", re.I)

ASSET_OR_DATA = (".css", ".scss", ".sass", ".less", ".json", ".svg", ".png", ".jpg", ".jpeg", ".gif",
                 ".html", ".md", ".txt", ".vue", ".svelte", ".node", ".wasm", ".graphql", ".yml", ".yaml")





# ---------------------------------------------------------------- reading the repository

def list_tree(git_dir):
    """Every file at HEAD as (size, path, blob id)."""
    out = subprocess.run(["git", "-c", "core.quotePath=false", "ls-tree", "-r", "-l", "HEAD"],
                         cwd=git_dir, capture_output=True, text=True, check=True, timeout=60).stdout
    items = []
    for line in out.splitlines():
        meta, path = line.split("\t", 1)
        _, kind, sha, size = meta.split()
        if kind == "blob" and size.isdigit():
            items.append((int(size), path, sha))
    return items


def read_blobs(git_dir, chosen):
    """Read the text of the files in `chosen` (a list of (path, blob id)) in one git call."""
    if not chosen:
        return {}
    data = subprocess.run(["git", "cat-file", "--batch"], cwd=git_dir,
                          input=("\n".join(sha for _, sha in chosen) + "\n").encode(),
                          capture_output=True, check=True, timeout=120).stdout
    texts, pos = {}, 0
    for path, _ in chosen:
        nl = data.index(b"\n", pos)
        size = int(data[pos:nl].split()[2])
        texts[path] = data[nl + 1:nl + 1 + size].decode("utf-8", "ignore")
        pos = nl + 1 + size + 1
    return texts


def pick_sources(tree, wanted, cap=30_000_000):
    """Source files up to 1 MB each, small ones first, 30 MB in total, at most 4000 files."""
    items = sorted((size, path, sha) for size, path, sha in tree if path in wanted and size <= 1_000_000)
    chosen, total = [], 0
    for size, path, sha in items[:4000]:
        if total + size > cap:
            break
        chosen.append((path, sha))
        total += size
    return chosen


MANIFESTS = ("package.json", "go.mod", "Cargo.toml", "jsconfig.json")


def pick_manifests(tree):
    """The small project files that say what packages exist and how they are named."""
    chosen = []
    for size, path, sha in tree:
        name = posixpath.basename(path)
        wanted = name in MANIFESTS or (name.startswith("tsconfig") and name.endswith(".json"))
        if wanted and size <= 300_000 and "node_modules" not in path.split("/"):
            chosen.append((path, sha))
    return chosen[:2000]


def closest(cands, importer):
    """Of several possible files, the one nearest the importer (None if two are equally near)."""
    cands = sorted(set(cands))
    if len(cands) == 1:
        return cands[0]
    here = importer.split("/")
    score = [(len(os.path.commonprefix([here, c.split("/")])), c) for c in cands]
    score.sort(reverse=True)
    return score[0][1] if score[0][0] > score[1][0] else None


# ---------------------------------------------------------------- JavaScript / TypeScript

def strip_json_comments(text):
    """tsconfig files may contain // and /* */ comments and trailing commas."""
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S)
    return re.sub(r",(\s*[}\]])", r"\1", text)


class JsResolver:
    def __init__(self, paths, manifests, known):
        self.paths = paths
        self.known = known          # every file in the repository, drawn or not
        self.outside = False        # the last import pointed at a real file that is not drawn (examples, vendor...)
        self.packages = {}        # package name -> (folder, package.json contents)
        self.configs = {}         # tsconfig path -> parsed contents
        self.entry_cache = {}
        for path, text in manifests.items():
            base = posixpath.basename(path)
            try:
                if base == "package.json":
                    info = json.loads(text)
                    name = info.get("name") if isinstance(info, dict) else None
                    folder = posixpath.dirname(path)
                    if isinstance(name, str) and name:
                        old = self.packages.get(name)
                        if old is None or len(folder) < len(old[0]):
                            self.packages[name] = (folder, info)
                elif base.endswith(".json"):
                    info = json.loads(strip_json_comments(text))
                    if isinstance(info, dict):
                        self.configs[path] = info
            except ValueError:
                pass
        # path aliases from tsconfig/jsconfig files: (folder, root for the targets, [(pattern, [targets])])
        self.aliases = []
        self.base_urls = []
        for path in self.configs:
            eff = self.effective(path, 0)
            folder = posixpath.dirname(path)
            if eff.get("paths"):
                items = [(pat, tg) for pat, tg in eff["paths"].items() if isinstance(tg, list)]
                self.aliases.append((folder, eff["paths_root"], items))
            if eff.get("base") is not None:
                self.base_urls.append((folder, eff["base"]))

    def effective(self, path, depth):
        """The baseUrl and paths of a tsconfig, including what it inherits through "extends"."""
        cfg = self.configs.get(path, {})
        opts = cfg.get("compilerOptions") if isinstance(cfg.get("compilerOptions"), dict) else {}
        folder = posixpath.dirname(path)
        result = {}
        parent = cfg.get("extends")
        if isinstance(parent, str) and parent.startswith(".") and depth < 4:
            target = posixpath.normpath(posixpath.join(folder, parent))
            for cand in (target, target + ".json"):
                if cand in self.configs:
                    result = dict(self.effective(cand, depth + 1))
                    break
        if isinstance(opts.get("baseUrl"), str):
            result["base"] = posixpath.normpath(posixpath.join(folder, opts["baseUrl"]))
        if isinstance(opts.get("paths"), dict):
            result["paths"] = opts["paths"]
            result["paths_root"] = result.get("base") if result.get("base") is not None else folder
        return result

    def file_for(self, target):
        """The source file a path like 'src/foo' means (adds extensions, tries /index)."""
        target = posixpath.normpath(target)
        if target == ".":
            target = ""                       # require("..") from a sub-folder means the main file of the folder above
        root, ext = posixpath.splitext(target)
        cands = ([target] + [target + e for e in JS_EXT] if target else []) + \
                [posixpath.join(target, "index" + e) for e in JS_EXT]
        if ext in (".js", ".jsx", ".mjs", ".cjs"):
            cands += [root + ".ts", root + ".tsx"]
        hit = next((c for c in cands if c in self.paths), None)
        if hit is None and any(c in self.known for c in cands):
            self.outside = True               # it exists, it just is not part of the source we draw
        return hit

    def package_entry(self, name):
        """The main source file of a package that lives in this repository."""
        if name in self.entry_cache:
            return self.entry_cache[name]
        folder, info = self.packages[name]
        rels = [info.get(k) for k in ("source", "module", "main", "types", "typings") if isinstance(info.get(k), str)]
        exports = info.get("exports")
        if isinstance(exports, dict) and "." in exports:
            exports = exports["."]
        if isinstance(exports, str):
            rels.append(exports)
        elif isinstance(exports, dict):
            rels += [v for v in exports.values() if isinstance(v, str)]
        rels += ["src/index", "index", "lib/index", "src/main", "src/" + posixpath.basename(folder)]
        found = None
        for rel in rels:
            found = self.file_for(posixpath.join(folder, rel))
            if found:
                break
        if not found:
            under = [p for p in self.paths if p.startswith(folder + "/")] if folder else list(self.paths)
            found = min(under, key=lambda p: (p.count("/"), p)) if under else None
        self.entry_cache[name] = found
        return found

    def resolve(self, path, spec):
        """Returns (file or None, whether this import looks like it points inside the project)."""
        self.outside = False
        root_ext = posixpath.splitext(spec)[1]
        counts = root_ext == "" or root_ext in JS_EXT
        if spec.startswith("."):
            target = self.file_for(posixpath.join(posixpath.dirname(path), spec))
            return target, counts and root_ext not in ASSET_OR_DATA
        # path aliases such as "@/components/Button" or "~/utils"
        best = None
        for folder, root, items in self.aliases:
            if (folder == "" or path.startswith(folder + "/")) and (best is None or len(folder) > len(best[0])):
                best = (folder, root, items)
        if best:
            for pattern, targets in best[2]:
                star = pattern.find("*")
                if star < 0:
                    match = "" if spec == pattern else None
                else:
                    head, tail = pattern[:star], pattern[star + 1:]
                    ok = spec.startswith(head) and spec.endswith(tail) and len(spec) >= len(head) + len(tail)
                    match = spec[len(head):len(spec) - len(tail)] if ok else None
                if match is None:
                    continue
                for target in targets:
                    found = self.file_for(posixpath.join(best[1], target.replace("*", match)))
                    if found:
                        return found, True
                return None, counts
        # packages of this repository (npm workspaces / monorepos), e.g. "@vue/shared"
        parts = spec.split("/")
        for k in range(len(parts), 0, -1):
            name = "/".join(parts[:k])
            if name in self.packages:
                rest = "/".join(parts[k:])
                folder = self.packages[name][0]
                if rest:
                    found = self.file_for(posixpath.join(folder, rest)) or self.file_for(posixpath.join(folder, "src", rest))
                    if found:
                        return found, True
                return self.package_entry(name), True
        # bare names that start from a tsconfig "baseUrl"
        for folder, base in self.base_urls:
            if folder == "" or path.startswith(folder + "/"):
                found = self.file_for(posixpath.join(base, spec))
                if found:
                    return found, True
        return None, False

    def targets(self, path, text):
        found, local, resolved = [], 0, 0
        for spec in JS.findall(text):
            target, is_local = self.resolve(path, spec)
            if is_local:
                local += 1
                resolved += 1 if (target or self.outside) else 0
            found.append(target)
        return found, local, resolved


# ---------------------------------------------------------------- Python

class PyResolver:
    def __init__(self, paths):
        self.paths = paths
        files = [p for p in paths if p.endswith(".py")]
        packages = {posixpath.dirname(p) for p in files if posixpath.basename(p) == "__init__.py"}
        self.exact = defaultdict(list)      # "pkg.mod" -> [(file, import root, is inside a package)]
        self.ending = defaultdict(list)     # "mod.sub" (two or more parts) -> [file]
        self.tops = set()                   # names of the project's own top-level packages
        for p in files:
            folder = posixpath.dirname(p)
            in_pkg = folder in packages
            if in_pkg:
                top = folder
                while top and posixpath.dirname(top) in packages:
                    top = posixpath.dirname(top)
                root = posixpath.dirname(top)
            else:
                root = folder
            rel = p[:-3][len(root) + 1:] if root else p[:-3]
            if rel.endswith("/__init__"):
                rel = rel[:-9]
            elif rel == "__init__":
                continue
            name = rel.replace("/", ".")
            self.exact[name].append((p, root, in_pkg))
            parts = name.split(".")
            if in_pkg:
                self.tops.add(parts[0])
            for k in range(len(parts) - 1):
                self.ending[".".join(parts[k:])].append(p)

    def lookup(self, key, importer):
        """The file for a dotted name like 'click.core'."""
        cands = self.exact.get(key)
        if cands:
            here = posixpath.dirname(importer)
            # a loose single-name module only counts when it sits next to the importer
            ok = [p for p, root, in_pkg in cands if in_pkg or "." in key or root == here]
            if ok:
                return closest(ok, importer)
        if "." in key and key in self.ending:
            return closest(self.ending[key], importer)
        return None

    def module_file(self, folder_path):
        """'src/click/core' -> src/click/core.py or src/click/core/__init__.py"""
        for c in (folder_path + ".py", folder_path + "/__init__.py"):
            if c in self.paths:
                return c
        return None

    def targets(self, path, text):
        found, local, resolved = [], 0, 0
        for dots, mod, names, plain in PY.findall(text):
            if plain:
                for name in plain.split(","):
                    name = name.strip().split(" as ")[0].strip()
                    if not name:
                        continue
                    target = self.lookup(name, path)
                    if target or name.split(".")[0] in self.tops:
                        local += 1
                        resolved += 1 if target else 0
                    found.append(target)
                continue
            subs = [n.strip().split(" as ")[0] for n in names.replace("(", " ").replace(")", " ").split(",")]
            subs = [n for n in subs if n and n != "*"]
            if dots:
                folder = posixpath.dirname(path)
                for _ in range(len(dots) - 1):
                    folder = posixpath.dirname(folder)
                base = posixpath.join(folder, *mod.split(".")) if mod else folder
                first = self.module_file(base) if mod else (base + "/__init__.py" if base + "/__init__.py" in self.paths else None)
                sub_files = [self.module_file(posixpath.join(base, n)) for n in subs]
                is_local = True
            else:
                first = self.lookup(mod, path)
                sub_files = [self.lookup(mod + "." + n, path) for n in subs]
                is_local = first is not None or mod.split(".")[0] in self.tops
            hits = [f for f in sub_files if f]
            if first and (not hits or len(hits) < len(subs) or not first.endswith("__init__.py")):
                hits.append(first)       # "from pkg import name" where name lives in pkg itself
            if is_local:
                local += 1
                resolved += 1 if hits else 0
            found += hits
        return found, local, resolved


# ---------------------------------------------------------------- Go

class GoResolver:
    def __init__(self, paths, manifests, known):
        self.modules = []             # (module path, folder), longest first
        for path, text in manifests.items():
            if posixpath.basename(path) == "go.mod":
                m = re.search(r"^\s*module\s+(\S+)", text, re.M)
                if m:
                    self.modules.append((m.group(1).strip('"'), posixpath.dirname(path)))
        self.modules.sort(key=lambda x: -len(x[0]))
        self.by_folder = defaultdict(list)
        for p in paths:
            if p.endswith(".go") and not p.endswith("_test.go"):
                self.by_folder[posixpath.dirname(p)].append(p)
        self.known_folders = {posixpath.dirname(p) for p in known if p.endswith(".go")}

    def targets(self, path, text):
        specs = GO_ONE.findall(text)
        for block in GO_BLOCK.findall(text):
            specs += GO_ITEM.findall(block)
        found, local, resolved = [], 0, 0
        for spec in specs:
            for module, folder in self.modules:
                if spec == module or spec.startswith(module + "/"):
                    rest = spec[len(module):].lstrip("/")
                    pkg = posixpath.normpath(posixpath.join(folder, rest)) if (folder or rest) else ""
                    pkg = "" if pkg == "." else pkg
                    files = sorted(self.by_folder.get(pkg, []))
                    local += 1
                    if files:
                        resolved += 1
                        named = [f for f in files if posixpath.basename(f) == posixpath.basename(pkg) + ".go"]
                        found.append((named or files)[0])     # a Go import means a whole folder; show one file of it
                    elif pkg in self.known_folders:
                        resolved += 1                 # a real folder, just not one we draw (vendor, examples)
                    break
        return found, local, resolved


# ---------------------------------------------------------------- Rust

def expand_use(body):
    """'a::{b, c::d}' -> ['a::b', 'a::c::d']"""
    body = re.sub(r"//[^\n]*", "", body)
    body = re.sub(r"\s+as\s+\w+", "", body)
    body = "".join(body.split())
    out = []

    def walk(prefix, text):
        parts, depth, cur = [], 0, ""
        for ch in text:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            if ch == "," and depth == 0:
                parts.append(cur)
                cur = ""
            else:
                cur += ch
        parts.append(cur)
        for part in parts:
            if not part:
                continue
            i, j = part.find("{"), part.rfind("}")
            if i < 0 or j < i:
                out.append(prefix + part.replace("{", "").replace("}", ""))
            else:
                walk(prefix + part[:i], part[i + 1:j])

    walk("", body)
    return out


class RustResolver:
    def __init__(self, paths, manifests):
        self.paths = paths
        self.crates = {}              # name used in code -> main file of that crate
        self.crate_roots = []         # (folder, main file)
        if tomllib is None:
            return
        for path, text in manifests.items():
            if posixpath.basename(path) != "Cargo.toml":
                continue
            try:
                info = tomllib.loads(text)
            except ValueError:
                continue
            package = info.get("package")
            if not isinstance(package, dict) or not package.get("name"):
                continue
            folder = posixpath.dirname(path)
            lib = info.get("lib") if isinstance(info.get("lib"), dict) else {}
            name = str(lib.get("name") or package["name"]).replace("-", "_")
            tries = ([lib["path"]] if lib.get("path") else []) + ["src/lib.rs", "src/main.rs"]
            for rel in tries:
                main = posixpath.normpath(posixpath.join(folder, rel))
                if main in paths:
                    self.crates[name] = main
                    self.crate_roots.append((folder, main))
                    break

    def prepare(self, texts):
        """Learn which file declares which (`mod x;`), so every file can find the root of its crate."""
        self.declared_by = {}
        for path, text in texts.items():
            if path.endswith(".rs"):
                for name in RS_MOD.findall(text):
                    c = self.child(path, name)
                    if c and c not in self.declared_by:
                        self.declared_by[c] = path

    def crate_main(self, path):
        """The first file of the crate this file belongs to (found by following `mod` declarations upward)."""
        for _ in range(60):
            nxt = getattr(self, "declared_by", {}).get(path)
            if not nxt:
                break
            path = nxt
        return path

    @staticmethod
    def own_folder(file):
        """Where the sub-modules of this file live."""
        if posixpath.basename(file) in ("mod.rs", "lib.rs", "main.rs"):
            return posixpath.dirname(file)
        return file[:-3]

    def child(self, file, name):
        folder = self.own_folder(file)
        for c in (posixpath.join(folder, name + ".rs"), posixpath.join(folder, name, "mod.rs")):
            if c in self.paths:
                return c
        return None

    def module_in(self, folder):
        for name in ("mod.rs", "lib.rs", "main.rs"):
            c = posixpath.join(folder, name)
            if c in self.paths:
                return c
        sibling = folder + ".rs"
        return sibling if sibling in self.paths else None

    def parent(self, file):
        if posixpath.basename(file) in ("lib.rs", "main.rs"):
            return None
        if posixpath.basename(file) == "mod.rs":
            return self.module_in(posixpath.dirname(posixpath.dirname(file)))
        return self.module_in(posixpath.dirname(file))

    def walk(self, start, rest):
        cur = start
        for seg in rest:
            nxt = self.child(cur, seg)
            if not nxt:
                break
            cur = nxt
        return cur

    def targets(self, path, text):
        found, local, resolved = [], 0, 0
        for name in RS_MOD.findall(text):
            local += 1
            target = self.child(path, name)
            resolved += 1 if target else 0
            found.append(target)
        main = self.crate_main(path)
        for indent, body in RS_USE.findall(text):
            for use in expand_use(body):
                parts = [s for s in use.split("::") if s and s != "*"]
                segs = parts[:1] + [s for s in parts[1:] if s != "self"]
                if not segs:
                    continue
                first = segs[0]
                if first == "super" and indent:
                    continue                 # inside an inline `mod tests { ... }`: super is this same file
                if first == "crate":
                    start, rest = main, segs[1:]
                elif first == "self":
                    start, rest = path, segs[1:]
                elif first == "super":
                    start, k = self.parent(path), 1
                    while start and k < len(segs) and segs[k] == "super":
                        start, k = self.parent(start), k + 1
                    rest = segs[k:]
                elif first in self.crates:
                    start, rest = self.crates[first], segs[1:]
                elif self.child(path, first):
                    start, rest = path, segs
                else:
                    continue                 # a library from outside the project
                local += 1
                target = self.walk(start, rest) if start else None
                resolved += 1 if target else 0
                found.append(target)
        return found, local, resolved


# ---------------------------------------------------------------- C and Java (unchanged ideas)

def dotted_index(paths, exts):
    """Map 'pkg.sub.mod' (and its shorter endings) to the files with that name."""
    idx = defaultdict(set)
    for p in paths:
        stem, ext = posixpath.splitext(p)
        if ext in exts:
            parts = stem.removesuffix("/__init__").split("/")
            for k in range(len(parts)):
                idx[".".join(parts[k:])].add(p)
    return idx


def one(idx, key):
    hits = idx.get(key)
    return next(iter(hits)) if hits and len(hits) == 1 else None


def c_targets(path, text, paths, by_name):
    """#include "x.h" and #include <dir/x.h>. Returns (files, includes that look local, includes matched).

    An include that sits inside #if / #ifdef (for example "only for this chip" or "only for this compiler") and
    cannot be matched is not counted as a miss, because we cannot know whether that branch is ever used."""
    found, local, resolved = [], 0, 0
    depth, guard, first = 0, 0, None           # how deep inside #if we are; depth of the file's own include guard
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("#"):
            continue
        m = re.match(r"#\s*(\w+)\s*(.*)", line)
        if not m:
            continue
        word, rest = m.group(1), m.group(2)
        if word in ("if", "ifdef", "ifndef"):
            depth += 1
            if first is None:
                first = (word, rest.split()[0] if rest.split() else "")
            continue
        if word == "endif":
            depth = max(0, depth - 1)
            continue
        if word == "define":
            if first and first[0] == "ifndef" and rest.split()[:1] == [first[1]] and guard == 0 and depth == 1:
                guard = 1                       # "#ifndef X_H / #define X_H": the whole file is wrapped in a guard
            first = first or ("", "")
            continue
        if first is None:
            first = ("", "")
        if word != "include":
            continue
        inc = re.match(r'(?:"([^"]+)"|<([^>]+)>)', rest)
        if not inc:
            continue
        quoted, angled = inc.group(1), inc.group(2)
        spec = quoted or angled
        if angled and spec in SYSTEM_HEADERS:
            continue
        conditional = depth > guard
        near = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec)) if quoted else None
        if near and near in paths:
            found.append(near)
            local += 1
            resolved += 1
            continue
        hits = [p for p in by_name.get(posixpath.basename(spec), []) if p == spec or p.endswith("/" + spec)]
        if hits:
            here = path.split("/")
            found.append(max(hits, key=lambda p: len(os.path.commonprefix([here, p.split("/")]))))
            local += 1
            resolved += 1
        elif quoted and not conditional:
            local += 1                      # a quoted include we could not place (generated or system header)
    return found, local, resolved


def java_targets(text, idx):
    found = []
    for name in JAVA.findall(text):
        parts = name.split(".")
        for drop in range(3):
            if len(parts) - drop >= 2:
                hit = one(idx, ".".join(parts[:len(parts) - drop]))
                if hit:
                    found.append(hit)
                    break
    return found


# ---------------------------------------------------------------- putting it together

def find_imports(git_dir, paths):
    """Return (sorted list of (importer, imported) file pairs, per-language counts).

    The counts say how many imports pointed at files inside the project ("local") and how many of
    those we could match to a file ("resolved"), so the page can show how complete the picture is."""
    paths = set(paths)
    tree = list_tree(git_dir)
    texts = read_blobs(git_dir, pick_sources(tree, paths))
    manifests = read_blobs(git_dir, pick_manifests(tree))
    known = {path for _, path, _ in tree}
    js = JsResolver(paths, manifests, known)
    py = PyResolver(paths)
    go = GoResolver(paths, manifests, known)
    rust = RustResolver(paths, manifests)
    rust.prepare(texts)
    jv_idx = dotted_index(paths, {".java", ".kt"})
    by_name = defaultdict(list)
    for p in paths:
        by_name[posixpath.basename(p)].append(p)
    edges, support = set(), {}
    for path, text in texts.items():
        ext = posixpath.splitext(path)[1].lower()
        lang = LANGS.get(ext)
        if not lang:
            continue
        local = resolved = None
        try:
            if ext == ".py":
                found, local, resolved = py.targets(path, text)
            elif ext in JS_EXT:
                found, local, resolved = js.targets(path, text)
            elif ext == ".go":
                found, local, resolved = go.targets(path, text)
            elif ext == ".rs":
                found, local, resolved = rust.targets(path, text)
            elif ext in C_EXT:
                found, local, resolved = c_targets(path, text, paths, by_name)
            else:
                found = java_targets(text, jv_idx)
        except Exception:
            continue        # one file we cannot read must not stop the others
        s = support.setdefault(lang, {"files": 0, "links": 0})
        s["files"] += 1
        if is_test(path) or DEMO_DIRS.search(path):
            local = None                    # the match percentage describes what the chart draws, not tests or demos
        if local is not None:
            s["local"] = s.get("local", 0) + local
            s["resolved"] = s.get("resolved", 0) + resolved
        for t in found:
            if t and t != path and t in paths and (path, t) not in edges:
                edges.add((path, t))
                s["links"] += 1
    return sorted(edges), support