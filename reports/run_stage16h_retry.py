from pathlib import Path
from datetime import datetime
import ast, hashlib, shutil, subprocess, sys, traceback

ROOT = Path(r"C:\CreatorStudioAI\agent")
MAIN = ROOT / "app" / "main.py"
backup = ROOT / "reports" / ("stage16h_retry_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True)

original = MAIN.read_bytes()
source = original.decode("utf-8-sig")
changed = False

def run(args, label, timeout=600):
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    print(f"\n--- {label} ---")
    print(p.stdout[-9000:])
    if p.stderr:
        print("STDERR:", p.stderr[-3000:])
    if p.returncode:
        raise RuntimeError(f"{label} failed: {p.returncode}")

try:
    tree = ast.parse(source)
    matches = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "decide_protected_change"
    ]
    if len(matches) != 1:
        raise RuntimeError("Expected one protected-change decision function.")
    fn = matches[0]

    lines = source.splitlines(keepends=True)
    start, end = fn.lineno - 1, fn.end_lineno
    fn_source = "".join(lines[start:end])

    import_old = "from app.permission_engine import init_permission_db"
    import_new = "from app.permission_engine import init_permission_db, authorize_existing_approval"
    if source.count(import_old) != 1 or "authorize_existing_approval" in source:
        raise RuntimeError("Unexpected permission import state.")

    reserve_anchor = (
        "            # Reserve the approval before writing to prevent duplicate concurrent execution.\n"
        "            updated = con.execute("
    )
    if fn_source.count(reserve_anchor) != 1:
        raise RuntimeError("Reservation anchor is not unique inside target function.")

    parse_line = '            payload = json.loads(row["payload"])'
    if fn_source.count(parse_line) != 1:
        raise RuntimeError("Payload parse is not unique inside target function.")

    helper_tree = ast.parse((ROOT / "app" / "permission_engine.py").read_text(encoding="utf-8-sig"))
    helper = [
        n for n in ast.walk(helper_tree)
        if isinstance(n, ast.FunctionDef) and n.name == "authorize_existing_approval"
    ]
    if len(helper) != 1:
        raise RuntimeError("Permission bridge helper unavailable.")

    replacement = (
        '            payload = json.loads(row["payload"])\n\n'
        '            authorize_existing_approval(\n'
        '                con,\n'
        '                "protected_file_change",\n'
        '                "protected_write",\n'
        '                payload,\n'
        '                approval_id,\n'
        '                "protected_file_change",\n'
        '                "pending",\n'
        '                payload,\n'
        '            )\n\n'
        '            # Reserve the approval only after permission authorization.\n'
        '            updated = con.execute('
    )

    fn_source = fn_source.replace(reserve_anchor, replacement, 1)

    # Remove the original parse after the reservation, leaving the new pre-check parse.
    lines_fn = fn_source.splitlines(keepends=True)
    parse_indices = [
        i for i, line in enumerate(lines_fn)
        if line.rstrip("\r\n") == parse_line
    ]
    if len(parse_indices) != 2:
        raise RuntimeError(f"Expected two payload parses after insertion; found {len(parse_indices)}.")
    del lines_fn[parse_indices[1]]
    fn_source = "".join(lines_fn)

    # Confirm the ordering and ensure the original execution writer remains.
    positions = [
        fn_source.find('payload = json.loads(row["payload"])'),
        fn_source.find("authorize_existing_approval("),
        fn_source.find("updated = con.execute("),
        fn_source.find("execute_approved_change(payload)"),
    ]
    if any(x < 0 for x in positions) or positions != sorted(positions):
        raise RuntimeError(f"Protected-write ordering invalid: {positions}")

    patched = (
        source.replace(import_old, import_new, 1)
    )
    # Recompute function line boundaries after import replacement (line count unchanged).
    patched_lines = patched.splitlines(keepends=True)
    patched_lines[start:end] = [fn_source]
    patched = "".join(patched_lines)
    ast.parse(patched)

    shutil.copy2(MAIN, backup / "main.py")
    temp = MAIN.with_suffix(".stage16h.tmp")
    temp.write_text(patched, encoding="utf-8-sig", newline="")
    temp.replace(MAIN)
    changed = True

    print("BACKUP=" + str(backup))
    print("PASS: FUNCTION_SCOPED_PATCH")
    print("PASS: PERMISSION_CHECK_PRECEDES_RESERVATION")
    print("PASS: EXECUTION_WRITER_UNCHANGED")
    print("PASS: PYTHON_AST_COMPILE")

    run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
         "-p", "test_permission_executor_bridge.py"], "BRIDGE_TESTS")
    run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
         "-p", "test_*.py"], "FULL_REGRESSION")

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
