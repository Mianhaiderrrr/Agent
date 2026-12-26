import ast
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
out = Path(sys.argv[2])

files = [
    "app/main.py", "app/permission_engine.py",
    "app/executor_registry.py", "app/agent_task_store.py",
    "app/task_governance.py", "app/file_change_executor.py",
    "app/testing_executor.py", "app/task_executor.py",
    "app/project_analysis_executor.py",
]

manifest = {}
for relative in files:
    path = root / relative
    if path.exists():
        raw = path.read_bytes()
        manifest[relative] = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
        }

source = (root / "app/executor_registry.py").read_text(encoding="utf-8")
tree = ast.parse(source)
allowed = None

for node in tree.body:
    if isinstance(node, ast.Assign):
        if any(isinstance(t, ast.Name) and t.id == "ALLOWED_CATEGORIES"
               for t in node.targets):
            value = node.value
            if (isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == "frozenset"
                and len(value.args) == 1):
                value = value.args[0]
            allowed = ast.literal_eval(value)

if not isinstance(allowed, (set, frozenset)):
    raise RuntimeError("Could not verify executor registry allowlist.")

allowed = sorted(allowed)

design = {
    "design_version": 1,
    "production_changes": False,
    "source_manifest": manifest,
    "registry_categories": allowed,
    "proposed_modules": {
        "app/agent_policy.py": [
            "validate_agent_identity", "validate_task_input",
            "classify_agent_task", "validate_execution_consent",
            "validate_protected_change_consent"
        ],
        "app/agent_orchestrator.py": [
            "AgentOrchestrator", "submit_task", "approve_task",
            "reject_task", "run_task", "get_task", "list_tasks"
        ],
        "app/agent_events.py": [
            "AgentEventStore", "append_event", "list_events"
        ]
    },
    "security_contract": {
        "allowed_categories": allowed,
        "read_categories": ["project_search", "project_analysis"],
        "approval_categories": ["testing", "file_change"],
        "blocked_categories": ["development", "general"],
        "external_and_system_actions": "denied",
        "file_change_requires": [
            "manual_task_approval",
            "protected_file_change_approval",
            "file_change_execution_approval",
            "plan_hash_match",
            "staged_payload_hash_match"
        ],
        "execution_dispatch": "executor_registry.execute_registered",
        "never_use_claim_next_as_authorization": True,
        "never_execute_on_approval_decision": True,
        "legacy_tasks_and_agent_tasks_are_distinct": True,
        "agent_self_approval": False,
        "arbitrary_shell": False,
        "direct_file_writes": False,
        "remote_services": False
    },
    "critical_findings": [
        "Executor categories differ from permission-engine categories.",
        "Legacy approvals are stored in the main approvals table.",
        "Agent task IDs cannot be passed directly to legacy executors.",
        "authorize_existing_approval validates but does not consume consent.",
        "authorize_action consumes permission_approvals and is not interchangeable with legacy approvals.",
        "File changes require validation of both execution and protected-change approvals.",
        "Approval decisions must never execute tasks.",
        "claim_next claims queued work without policy authorization.",
        "Existing executor wrappers require DB_PATH and legacy task IDs."
    ],
    "implementation_order": [
        "Test isolated policy contracts.",
        "Implement agent_policy.py without modifying existing modules.",
        "Test category restrictions, approval binding, payload integrity and size limits.",
        "Implement an adapter between agent tasks and legacy tasks.",
        "Implement orchestrator with explicit approval and execution separation.",
        "Add event logging and concurrency tests.",
        "Consider API integration only after all tests pass."
    ]
}

destination = out / "agent_orchestrator_design.json"
destination.write_text(json.dumps(design, indent=2), encoding="utf-8")

print("DESIGN=PASS")
print("VERIFIED_SOURCE_FILES=" + str(len(manifest)))
print("REGISTRY_ALLOWLIST=" + ",".join(allowed))
print("PROPOSED_MODULES=" + ",".join(design["proposed_modules"]))
print("CRITICAL_FINDINGS=" + str(len(design["critical_findings"])))
print("DESIGN_FILE=" + str(destination))
print("PRODUCTION_FILES_MODIFIED=NO")
