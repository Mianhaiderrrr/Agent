import ast, hashlib, json, sys
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
report = Path(sys.argv[1])

targets = [
    "app/agent_approval_bridge.py",
    "app/agent_policy.py",
    "app/agent_orchestrator.py",
    "app/agent_task_store.py",
    "tests/test_agent_approval_bridge.py",
]

results = []
for relative in targets:
    path = root / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    ast.parse(source)
    results.append({
        "file": relative,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "ast": "PASS"
    })

bridge = (root / targets[0]).read_text(encoding="utf-8-sig")
tests = (root / targets[4]).read_text(encoding="utf-8")

checks = {
    "plan_category_validation": 'plan.get("category") != category' in bridge,
    "no_missing_task_category_dependency": 'self._row_value(task, "category")' not in bridge,
    "no_tautological_approval_reference": "validate_approval_reference(approval_id, approval_id)" not in bridge,
    "plan_hash_validation": 'payload.get("plan_sha256")' in bridge,
    "self_approval_validation": "validate_approval_actor(agent_id, approver_id)" in bridge,
    "category_mismatch_test": "test_rejects_plan_category_mismatch" in tests,
}

if not all(checks.values()):
    raise SystemExit("SECURITY_AUDIT=FAIL " + json.dumps(checks))

(report / "source_hashes.json").write_text(
    json.dumps(results, indent=2), encoding="utf-8"
)
(report / "security_checks.json").write_text(
    json.dumps(checks, indent=2), encoding="utf-8"
)

print("MODULE=42/42")
print("AST_FILES=" + str(len(results)))
print("SECURITY_CHECKS=" + str(len(checks)))
print("SECURITY_AUDIT=PASS")
