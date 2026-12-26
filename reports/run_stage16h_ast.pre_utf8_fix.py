from pathlib import Path
from datetime import datetime
import ast, hashlib, shutil, subprocess, sys, traceback

ROOT = Path(r"C:\CreatorStudioAI\agent")
MAIN = ROOT / "app" / "main.py"
backup = ROOT / "reports" / ("stage16h_ast_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True)
original = MAIN.read_bytes()
source = original.decode("utf-8-sig")
changed = False

def run(label, pattern, timeout=600):
    p = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pattern],
        cwd=ROOT, capture_output=True, text=True, timeout=timeout
    )
    print(f"\n--- {label} ---")
    print(p.stdout[-10000:])
    if p.stderr:
        print("STDERR:", p.stderr[-3000:])
    if p.returncode:
        raise RuntimeError(f"{label} failed: {p.returncode}")

try:
    tree = ast.parse(source)
    functions = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "decide_protected_change"
    ]
    if len(functions) != 1:
        raise RuntimeError("Expected exactly one protected-change route.")
    fn = functions[0]

    # Find exact AST statements, not textual comments or whitespace.
    payload_nodes = []
    reservation_nodes = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "payload" in targets:
                payload_nodes.append(node)
            if "updated" in targets:
                reservation_nodes.append(node)

    if len(payload_nodes) != 1 or len(reservation_nodes) != 1:
        raise RuntimeError(
            f"Unexpected AST statement counts: payload={len(payload_nodes)}, "
            f"reservation={len(reservation_nodes)}"
        )

    payload_node = payload_nodes[0]
    reserve_node = reservation_nodes[0]
    if payload_node.lineno <= reserve_node.lineno:
        raise RuntimeError("Payload parse is not currently after reservation; refusing patch.")

    # Confirm helper and exception class exist.
    permission_path = ROOT / "app" / "permission_engine.py"
    permission_tree = ast.parse(permission_path.read_text(encoding="utf-8-sig"))
    names = {
        n.name for n in permission_tree.body
        if isinstance(n, (ast.FunctionDef, ast.ClassDef))
    }
    if "authorize_existing_approval" not in names or "PermissionDenied" not in names:
        raise RuntimeError("Permission helper or PermissionDenied class is missing.")

    old_import = "from app.permission_engine import init_permission_db"
    new_import = (
        "from app.permission_engine import "
        "init_permission_db, authorize_existing_approval, PermissionDenied"
    )
    if source.count(old_import) != 1 or "authorize_existing_approval" in source:
        raise RuntimeError("Unexpected permission import state.")

    lines = source.splitlines(keepends=True)
    reserve_index = reserve_node.lineno - 1
    payload_index = payload_node.lineno - 1

    reserve_line = lines[reserve_index]
    indent = reserve_line[:len(reserve_line) - len(reserve_line.lstrip())]
    if not reserve_line.lstrip().startswith("updated ="):
        raise RuntimeError("AST reservation line does not match expected statement.")

    # Remove the old payload parse, then insert the permission check before reservation.
    del lines[payload_index]
    if payload_index < reserve_index:
        reserve_index -= 1

    block = [
        indent + 'payload = json.loads(row["payload"])\n',
        "\n",
        indent + "try:\n",
        indent + "    authorize_existing_approval(\n",
        indent + "        con,\n",
        indent + '        "protected_file_change",\n',
        indent + '        "protected_write",\n',
        indent + "        payload,\n",
        indent + "        approval_id,\n",
        indent + '        "protected_file_change",\n',
        indent + '        "pending",\n',
        indent + "        payload,\n",
        indent + "    )\n",
        indent + "except PermissionDenied as exc:\n",
        indent + "    raise HTTPException(403, str(exc))\n",
        "\n",
    ]
    lines[reserve_index:reserve_index] = block
    patched = "".join(lines).replace(old_import, new_import, 1)

    patched_tree = ast.parse(patched)
    patched_fn = next(
        n for n in ast.walk(patched_tree)
        if isinstance(n, ast.FunctionDef) and n.name == "decide_protected_change"
    )

    # Verify source ordering from the actual patched function.
    fn_lines = patched.splitlines()
    body = "\n".join(fn_lines[patched_fn.lineno-1:patched_fn.end_lineno])
    checks = [
        'payload = json.loads(row["payload"])',
        "authorize_existing_approval(",
        "except PermissionDenied as exc:",
        "updated = con.execute(",
        "execute_approved_change(payload)",
    ]
    positions = [body.find(s) for s in checks]
    if any(p < 0 for p in positions) or positions != sorted(positions):
        raise RuntimeError(f"Permission boundary order check failed: {positions}")

    if body.count("execute_approved_change(payload)") != 1:
        raise RuntimeError("Existing protected writer changed unexpectedly.")

    shutil.copy2(MAIN, backup / "main.py")
    temp = MAIN.with_suffix(".stage16h.tmp")
    temp.write_text(patched, encoding="utf-8-sig", newline="")
    temp.replace(MAIN)
    changed = True

    print("BACKUP=" + str(backup))
    print("PASS: AST_TARGETED_PATCH")
    print("PASS: PERMISSION_CHECK_BEFORE_RESERVATION")
    print("PASS: PERMISSION_DENIAL_RETURNS_403")
    print("PASS: EXISTING_PROTECTED_WRITER_PRESERVED")
    print("PASS: MAIN_AST_COMPILE")

    for path in [
        ROOT / "app" / "permission_engine.py",
        ROOT / "app" / "task_executor.py",
        ROOT / "app" / "project_analysis_executor.py",
        ROOT / "app" / "testing_executor.py",
        ROOT / "app" / "file_change_executor.py",
    ]:
        ast.parse(path.read_text(encoding="utf-8-sig"))
    print("PASS: EXECUTOR_AST_COMPILE")

    run("PERMISSION_BRIDGE_TESTS", "test_permission_executor_bridge.py")
    run("FULL_REGRESSION_SUITE", "test_*.py")

    print("\nMAIN_SHA256=" + hashlib.sha256(MAIN.read_bytes()).hexdigest())
    print("STAGE16H=PASS")
    print("PRODUCTION_SERVERS=UNCHANGED")

except Exception:
    traceback.print_exc()
    if changed:
        print("ROLLBACK=STARTED")
        shutil.copy2(backup / "main.py", MAIN)
        if MAIN.read_bytes() != original:
            raise RuntimeError("ROLLBACK VERIFICATION FAILED")
        print("ROLLBACK=VERIFIED")
    else:
        print("SOURCE_UNCHANGED=YES")
    raise
