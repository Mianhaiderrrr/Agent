from pathlib import Path
from datetime import datetime
import ast, hashlib, re, shutil, subprocess, sys, traceback

ROOT = Path(r"C:\CreatorStudioAI\agent")
MAIN = ROOT / "app" / "main.py"
REPORTS = ROOT / "reports"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = REPORTS / f"stage16h_backup_{stamp}"
backup.mkdir(parents=True, exist_ok=False)

original = MAIN.read_bytes()
source = original.decode("utf-8-sig")
changed = False

def run(args, label, timeout=240):
    p = subprocess.run(
        args, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout
    )
    print(f"\n--- {label} ---")
    print(p.stdout[-10000:])
    if p.stderr:
        print("STDERR:", p.stderr[-5000:])
    if p.returncode:
        raise RuntimeError(f"{label} failed: exit {p.returncode}")
    return p

try:
    tree = ast.parse(source)
    funcs = [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == "decide_protected_change"
    ]
    if len(funcs) != 1:
        raise RuntimeError("Expected exactly one decide_protected_change function.")

    helper_tree = ast.parse((ROOT / "app" / "permission_engine.py").read_text(encoding="utf-8-sig"))
    helpers = [
        n for n in ast.walk(helper_tree)
        if isinstance(n, ast.FunctionDef)
        and n.name == "authorize_existing_approval"
    ]
    if len(helpers) != 1:
        raise RuntimeError("Permission bridge helper missing or duplicated.")
    expected_args = [
        "con", "action", "category", "details", "approval_id",
        "expected_action", "expected_status", "expected_payload",
        "related_approval"
    ]
    actual_args = [a.arg for a in helpers[0].args.args]
    if actual_args != expected_args:
        raise RuntimeError(f"Unexpected permission helper signature: {actual_args}")

    import_line = "from app.permission_engine import init_permission_db"
    if source.count(import_line) != 1:
        raise RuntimeError("Permission import anchor missing or duplicated.")
    if "authorize_existing_approval" in source:
        raise RuntimeError("Permission bridge import already exists; refusing duplicate patch.")

    source = source.replace(
        import_line,
        "from app.permission_engine import init_permission_db, authorize_existing_approval",
        1
    )

    # Parse the pending payload and authorize it before changing approval status.
    pattern = re.compile(
        r'(?P<indent>            )# Reserve the approval before writing to prevent duplicate concurrent execution\.\s*'
        r'(?P<update>updated\s*=\s*con\.execute\()',
        re.MULTILINE
    )
    if len(pattern.findall(source)) != 1:
        raise RuntimeError("Could not uniquely locate protected approval reservation.")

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
        '            # Reserve only after the permission decision is audited.\n'
        '            updated = con.execute('
    )
    source, count = pattern.subn(replacement, source, count=1)
    if count != 1:
        raise RuntimeError("Permission bridge insertion failed.")

    # Remove the old payload parse that previously occurred after reservation.
    old_parse = re.compile(r'\n\s{12}payload = json\.loads\(row\["payload"\]\)\s*(?=\n)', re.MULTILINE)
    matches = list(old_parse.finditer(source))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one old payload parse to remove; found {len(matches)}.")
    source = old_parse.sub("", source, count=1)

    # Validate syntax and ensure ordering before writing.
    patched_tree = ast.parse(source)
    fn = next(
        n for n in ast.walk(patched_tree)
        if isinstance(n, ast.FunctionDef) and n.name == "decide_protected_change"
    )
    fn_text = "\n".join(source.splitlines()[fn.lineno-1:fn.end_lineno])
    required = [
        'payload = json.loads(row["payload"])',
        'authorize_existing_approval(',
        'updated = con.execute(',
        'execute_approved_change(payload)',
    ]
    positions = [fn_text.find(x) for x in required]
    if any(p < 0 for p in positions) or positions != sorted(positions):
        raise RuntimeError(f"Protected route ordering check failed: {positions}")

    backup_file = backup / "main.py"
    shutil.copy2(MAIN, backup_file)
    temp = MAIN.with_suffix(".py.stage16h.tmp")
    temp.write_text(source, encoding="utf-8-sig", newline="")
    temp.replace(MAIN)
    changed = True

    print("PASS: BACKUP_CREATED")
    print(f"BACKUP={backup}")
    print("PASS: PERMISSION_CHECK_BEFORE_APPROVAL_RESERVATION")
    print("PASS: SAME_DATABASE_TRANSACTION")
    print("PASS: EXISTING_EXECUTION_WRITER_PRESERVED")

    compile_files = [
        ROOT / "app" / "main.py",
        ROOT / "app" / "permission_engine.py",
        ROOT / "app" / "task_executor.py",
        ROOT / "app" / "project_analysis_executor.py",
        ROOT / "app" / "testing_executor.py",
        ROOT / "app" / "file_change_executor.py",
    ]
    for path in compile_files:
        ast.parse(path.read_text(encoding="utf-8-sig"))
    print("PASS: PYTHON_AST_COMPILE")

    run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests",
         "-p", "test_permission_executor_bridge.py"],
        "PERMISSION_BRIDGE_TESTS"
    )
    run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests",
         "-p", "test_*.py"],
        "FULL_REGRESSION_SUITE",
        timeout=600
    )

    print("\nMAIN_SHA256=" + hashlib.sha256(MAIN.read_bytes()).hexdigest())
    print("STAGE16H=PASS")
    print("PRODUCTION_SERVERS=UNCHANGED")

except Exception:
    print("\nSTAGE16H_FAILED")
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
