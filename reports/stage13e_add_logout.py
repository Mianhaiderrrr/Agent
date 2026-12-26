import sys, shutil, subprocess, hashlib, traceback
from pathlib import Path
from datetime import datetime

root = Path(r"C:\CreatorStudioAI\agent")
target = root / "app" / "static" / "index.html"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup_dir = root / "reports" / f"stage13e_logout_backup_{stamp}"
backup = backup_dir / "index.html"
tmp = target.with_suffix(".html.stage13e.tmp")

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def rollback():
    if backup.exists():
        shutil.copy2(backup, target)
        print("ROLLBACK=RESTORED")
        print("RESTORED_SHA256=" + sha(target))

try:
    if not target.exists():
        raise RuntimeError("Frontend file missing")
    original = target.read_bytes()
    has_bom = original.startswith(b"\xef\xbb\xbf")
    source = original.decode("utf-8-sig")

    grid_anchor = '<div class="grid" id="appGrid" style="display:none">'
    boot_anchor = 'authBoot();setInterval(()=>{if(authenticated)refresh()},8000);'

    if source.count(grid_anchor) != 1:
        raise RuntimeError("Expected unique appGrid insertion point; no change made")
    if source.count(boot_anchor) != 1:
        raise RuntimeError("Expected unique authBoot insertion point; no change made")
    if "logoutButton" in source or "async function logout()" in source:
        raise RuntimeError("Logout implementation already exists; refusing duplicate patch")

    backup_dir.mkdir(parents=True, exist_ok=False)
    shutil.copy2(target, backup)
    print("BACKUP=" + str(backup))
    print("BEFORE_SHA256=" + sha(target))

    button = (
        grid_anchor +
        '\n<button id="logoutButton" type="button" '
        'onclick="logout()" '
        'style="grid-column:1/-1;justify-self:end">Log out</button>'
    )
    source = source.replace(grid_anchor, button, 1)

    handler = '''
async function logout(){
 try{
  await api("/api/auth/logout",{method:"POST"});
  authenticated=false;
  $("authPassword").value="";
  $("appGrid").style.display="none";
  $("authPanel").style.display="block";
  await authBoot();
 }catch(e){alert("Logout failed: "+e.message)}
}
'''
    source = source.replace(boot_anchor, handler + "\n" + boot_anchor, 1)

    encoded = (b"\xef\xbb\xbf" if has_bom else b"") + source.encode("utf-8")
    tmp.write_bytes(encoded)
    tmp.replace(target)
    print("PATCH=APPLIED")
    print("AFTER_SHA256=" + sha(target))

    check = target.read_text(encoding="utf-8-sig")
    required = [
        'id="logoutButton"',
        'onclick="logout()"',
        'async function logout()',
        'api("/api/auth/logout",{method:"POST"})',
        'headers.set("X-Jarvis-Request","1")'
    ]
    for item in required:
        if item not in check:
            raise RuntimeError("Frontend verification missing: " + item)
    print("PASS: FRONTEND_LOGOUT_STATIC_CHECKS")

    # Compile all app Python sources without stripping valid UTF-8 BOMs.
    compile_count = 0
    for path in (root / "app").rglob("*.py"):
        raw = path.read_bytes()
        compile(raw.decode("utf-8-sig"), str(path), "exec")
        compile_count += 1
    print(f"PASS: PYTHON_COMPILE files={compile_count}")

    # Run the complete test suite and capture native output safely.
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tests", "-p", "test_*.py"],
        cwd=str(root), capture_output=True, text=True,
        encoding="utf-8", errors="replace"
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    print("=== REGRESSION TEST OUTPUT ===")
    print(output[-7000:])
    if proc.returncode != 0:
        raise RuntimeError(f"Regression suite failed; exit={proc.returncode}")

    # Independently confirm logout endpoint remains in the backend.
    main = (root / "app" / "main.py").read_text(encoding="utf-8-sig")
    if "/api/auth/logout" not in main or "revoke_session" not in main:
        raise RuntimeError("Backend logout endpoint verification failed")

    print("PASS: BACKEND_LOGOUT_ENDPOINT_PRESENT")
    print("REGRESSION_EXIT_CODE=0")
    print("STAGE13E_FRONTEND_PATCH=PASS")
    print("BACKUP_PRESERVED=" + str(backup))

except Exception as exc:
    print("STAGE13E_PATCH_OR_TEST=FAIL")
    print("ERROR=" + repr(exc))
    traceback.print_exc()
    rollback()
    sys.exit(1)
finally:
    if tmp.exists():
        tmp.unlink()
