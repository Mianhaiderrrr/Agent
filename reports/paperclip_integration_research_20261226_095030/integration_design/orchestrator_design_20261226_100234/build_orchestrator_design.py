import ast
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
out = Path(sys.argv[2])

files = [
    "app/main.py",
    "app/permission_engine.py",
    "app/executor_registry.py",
    "app/agent_task_store.py",
    "app/task_governance.py",
    "app/file_change_executor.py",
    "app/testing_executor.py",
    "app/task_executor.py",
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

registry_source = (root / "app/executor_registry.py").read_text(encoding="utf-8")
registry = ast.parse(registry_source)
allowed = None
for node in registry.body:
    if isinstance(node, ast.Assign):
        if any(isinstance(t, ast.Name) and t.id == "ALLOWED_CATEGORIES"
               for t in node.targets):
            allowed = ast.literal_eval(node.value)

if not isinstance(allowed, frozenset):
    raise RuntimeError("Could not verify executor registry allowlist.")

design = {
    "design_version": 1,
    "production_changes": False,
    "source_manifest": manifest,
    "registry_categories": sorted(allowed),
    "proposed_modules": {
        "app/agent_policy.py": [
            "validate_agent_identity",
            "validate_task_input",
            "classify_agent_task",
            "validate_execution_consent",
            "validate_protected_change_consent",
        ],
        "app/agent_orchestrator.py": [
            "AgentOrchestrator",
            "submit_task",
            "approve_task",
            "reject_task",
            "run_task",
            "get_task",
            "list_tasks",
        ],
        "app/agent_events.py": [
            "AgentEventStore",
            "append_event",
            "list_events",
        ],
    },
    "security_contract": {
        "allowed_categories": sorted(allowed),
        "read_categories": ["project_search", "project_analysis"],
        "approval_categories": ["testing", "file_change"],
        "blocked_categories": ["development", "general"],
        "external_and_system_actions": "denied",
        "file_change_requires": [
            "manual_task_approval",
            "protected_file_change_approval",
            "file_change_execution_approval",
            "plan_hash_match",
            "staged_payload_hash_match",
        ],
        "execution_dispatch": "executor_registry.execute_registered",
        "never_use_claim_next_as_authorization": True,
        "never_execute_on_approval_decision": True,
        "existing_main_tasks_and_approvals": "preserve_without_schema_changes",
        "agent_task_store": "metadata_and_lifecycle_only",
        "approval_validation": "existing permission and approval records",
        "agent_self_approval": False,
        "arbitrary_shell": False,
        "direct_file_writes": False,
        "remote_services": False,
    },
    "important_contract_findings": [
        "Permission engine categories are read/local_write/protected_write/external/system, not executor categories.",
        "Executor registry categories are a separate allowlist.",
        "Existing execution approvals are stored in the main approvals table.",
        "Agent task IDs are separate from legacy tasks IDs.",
        "authorize_existing_approval validates existing consent but does not consume it.",
        "authorize_action consumes permission_approvals records and is not interchangeable with legacy approvals.",
        "File-change execution requires validating both execution approval and related protected-change approval.",
        "Approval decisions must only change state; execution occurs in a separate explicit run operation.",
        "The task store claim_next method claims queued tasks without policy authorization and must not be used by the orchestrator.",
        "The existing executor registry contains wrappers with database-path and legacy-task-ID signatures.",
        "A new agent task must not be passed directly to legacy executors as if it were a legacy task ID.",
    ],
    "implementation_order": [
        "Create isolated policy unit tests without production changes.",
        "Implement agent_policy.py and test all allow/deny and approval-binding cases.",
        "Implement orchestrator against an injected legacy-task adapter; no direct ID conflation.",
        "Add explicit approval bridge that validates legacy approval records and related protected approval.",
        "Add event store and audit tests.",
        "Only then consider API integration in a separately backed-up change.",
    ],
}

(out / "agent_orchestrator_design.json").write_text(
    json.dumps(design, indent=2), encoding="utf-8"
)

print("DESIGN=PASS")
print("VERIFIED_SOURCE_FILES=" + str(len(manifest)))
print("REGISTRY_ALLOWLIST=" + ",".join(sorted(allowed)))
print("PROPOSED_MODULES=" + ",".join(design["proposed_modules"]))
print("SECURITY_FINDINGS=" + str(len(design["important_contract_findings"])))
print("PRODUCTION_FILES_MODIFIED=NO")
print("DESIGN_FILE=" + str(out / "agent_orchestrator_design.json"))
