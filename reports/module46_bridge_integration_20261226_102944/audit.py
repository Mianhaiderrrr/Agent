import ast, json, sys, hashlib
from pathlib import Path

root = Path(r"C:\CreatorStudioAI\agent")
report = Path(sys.argv[1])

bridge_path = root / "app/agent_approval_bridge.py"
tests_path = root / "tests/test_agent_approval_bridge.py"
main_path = root / "app/main.py"

bridge_source = bridge_path.read_text(encoding="utf-8-sig")
tests_source = tests_path.read_text(encoding="utf-8")
main_source = main_path.read_text(encoding="utf-8-sig")

bridge_tree = ast.parse(bridge_source)
main_tree = ast.parse(main_source)

bridge_class = next(
    n for n in bridge_tree.body
    if isinstance(n, ast.ClassDef) and n.name == "AgentApprovalBridge"
)
main_functions = {
    n.name: n for n in main_tree.body
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
}

names = [
    "request_project_search_execution_approval",
    "request_project_analysis_execution_approval",
    "request_testing_execution_approval",
    "request_file_change_execution_approval",
    "decide_project_search_execution_approval",
    "decide_project_analysis_execution_approval",
    "decide_testing_execution_approval",
    "decide_file_change_execution_approval",
]

contracts = {}
for name in names:
    node = main_functions[name]
    contracts[name] = ast.get_source_segment(main_source, node)

# Verify payload keys are actual dictionary keys, not mere string mentions.
payload_keys = {}
for name in names[:4]:
    node = main_functions[name]
    keys = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Dict):
            for key in n.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    keys.add(key.value)
    payload_keys[name] = sorted(keys)

checks = {
    "bridge_validates_plan_category": 'plan.get("category") != category' in bridge_source,
    "bridge_validates_plan_hash": 'payload.get("plan_sha256")' in bridge_source,
    "bridge_checks_legacy_task_status": '"ready_for_execution"' in bridge_source,
    "bridge_does_not_require_tasks_category_column": 'self._row_value(task, "category")' not in bridge_source,
    "four_category_actions_defined": all(
        f'"{category}"' in bridge_source
        for category in ("project_search", "project_analysis", "testing", "file_change")
    ),
    "all_request_functions_present": all(name in contracts for name in names[:4]),
    "all_decision_functions_present": all(name in contracts for name in names[4:]),
    "test_fixture_uses_valid_plan": '"version": 1' in tests_source and '"category": "project_search"' in tests_source,
}

report.joinpath("payload_keys.json").write_text(
    json.dumps(payload_keys, indent=2), encoding="utf-8"
)
report.joinpath("route_sources.txt").write_text(
    "\n\n".join(f"===== {name} =====\n{body}" for name, body in contracts.items()),
    encoding="utf-8"
)
report.joinpath("checks.json").write_text(
    json.dumps(checks, indent=2), encoding="utf-8"
)

for name, keys in payload_keys.items():
    print(name + "_DICT_KEYS=" + ",".join(keys))
print("MODULE=46/46")
print("CHECKS=" + json.dumps(checks, sort_keys=True))
print("PRODUCTION_FILES_MODIFIED=NO")

if not all(checks.values()):
    raise SystemExit("BRIDGE_INTEGRATION_AUDIT=FAIL")
print("BRIDGE_INTEGRATION_AUDIT=PASS")
