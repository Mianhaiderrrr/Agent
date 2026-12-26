import ast, json, pathlib, re, sys

root=pathlib.Path(sys.argv[1])
report=pathlib.Path(sys.argv[2])
main=(root/"app"/"main.py").read_text(encoding="utf-8-sig")
tree=ast.parse(main)

targets={
"validate_task_for_governance",
"decide_task_governance_approval",
"request_project_search_execution_approval",
"decide_project_search_execution_approval",
"execute_approved_project_search",
"request_project_analysis_execution_approval",
"decide_project_analysis_execution_approval",
"execute_approved_project_analysis",
"request_testing_execution_approval",
"decide_testing_execution_approval",
"execute_approved_tests",
"request_file_change_execution_approval",
"decide_file_change_execution_approval",
"execute_approved_file_change",
"startup","get_auth_status"
}
sections=[]
for node in tree.body:
    if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in targets:
        sections.append(f"\n===== {node.name} lines {node.lineno}-{node.end_lineno} =====")
        sections.extend(main.splitlines()[node.lineno-1:node.end_lineno])

for filename in ("permission_engine.py","agent_task_store.py","agent_orchestrator.py","executor_registry.py"):
    src=(root/"app"/filename).read_text(encoding="utf-8-sig")
    t=ast.parse(src)
    sections.append(f"\n===== {filename}: signatures =====")
    for n in ast.walk(t):
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
            if n.name in {"authorize_existing_approval","_connect","create_task","get_task","transition","run_task","approve_task","execute_registered"}:
                sections.append(f"{n.name} lines {n.lineno}-{n.end_lineno}")
                sections.extend(src.splitlines()[n.lineno-1:min(n.end_lineno,n.lineno+55)])

(report/"approval_executor_contracts.txt").write_text("\n".join(sections),encoding="utf-8")

testinfo=[]
for p in sorted((root/"tests").glob("test_*.py")):
    src=p.read_text(encoding="utf-8-sig")
    try:
        t=ast.parse(src)
        names=[n.name for n in ast.walk(t)
               if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))
               and n.name.startswith("test")]
        testinfo.append({"file":p.name,"tests":len(names),"names":names[:8]})
    except Exception as e:
        testinfo.append({"file":p.name,"error":str(e)})

(report/"test_inventory.json").write_text(json.dumps(testinfo,indent=2),encoding="utf-8")
print("CONTRACT_REPORT="+str(report/"approval_executor_contracts.txt"))
print("TEST_INVENTORY="+str(report/"test_inventory.json"))
print("TEST_METHODS="+str(sum(x.get("tests",0) for x in testinfo)))
print("PRODUCTION_FILES_MODIFIED=NO")
