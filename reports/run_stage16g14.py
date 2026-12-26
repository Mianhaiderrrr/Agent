from pathlib import Path
from datetime import datetime
import ast, shutil, subprocess, sys

root = Path(r"C:\CreatorStudioAI\agent")
targets = [
    "tests/test_task_executor.py",
    "tests/test_project_analysis_executor.py",
    "tests/test_testing_executor.py",
    "tests/test_file_change_executor.py",
]
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = root / "reports" / f"stage16g14_backup_{stamp}"
backup.mkdir(parents=True)
originals = {}

def patch_fixture(path):
    raw = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(raw)
    lines = raw.splitlines(keepends=True)

    setup = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == "setUp":
                    if any(
                        isinstance(n, ast.Assign) and
                        any(isinstance(t, ast.Attribute) and
                            isinstance(t.value, ast.Name) and
                            t.value.id == "self" and t.attr == "db"
                            for t in n.targets)
                        for n in ast.walk(child)
                    ):
                        setup = child
                        break
        if setup:
            break

    if not setup:
        raise RuntimeError(f"No setUp self.db assignment found: {path.name}")

    assignment = None
    for node in ast.walk(setup):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Attribute) and
            isinstance(t.value, ast.Name) and
            t.value.id == "self" and t.attr == "db"
            for t in node.targets
        ):
            assignment = node
            break

    if not assignment:
        raise RuntimeError(f"Database assignment not found: {path.name}")

    if "init_permission_db(self.db)" in raw:
        print(f"ALREADY_INITIALIZED={path.name}")
        return raw

    insert_at = assignment.end_lineno
    indent = " " * (assignment.col_offset)
    lines.insert(insert_at, indent + "init_permission_db(self.db)\n")

    tree = ast.parse("".join(lines))
    has_import = any(
        (isinstance(n, ast.ImportFrom) and
         n.module == "app.permission_engine" and
         any(a.name == "init_permission_db" for a in n.names))
        or (isinstance(n, ast.Import) and
            any(a.name == "app.permission_engine" for a in n.names))
        for n in tree.body
    )

    if not has_import:
        import_line = "from app.permission_engine import init_permission_db\n"
        pos = 0
        for i, line in enumerate(lines):
            if line.startswith("from __future__ import"):
                pos = i + 1
        lines.insert(pos, import_line)

    result = "".join(lines)
    ast.parse(result)
    return result

try:
    for rel in targets:
        path = root / rel
        if not path.exists():
            raise RuntimeError(f"Expected test file missing: {rel}")
        originals[path] = path.read_bytes()
        shutil.copy2(path, backup / path.name)

    print(f"BACKUP_DIR={backup}")

    for rel in targets:
        path = root / rel
        updated = patch_fixture(path)
        path.write_text(updated, encoding="utf-8")
        print(f"PATCHED_FIXTURE={rel}")

    for path in originals:
        ast.parse(path.read_text(encoding="utf-8-sig"))
    print("PASS=FIXTURE_COMPILE")

    runner = root / "reports" / "run_stage16g5.py"
    result = subprocess.run(
        [sys.executable, str(runner)],
        cwd=str(root), capture_output=True, text=True, timeout=420
    )
    print(result.stdout[-14000:])
    if result.stderr:
        print("STDERR:")
        print(result.stderr[-5000:])

    if result.returncode:
        raise RuntimeError(f"G5 runner failed: {result.returncode}")

    print("STAGE16G14=PASS")

except Exception as exc:
    print(f"STAGE16G14_FAILED={exc!r}")
    print("ROLLBACK=STARTED")
    for path, content in originals.items():
        path.write_bytes(content)
    if all(path.read_bytes() == content for path, content in originals.items()):
        print("ROLLBACK=VERIFIED")
    else:
        raise RuntimeError("Test fixture rollback verification failed.")
    raise
