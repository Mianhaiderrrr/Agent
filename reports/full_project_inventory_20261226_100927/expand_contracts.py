import ast, json, pathlib, sys

root=pathlib.Path(sys.argv[1])
report=pathlib.Path(sys.argv[2])
main=(root/"app"/"main.py").read_text(encoding="utf-8-sig")
tree=ast.parse(main)

targets={
"validate_task_for_governance","decide_task_governance_approval",
"request_project_search_execution_approval","decide_project_search_execution_approval",
"execute_approved_project_search","request_project_analysis_execution_approval",
"decide_project_analysis_execution_approval","execute_approved_project_analysis",
"request_testing_execution_approval","decide_testing_execution_approval",
"execute_approved_tests","request_file_change_execution_approval",
"decide_file_change_execution_approval","execute_approved_file_change",
"startup","get_auth_status"
}
out=[]
for n in tree.body:
    if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in targets:
        out.append(f"\n===== {n.name} ({n.lineno}-{n.end_lineno}) =====")
        out.extend(main.splitlines()[n.lineno-1:n.end_lineno])

for filename in ("permission_engine.py","agent_task_store.py","agent_orchestrator.py","executor_registry.py"):
    src=(root/"app"/filename).read_text(encoding="utf-8-sig")
    t=ast.parse(src)
    out.append(f"\n===== {filename} =====")
    for n in t.body:
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            if filename=="permission_engine.py" and n.name=="authorize_existing_approval":
                out.extend(src.splitlines()[n.lineno-1:n.end_lineno])
            elif filename=="agent_task_store.py" and n.name=="AgentTaskStore":
                for m in n.body:
                    if isinstance(m,ast.FunctionDef):
                        out.append(f"\n--- {m.name} ---")
                        out.extend(src.splitlines()[m.lineno-1:m.end_lineno])
            elif filename=="agent_orchestrator.py" and n.name=="AgentOrchestrator":
                for m in n.body:
                    if isinstance(m,ast.FunctionDef):
                        out.append(f"\n--- {m.name} ---")
                        out.extend(src.splitlines()[m.lineno-1:m.end_lineno])
            elif filename=="executor_registry.py":
                out.append(ast.get_source_segment(src,n) or "")

(report/"approval_executor_contracts_full.txt").write_text("\n".join(out),encoding="utf-8")

print("CONTRACT_LINES="+str(len(out)))
print("FULL_CONTRACT_REPORT="+str(report/"approval_executor_contracts_full.txt"))
print("PRODUCTION_FILES_MODIFIED=NO")
