import hashlib
import importlib.util
import sqlite3
import sys
import threading
import time
from pathlib import Path

root = Path(sys.argv[1])
target = Path(sys.argv[2])
audit = Path(sys.argv[3])

spec = importlib.util.spec_from_file_location("stage15_permission", target)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

db = audit / "permission_test.sqlite3"
module.init_permission_db(db)
details = {"target": "isolated-test.txt", "operation": "modify"}

assert module.authorize_action(db, "inspect", "read", details)["authorized"]
print("PASS: READ_ONLY_AUTHORIZATION")

try:
    module.authorize_action(db, "modify", "local_write", details)
    raise AssertionError("Missing approval accepted")
except module.ApprovalRequired:
    print("PASS: MISSING_APPROVAL_REJECTED")

approval = module.issue_approval(db, "modify", "local_write", details)
try:
    module.authorize_action(
        db, "modify", "local_write",
        {"target": "different.txt"}, approval["approval_id"]
    )
    raise AssertionError("Details mismatch accepted")
except module.PermissionDenied:
    print("PASS: DETAILS_MISMATCH_REJECTED")

approval = module.issue_approval(db, "modify", "local_write", details)
assert module.authorize_action(
    db, "modify", "local_write", details, approval["approval_id"]
)["authorized"]
print("PASS: EXPLICIT_APPROVAL")

try:
    module.authorize_action(
        db, "modify", "local_write", details, approval["approval_id"]
    )
    raise AssertionError("Replay accepted")
except module.PermissionDenied:
    print("PASS: APPROVAL_REPLAY_BLOCKED")

expired = module.issue_approval(db, "modify", "local_write", details, ttl=1)
time.sleep(1.15)
try:
    module.authorize_action(
        db, "modify", "local_write", details, expired["approval_id"]
    )
    raise AssertionError("Expired approval accepted")
except module.PermissionDenied:
    print("PASS: APPROVAL_EXPIRY")

for category in ("external", "system"):
    try:
        module.authorize_action(db, "execute", category, details)
        raise AssertionError(category + " accepted")
    except module.PermissionDenied:
        pass
print("PASS: EXTERNAL_AND_SYSTEM_DENIED")

# Concurrent requests must not consume one approval more than once.
concurrent = module.issue_approval(db, "modify", "local_write", details)
barrier = threading.Barrier(8)
results = []
lock = threading.Lock()

def worker():
    barrier.wait()
    try:
        module.authorize_action(
            db, "modify", "local_write",
            details, concurrent["approval_id"]
        )
        result = "approved"
    except module.PermissionDenied:
        result = "denied"
    with lock:
        results.append(result)

threads = [threading.Thread(target=worker) for _ in range(8)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()

assert results.count("approved") == 1, results
assert results.count("denied") == 7, results
print("PASS: CONCURRENT_SINGLE_USE")

history = module.audit_history(db, 500)
assert len(history) >= 10
assert any(x["decision"] == "approved" for x in history)
assert any(x["decision"] == "denied" for x in history)
print("PASS: AUDIT_LOG_PERSISTENCE")

with sqlite3.connect(db) as con:
    consumed = con.execute(
        "SELECT consumed FROM permission_approvals WHERE id = ?",
        (concurrent["approval_id"],)
    ).fetchone()[0]
assert consumed == 1
print("PASS: ATOMIC_APPROVAL_CONSUMPTION")

print("MODULE_SHA256=" + hashlib.sha256(target.read_bytes()).hexdigest())
print("STAGE15B_TESTS=PASS")