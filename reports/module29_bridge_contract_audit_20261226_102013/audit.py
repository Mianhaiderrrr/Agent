import ast, hashlib, json, pathlib, re, sys

root = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
files = [
    root/"app"/"agent_approval_bridge.py",
    root/"app"/"main.py",
    root/"app"/"permission_engine.py",
    root/"app"/"agent_policy.py",
]
result = {"files": {}, "bridge": {}, "routes": {}, "database_tables": {}}

for path in files:
    raw = path.read_bytes()
    src = raw.decode("utf-8-sig")
    ast.parse(src)
    result["files"][str(path.relative_to(root))] = {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
    }

main = (root/"app"/"main.py").read_text(encoding="utf-8-sig")
bridge = (root/"app"/"agent_approval_bridge.py").read_text(encoding="utf-8-sig")

tree = ast.parse(main)
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        name = node.name.lower()
        if any(x in name for x in ("approval", "execute_approved")):
            result["routes"][node.name] = {
                "line": node.lineno,
                "source": ast.get_source_segment(main, node)
            }

for match in re.finditer(
    r'CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+["`\[]?([A-Za-z_]\w*)',
    main, re.I
):
    table = match.group(1)
    start = match.start()
    end = main.find(";", start)
    result["database_tables"][table] = main[start:end+1 if end >= 0 else len(main)]

bridge_tree = ast.parse(bridge)
for node in bridge_tree.body:
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        result["bridge"][getattr(node, "name", type(node).__name__)] = {
            "line": node.lineno,
            "source": ast.get_source_segment(bridge, node)
        }

out = report/"contract_audit.json"
out.write_text(json.dumps(result, indent=2), encoding="utf-8")
summary = report/"contract_audit_summary.txt"
lines = [
    "MODULE=29",
    f"ROUTE_FUNCTIONS={len(result['routes'])}",
    f"TABLE_DECLARATIONS={len(result['database_tables'])}",
    f"BRIDGE_DEFINITIONS={len(result['bridge'])}",
    f"CONTRACT_REPORT={out}",
    "PRODUCTION_FILES_MODIFIED=NO",
]
summary.write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
