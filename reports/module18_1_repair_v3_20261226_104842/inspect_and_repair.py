import ast, sys, hashlib, shutil, subprocess
from pathlib import Path

root = Path(sys.argv[1])
report = Path(sys.argv[2])
bridge = root / "app/agent_approval_bridge.py"
tests = root / "tests/test_agent_approval_bridge.py"

b0 = bridge.read_bytes()
t0 = tests.read_bytes()
(report / "bridge.before").write_bytes(b0)
(report / "tests.before").write_bytes(t0)

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def restore():
    bridge.write_bytes(b0)
    tests.write_bytes(t0)

try:
    bs = b0.decode("utf-8-sig")
    ts = t0.decode("utf-8-sig")
    bt = ast.parse(bs)
    tt = ast.parse(ts)

    print("BRIDGE_SHA_BEFORE=" + hashlib.sha256(b0).hexdigest())
    print("TEST_SHA_BEFORE=" + hashlib.sha256(t0).hexdigest())

    bridge_class = next(
        n for n in bt.body
        if isinstance(n, ast.ClassDef) and n.name == "AgentApprovalBridge"
    )
    validate = next(
        n for n in bridge_class.body
        if isinstance(n, ast.FunctionDef) and n.name == "validate"
    )
    test_classes = [
        n for n in tt.body
        if isinstance(n, ast.ClassDef) and "Bridge" in n.name
    ]

    print("BRIDGE_CLASS=" + bridge_class.name)
    print("VALIDATE_LINES=" + str(validate.lineno) + "-" + str(validate.end_lineno))
    print("TEST_CLASSES=" + ",".join(n.name for n in test_classes))
    for cls in test_classes:
        print("TEST_CLASS_METHODS=" + cls.name + ":" + ",".join(
            n.name for n in cls.body if isinstance(n, ast.FunctionDef)
        ))

    # Inspection-only stop: this script deliberately does not guess the
    # test fixture schema or overwrite validate() until that schema is known.
    if not test_classes:
        raise RuntimeError("No bridge test class identified; no changes made.")

    methods = [
        n.name for cls in test_classes for n in cls.body
        if isinstance(n, ast.FunctionDef)
    ]
    if not any(n == "setUp" for n in methods):
        raise RuntimeError("Test fixture setUp method not identified; no changes made.")

    print("INSPECTION=PASS")
    print("PRODUCTION_FILES_MODIFIED=NO")
    print("NEXT_REQUIRED=Fixture and class source inspection")
except Exception as e:
    restore()
    print("ROLLBACK=RESTORED")
    print("FAILURE=" + str(e))
    sys.exit(1)
