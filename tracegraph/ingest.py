"""Ingest a Python repo into a Relate graph (see schema.py).

Three passes:
  1. AST pass over every .py file: Function nodes, DEFINED_IN edges,
     CALLS edges between project functions, and — for test files —
     Test nodes with EXERCISES edges to the functions they call.
  2. Git pass: `git log --name-only` becomes Commit nodes, TOUCHED
     edges to files, and CHANGED_IN edges from every function defined
     in a touched file (file-level baseline; line-level blame via
     `git log -L` is a TODO for the build evenings).
  3. Issues pass: issues.json (if present at the repo root) becomes
     Issue nodes, MENTIONS edges to functions named in the text, and
     ABOUT edges to files named in the text.

Name resolution is deliberately simple: a call is linked when the
called name resolves, via the file's imports or its own module, to a
function defined somewhere in the repo. Unresolved calls are skipped.
"""
import ast
import json
import os
import subprocess

from . import schema


def module_name(repo, path):
    rel = os.path.relpath(path, repo)
    parts = rel[:-3].split(os.sep)  # strip .py
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def is_test_file(repo, path):
    rel = os.path.relpath(path, repo)
    base = os.path.basename(path)
    return base.startswith("test_") or f"{os.sep}tests{os.sep}" in rel


class FuncInfo:
    def __init__(self, name, module, path):
        self.name = name
        self.module = module
        self.path = path
        self.calls = []  # raw called names, resolved later


def parse_file(repo, path):
    """Return (functions, imports) for one .py file.

    imports maps local alias -> (module, original name) for
    `from x import y` statements, and alias -> module for `import x`.
    """
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    module = module_name(repo, path)
    imports = {}
    functions = []

    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                imports[a.asname or a.name] = (node.module, a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                imports[(a.asname or a.name).split(".")[0]] = (a.name, None)

    def collect_calls(fn_node):
        names = []
        for sub in ast.walk(fn_node):
            if isinstance(sub, ast.Call):
                if isinstance(sub.func, ast.Name):
                    names.append(sub.func.id)
                elif isinstance(sub.func, ast.Attribute):
                    names.append(sub.func.attr)
        return names

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info = FuncInfo(node.name, module, path)
            info.calls = collect_calls(node)
            functions.append(info)
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    info = FuncInfo(f"{node.name}.{item.name}", module, path)
                    info.calls = collect_calls(item)
                    functions.append(info)
    return functions, imports


def resolve(call_name, imports, own_module, index):
    """Resolve a called name to (name, module) in the function index."""
    base = call_name.split(".")[-1]
    if base in index.get(own_module, {}):
        return (base, own_module)
    if call_name in imports:
        mod, orig = imports[call_name]
        if orig and orig in index.get(mod, {}):
            return (orig, mod)
    for mod, funcs in index.items():
        if base in funcs:
            return (base, mod)
    return None


def git_commits(repo):
    """Yield commit dicts (oldest first) with touched file paths.

    Parses `git log --name-only` line by line: a `COMMIT<US>...` line
    (from --format) starts a commit; following non-empty lines are
    the files it touched. (A record-separator-in-format approach does
    not work: git prints the name-only list after the format block.)
    """
    fmt = "COMMIT%x1f%H%x1f%an%x1f%at%x1f%s"
    out = subprocess.run(
        ["git", "-C", repo, "log", "--reverse", f"--format={fmt}",
         "--name-only"],
        capture_output=True, text=True)
    if out.returncode != 0:
        return []
    commits = []
    current = None
    for line in out.stdout.splitlines():
        if line.startswith("COMMIT\x1f"):
            parts = line.split("\x1f")
            if len(parts) < 5:
                current = None
                continue
            current = {"hash": parts[1][:12], "author": parts[2],
                       "timestamp": int(parts[3]), "message": parts[4],
                       "files": []}
            commits.append(current)
        elif line.strip() and current is not None:
            current["files"].append(line.strip())
    return commits


def ingest(repo_path, db_path):
    """Build (or refresh) the Relate graph for repo_path at db_path."""
    import relate  # relate-db==1.5.0, pinned — see RELATE-NOTES.md

    repo = os.path.abspath(repo_path)
    py_files = []
    for dirpath, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for name in files:
            if name.endswith(".py"):
                py_files.append(os.path.join(dirpath, name))

    parsed = {}   # path -> (functions, imports)
    index = {}    # module -> {func_name: FuncInfo}
    for path in py_files:
        funcs, imports = parse_file(repo, path)
        parsed[path] = (funcs, imports)
        for f in funcs:
            index.setdefault(f.module, {})[f.name] = f

    conn = relate.connect(db_path)
    counts = {"files": 0, "functions": 0, "tests": 0, "commits": 0,
              "issues": 0, "edges": 0}

    def run(cypher, **params):
        cur = conn.execute(cypher, params)
        counts["edges"] += cur.stats.get("relationships_created", 0) \
            if hasattr(cur, "stats") and cur.stats else 0

    # Phase A: create every File and Function node first. Edge
    # statements MATCH on both endpoints, so all nodes must exist
    # before any edge is written (os.walk order is not guaranteed).
    for path in py_files:
        rel_path = os.path.relpath(path, repo)
        run(schema.MERGE_FILE, path=rel_path)
        counts["files"] += 1
        funcs, _imports = parsed[path]
        for f in funcs:
            run(schema.MERGE_FUNCTION, name=f.name, module=f.module,
                file=rel_path)
            counts["functions"] += 1

    # Phase B: edges — DEFINED_IN, CALLS, and tests with EXERCISES.
    for path in py_files:
        rel_path = os.path.relpath(path, repo)
        funcs, imports = parsed[path]
        for f in funcs:
            run(schema.LINK_DEFINED_IN, func=f.name, module=f.module,
                path=rel_path)
            for call in f.calls:
                target = resolve(call, imports, f.module, index)
                if target and target != (f.name, f.module):
                    run(schema.LINK_CALLS, src=f.name, src_module=f.module,
                        dst=target[0], dst_module=target[1])
        if is_test_file(repo, path):
            for f in funcs:
                if f.name.startswith("test_"):
                    run(schema.MERGE_TEST, name=f.name, file=rel_path)
                    counts["tests"] += 1
                    for call in f.calls:
                        target = resolve(call, imports, f.module, index)
                        if target:
                            run(schema.LINK_EXERCISES, test=f.name,
                                func=target[0], module=target[1])

    # Commits + TOUCHED + CHANGED_IN
    funcs_by_file = {}
    for funcs, _imports in parsed.values():
        for f in funcs:
            funcs_by_file.setdefault(
                os.path.relpath(f.path, repo), []).append(f)
    for commit in git_commits(repo):
        run(schema.MERGE_COMMIT, hash=commit["hash"],
            message=commit["message"], author=commit["author"],
            timestamp=commit["timestamp"])
        counts["commits"] += 1
        for rel_path in commit["files"]:
            if rel_path.endswith(".py"):
                run(schema.MERGE_FILE, path=rel_path)
                run(schema.LINK_TOUCHED, hash=commit["hash"], path=rel_path)
                for f in funcs_by_file.get(rel_path, []):
                    run(schema.LINK_CHANGED_IN, func=f.name,
                        module=f.module, hash=commit["hash"])

    # Issues
    issues_path = os.path.join(repo, "issues.json")
    if os.path.exists(issues_path):
        with open(issues_path, encoding="utf-8") as fh:
            issues = json.load(fh)
        for issue in issues:
            run(schema.MERGE_ISSUE, id=issue["id"], title=issue["title"],
                body=issue.get("body", ""), status=issue.get("status", ""))
            counts["issues"] += 1
            text = f"{issue['title']} {issue.get('body', '')}"
            for module, funcs in index.items():
                for fname in funcs:
                    if fname.split(".")[-1] in text:
                        run(schema.LINK_MENTIONS, issue=issue["id"],
                            func=fname, module=module)
            for path in py_files:
                rel_path = os.path.relpath(path, repo)
                if os.path.basename(rel_path) in text:
                    run(schema.LINK_ABOUT, issue=issue["id"], path=rel_path)

    # Communities: label propagation over the CALLS graph, written
    # back onto Function nodes (see tracegraph/clusters.py).
    from .clusters import compute_communities, write_back
    communities = compute_communities(conn)
    write_back(conn, communities)
    counts["communities"] = len(set(communities.values()))

    conn.close()
    return counts
