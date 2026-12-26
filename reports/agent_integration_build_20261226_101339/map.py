import ast, json, pathlib, sys, hashlib

root=pathlib.Path(sys.argv[1])
out=pathlib.Path(sys.argv[2])
main_path=root/"app"/"main.py"
src=main_path.read_text(encoding="utf-8-sig")
tree=ast.parse(src)

routes=[]
for n in ast.walk(tree):
    if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
        decorators=[]
        for d in n.decorator_list:
            decorators.append(ast.get_source_segment(src,d) or "")
        if any("app." in d or "router." in d for d in decorators):
            routes.append({"name":n.name,"line":n.lineno,"decorators":decorators})

schema=[]
for n in ast.walk(tree):
    if isinstance(n,ast.Call):
        seg=ast.get_source_segment(src,n) or ""
        if "CREATE TABLE" in seg.upper() and any(
            x in seg.lower() for x in ("approvals","tasks","events")
        ):
            schema.append(seg)

store=(root/"app"/"agent_task_store.py").read_text(encoding="utf-8-sig")
orchestrator=(root/"app"/"agent_orchestrator.py").read_text(encoding="utf-8-sig")
policy=(root/"app"/"agent_policy.py").read_text(encoding="utf-8-sig")
events=(root/"app"/"agent_events.py").read_text(encoding="utf-8-sig")

data={
 "main_sha256":hashlib.sha256(main_path.read_bytes()).hexdigest(),
 "routes":routes,
 "schema":schema,
 "agent_task_store_sha256":hashlib.sha256((root/"app"/"agent_task_store.py").read_bytes()).hexdigest(),
 "orchestrator_sha256":hashlib.sha256((root/"app"/"agent_orchestrator.py").read_bytes()).hexdigest(),
 "policy_sha256":hashlib.sha256((root/"app"/"agent_policy.py").read_bytes()).hexdigest(),
 "events_sha256":hashlib.sha256((root/"app"/"agent_events.py").read_bytes()).hexdigest()
}
(out/"integration_map.json").write_text(json.dumps(data,indent=2),encoding="utf-8")
print("EXISTING_ROUTES",len(routes))
print("SCHEMA_DECLARATIONS",len(schema))
print("INTEGRATION_MAP="+str(out/"integration_map.json"))
print("\n".join(f'{r["name"]} line {r["line"]}' for r in routes))
