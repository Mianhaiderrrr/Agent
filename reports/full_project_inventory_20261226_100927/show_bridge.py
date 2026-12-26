import json, pathlib, sys
p=pathlib.Path(sys.argv[1])/"bridge_contract.json"
d=json.loads(p.read_text(encoding="utf-8"))
print("\n=== EXISTING APPROVAL FLOW CONTRACTS ===")
for name,x in d["functions"].items():
    print(f'\n--- {name} line {x["line"]} ---')
    print(x["source"][:6500])
print("\n=== APPROVAL TABLE DDL ===")
for x in d["approval_table_ddl"]: print(x)
print("\n=== PERMISSION BRIDGE ===")
for x in d["permission_bridge"]: print(x)
