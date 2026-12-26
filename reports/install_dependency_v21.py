import ast, json, re, sys, traceback
from pathlib import Path

root = Path(r"C:\CreatorStudioAI")
agent = root / "agent"
target = agent / "app" / "dependency_intelligence.py"
backup = Path(sys.argv[1])
db = agent / "jarvis.sqlite3"

original = target.read_text(encoding="utf-8-sig")
tree = ast.parse(original)
lines = original.splitlines()

replacements = {
"_python_candidates": r'''
def _python_candidates(module, source, files=None):
    module = (module or "").strip()
    if not module:
        return []
    dots = len(module) - len(module.lstrip("."))
    tail = module[dots:]
    src = PurePosixPath(source)
    bases = []
    if dots:
        base = src.parent
        for _ in range(max(0, dots - 1)):
            base = base.parent
        bases.append(base)
    else:
        # Bare imports can resolve to sibling modules before root modules.
        bases.append(src.parent)
        bases.append(PurePosixPath("."))
    result = []
    for base in bases:
        stem = base.joinpath(*tail.split(".")) if tail else base
        text = _normalise(str(stem))
        if not text:
            continue
        for candidate in (text + ".py", text + "/__init__.py"):
            if candidate not in result:
                result.append(candidate)
    return result
''',
"_ts_candidates": r'''
def _ts_candidates(module, source, files=None, project_root=None):
    if not module:
        return []
    result = []
    if module.startswith("."):
        stem = _normalise(str(PurePosixPath(source).parent / module))
        if stem:
            if PurePosixPath(stem).suffix:
                result.append(stem)
            else:
                result.extend(stem + ext for ext in _TS_EXTS)
                result.extend(stem + "/index" + ext for ext in _TS_EXTS)
    elif project_root is not None:
        # Read TypeScript path mappings without executing configuration code.
        for config in (Path(project_root) / "frontend" / "tsconfig.json",
                       Path(project_root) / "tsconfig.json"):
            if not config.is_file():
                continue
            try:
                text = config.read_text(encoding="utf-8-sig")
                text = re.sub(r"/\\*.*?\\*/|(^|\\s)//.*?$", "", text, flags=re.M|re.S)
                data = json.loads(text)
                options = data.get("compilerOptions", {})
                base = (config.parent / options.get("baseUrl", ".")).resolve()
                paths = options.get("paths", {})
                for pattern, targets in paths.items():
                    if "*" in pattern:
                        before, after = pattern.split("*", 1)
                        if not (module.startswith(before) and module.endswith(after)):
                            continue
                        middle = module[len(before):len(module)-len(after) if after else None]
                    elif module == pattern:
                        middle = ""
                    else:
                        continue
                    for destination in targets:
                        candidate = str(base / destination.replace("*", middle))
                        candidate = _normalise(candidate.replace(str(Path(project_root)), "").lstrip("\\\\/"))
                        if candidate:
                            result.extend([candidate + ext for ext in _TS_EXTS])
                            result.extend(candidate + "/index" + ext for ext in _TS_EXTS)
            except Exception:
                continue
    return list(dict.fromkeys(result))
''',
"_installed_packages": r'''
def _installed_packages(project_root=None):
    packages = set()
    try:
        packages.update(importlib.metadata.packages_distributions().keys())
    except Exception:
        pass
    if project_root is None:
        return packages
    root = Path(project_root)
    envs = [root / ".venv", root / "agent" / ".venv",
            root / "video_env", root / "vision_env"]
    site_dirs = []
    for env in envs:
        site_dirs.extend(env.glob("Lib/site-packages"))
        site_dirs.extend(env.glob("lib/python*/site-packages"))
    for site in site_dirs:
        try:
            for dist in importlib.metadata.distributions(path=[str(site)]):
                top = dist.read_text("top_level.txt") or ""
                packages.update(x.strip() for x in top.splitlines() if x.strip())
                name = dist.metadata.get("Name", "")
                if name:
                    packages.add(name.lower().replace("-", "_"))
        except Exception:
            continue
    return packages
''',
"_load": r'''
def _load(db_path):
    con = sqlite3.connect(str(db_path))
    try:
        files = {r[0].replace("\\\\", "/") for r in con.execute("SELECT path FROM project_files") if _active(r[0])}
        imports = con.execute("SELECT path, imported_module, line FROM project_imports").fetchall()
    finally:
        con.close()

    # The database is stored under agent/, while indexed paths are relative
    # to the CreatorStudioAI project root.
    project_root = Path(db_path).resolve().parent.parent
    installed = _installed_packages(project_root)
    stdlib = getattr(sys, "stdlib_module_names", set())
    edges, unresolved, classifications = [], [], []
    seen = set()
    active_records = 0

    for source, raw_module, line in imports:
        source = (source or "").replace("\\\\", "/")
        if source not in files:
            continue
        module = (raw_module or "").strip()
        if not module:
            continue
        active_records += 1
        is_python = source.lower().endswith(".py")
        if is_python:
            candidates = _python_candidates(module, source)
        else:
            candidates = _ts_candidates(module, source, files, project_root)

        target = next((c for c in candidates if c in files), None)
        if target and target != source:
            key = (source, target, line, module)
            if key not in seen:
                seen.add(key)
                edges.append({"source": source, "target": target, "line": line,
                              "import": module, "confidence": "confirmed_static_import"})
            classifications.append({"source": source, "import": module, "status": "local"})
            continue

        if is_python:
            top = module.lstrip(".").split(".")[0]
            if not module.startswith(".") and top in stdlib:
                status = "standard_library"
            elif not module.startswith(".") and (
                top in installed or top.lower().replace("-", "_") in installed
            ):
                status = "third_party"
            else:
                status = "unresolved_local_candidate"
        elif module.startswith("."):
            status = "unresolved_local"
        else:
            status = "third_party_or_alias"

        item = {"source": source, "line": line, "import": module, "status": status}
        unresolved.append(item)
        classifications.append({"source": source, "import": module, "status": status})

    counts = defaultdict(int)
    for item in classifications:
        counts[item["status"]] += 1
    return files, edges, unresolved, dict(counts), len(imports), active_records
''',
"build_report": r'''
def build_report(db_path):
    files, edges, unresolved, counts, total, active = _load(db_path)
    classified = sum(counts.values())
    unresolved_local = counts.get("unresolved_local_candidate", 0) + counts.get("unresolved_local", 0)
    return {
        "status": "ok", "version": 2,
        "active_file_count": len(files),
        "total_import_records": total,
        "active_import_records": active,
        "confirmed_static_import_edges": len(edges),
        "unresolved_import_count": unresolved_local,
        "unresolved_record_count": len(unresolved),
        "import_classification_counts": counts,
        "coverage": {
            "classified_import_records": classified,
            "total_import_records": active,
            "classification_ratio": round(classified / active, 4) if active else 1.0
        },
        "edges": edges, "unresolved": unresolved[:500],
        "scope": "Indexed project files only; historical backups and frontend_review are excluded.",
        "limitations": [
            "Dynamic imports, reflection, runtime plugin loading, and constructed paths may be missed.",
            "Python package detection depends on installed distribution metadata.",
            "Bare JavaScript imports require configuration or package metadata to resolve conclusively.",
            "Frontend/backend API relationships are not asserted as confirmed dependency edges."
        ]
    }
'''
,
"impact_report": r"""
def impact_report(db_path, path):
    if (not isinstance(path, str) or not path or len(path) > 500 or "\x00" in path or ":" in path
            or path.startswith(("/", "\\")) or ".." in PurePosixPath(path.replace("\\", "/")).parts):
        raise ValueError("Provide a safe project-relative path without '..' or an absolute path.")
    path = path.replace("\\", "/").strip("/")
    files, edges, _, _, _, _ = _load(db_path)
    if path not in files:
        return {"status": "not_found_or_excluded", "path": path, "direct_dependents": [],
                "transitive_dependents": [], "message": "Path is not present in the active indexed project."}
    reverse = defaultdict(set)
    for edge in edges:
        reverse[edge["target"]].add(edge["source"])
    distances = {}
    queue = deque([(path, 0)])
    while queue:
        node, distance = queue.popleft()
        for parent in sorted(reverse.get(node, ())):
            if parent == path or parent in distances:
                continue
            distances[parent] = distance + 1
            queue.append((parent, distance + 1))
    direct = sorted(name for name, distance in distances.items() if distance == 1)
    transitive = [{"path": name, "distance": distance}
                  for name, distance in sorted(distances.items(), key=lambda item: (item[1], item[0])) if distance > 1]
    return {"status": "ok", "path": path, "direct_dependents": direct,
            "transitive_dependents": transitive, "dependent_count": len(distances),
            "confidence": "confirmed_static_imports_only",
            "limitations": ["Dynamic imports, reflection, runtime plugin loading, and constructed paths may be missed.",
                            "Only indexed active files are considered."]}
"""

}

# Replace complete top-level function definitions from bottom to top.
ranges = {}
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in replacements:
        ranges[node.name] = (node.lineno - 1, node.end_lineno)

missing = set(replacements) - set(ranges)
if missing:
    raise RuntimeError("Expected functions missing: " + ", ".join(sorted(missing)))

updated = original
for name, (start, end) in sorted(ranges.items(), key=lambda x: x[1][0], reverse=True):
    replacement = replacements[name].strip("\n")
    updated_lines = updated.splitlines()
    # Reparse to obtain correct line ranges after each replacement.
    current_tree = ast.parse(updated)
    node = next(n for n in current_tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    updated_lines[node.lineno-1:node.end_lineno] = replacement.splitlines()
    updated = "\n".join(updated_lines) + "\n"

# Add only the imports required by the new implementation.
if "\nimport json\n" not in updated:
    updated = updated.replace("import importlib.metadata",
                              "import importlib.metadata\nimport json\nimport re")
if "from pathlib import Path, PurePosixPath" not in updated:
    updated = updated.replace("from pathlib import PurePosixPath",
                              "from pathlib import Path, PurePosixPath")

try:
    compile(updated, str(target), "exec")
    target.write_text(updated, encoding="utf-8-sig")

    sys.path.insert(0, str(agent))
    import app.dependency_intelligence as di
    import importlib
    di = importlib.reload(di)

    # Candidate-resolution regression checks against real indexed files.
    con = __import__("sqlite3").connect(str(db))
    try:
        indexed = {r[0].replace("\\", "/") for r in con.execute("SELECT path FROM project_files")}
    finally:
        con.close()

    checks = {}
    checks["python_sibling_common"] = any(
        c in indexed for c in di._python_candidates(
            "common", ".claude/skills/ai-video-editor/ai-video-editor/scripts/captions.py"
        )
    )
    checks["python_package_sc_cli"] = any(
        c in indexed for c in di._python_candidates(
            "sc.cli", ".claude/skills/stream-clips/stream-clips/scripts/main.py"
        )
    )
    checks["typescript_app_css"] = any(
        c in indexed for c in di._ts_candidates(
            "./App.css", "frontend/src/App.tsx", indexed, root
        )
    )

    report = di.build_report(db)
    checks["active_coverage_consistent"] = (
        report["coverage"]["classified_import_records"] ==
        report["active_import_records"]
    )
    checks["impact_regression"] = (
        di.impact_report(db, "frontend/src/api.ts").get("dependent_count") == 2
    )

    print(json.dumps({
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "report": {
            "active_files": report["active_file_count"],
            "all_import_records": report["total_import_records"],
            "active_import_records": report["active_import_records"],
            "confirmed_edges": report["confirmed_static_import_edges"],
            "unresolved_local": report["unresolved_import_count"],
            "unresolved_records": report["unresolved_record_count"],
            "coverage": report["coverage"]
        }
    }, indent=2))

    if not all(checks.values()):
        raise RuntimeError("One or more regression checks failed.")
except Exception:
    traceback.print_exc()
    target.write_bytes(backup.read_bytes())
    print("ROLLBACK: original module restored.")
    raise
