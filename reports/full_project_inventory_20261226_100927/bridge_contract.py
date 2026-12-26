import ast, json, pathlib, sys, hashlib

root=pathlib.Path(sys.argv[1])
report=pathlib.Path(sys.argv[2])
main_path=root/"app"/"main.py"
main=main_path.read_text(encoding="utf-8-sig")
tree=ast.parse(main)

selected={
"validate_task_for_governance","decide_task_governance_approval",
"request_project_search_execution_approval","decide_project_search_execution_approval",
"execute_approved_project_search","request_project_analysis_execution_approval",
"decide_project_analysis_execution_approval","execute_approved_project_analysis",
"request_testing_execution_approval","decide_testing_execution_approval",
"execute_approved_tests","request_file_change_execution_approval",
"decide_file_change_execution_approval","execute_approved_file_change"
}
functions={}
for n in ast.walk(tree):
    if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in selected:
        functions[n.name]={
            "line":n.lineno,
            "source":ast.get_source_segment(main,n),
            "calls":sorted({
                x.func.id if isinstance(x.func,ast.Name)
                else x.func.attr if isinstance(x.func,ast.Attribute) else "?"
                for x in ast.walk(n) if isinstance(x,ast.Call)
            })
        }

approval_tables=[]
for n in ast.walk(tree):
    if isinstance(n,ast.Call):
        seg=ast.get_source_segment(main,n) or ""
        if "CREATE TABLE" in seg.upper() and "APPROVAL" in seg.upper():
            approval_tables.append(seg)

permission=(root/"app"/"permission_engine.py").read_text(encoding="utf-8-sig")
pt=ast.parse(permission)
bridge=[]
for n in ast.walk(pt):
    if isinstance(n,ast.FunctionDef) and n.name=="authorize_existing_approval":
        bridge.append(ast.get_source_segment(permission,n))

result={
"main_sha256":hashlib.sha256(main_path.read_bytes()).hexdigest(),
"functions":functions,
"approval_table_ddl":approval_tables,
"permission_bridge":bridge,
"functions_missing":sorted(selected-functions.keys())
}
(report/"bridge_contract.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
print("APPROVAL_FUNCTIONS_FOUND",len(functions),"/",len(selected))
print("MISSING",",".join(result["functions_missing"]) or "NONE")
print("BRIDGE_CONTRACT="+str(report/"bridge_contract.json"))
