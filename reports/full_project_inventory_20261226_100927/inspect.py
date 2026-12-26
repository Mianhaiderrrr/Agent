import ast, json, pathlib, re, sys

root = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
data = json.loads((report / "inventory.json").read_text(encoding="utf-8-sig"))

modules = []
for p in sorted((root / "app").glob("*.py")):
    try:
        source = p.read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        functions = []
        classes = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append({
                    "name": node.name,
                    "line": node.lineno,
                    "args": [a.arg for a in node.args.args],
                    "async": isinstance(node, ast.AsyncFunctionDef)
                })
            elif isinstance(node, ast.ClassDef):
                classes.append({"name": node.name, "line": node.lineno})
        modules.append({
            "file": p.name,
            "lines": len(source.splitlines()),
            "sha256": __import__("hashlib").sha256(p.read_bytes()).hexdigest(),
            "classes": classes,
            "functions": functions
        })
    except Exception as e:
        modules.append({"file": p.name, "parse_error": str(e)})

tests = []
for p in sorted((root / "tests").glob("test_*.py")):
    try:
        tree = ast.parse(p.read_text(encoding="utf-8-sig"))
        tests.append({
            "file": p.name,
            "test_count": sum(
                isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name.startswith("test_")
                for n in ast.walk(tree)
            ),
            "classes": [
                n.name for n in ast.walk(tree)
                if isinstance(n, ast.ClassDef)
            ]
        })
    except Exception as e:
        tests.append({"file": p.name, "parse_error": str(e)})

result = {
    "inventory": data,
    "modules": modules,
    "tests": tests,
    "module_count": len(modules),
    "test_file_count": len(tests),
    "test_case_count": sum(t.get("test_count", 0) for t in tests)
}
(report / "architecture.json").write_text(
    json.dumps(result, indent=2), encoding="utf-8"
)
print("ARCHITECTURE_REPORT=" + str(report / "architecture.json"))
print("MODULES=" + str(len(modules)))
print("TEST_FILES=" + str(len(tests)))
print("TEST_CASES=" + str(result["test_case_count"]))
print("AST_ERRORS=" + str(sum("parse_error" in m for m in modules)))
