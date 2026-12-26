import json, pathlib, re, sys

source = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
data = json.loads(source.read_text(encoding="utf-8"))

bridge = data["bridge"]
routes = data["routes"]
tables = data["database_tables"]

print("=== BRIDGE IMPLEMENTATION ===")
for name, item in bridge.items():
    code = item["source"]
    print(f"\n[{name}] line={item['line']}")
    for line in code.splitlines():
        s = line.strip()
        if (
            s.startswith(("class ", "def ", "async def "))
            or re.search(r"(REQUIRED_ACTIONS|status|approval|protected|plan_sha256|category|task_id)\s*=", s)
        ):
            print(s[:220])

print("\n=== LEGACY APPROVAL ROUTES ===")
for name, item in routes.items():
    print(f"\n[{name}] line={item['line']}")
    code = item["source"]
    for line in code.splitlines():
        s = line.strip()
        if (
            s.startswith(("def ", "async def "))
            or re.search(r'(["\']action["\']|["\']status["\']|["\']category["\']|["\']plan_sha256["\']|["\']task_id["\'])', s)
            or re.search(r"(approved_for_|ready_for_execution|protected_change|execute_approved)", s)
        ):
            print(s[:220])

print("\n=== DATABASE TABLE COLUMNS ===")
for name, ddl in tables.items():
    print(f"\n[{name}]")
    for line in ddl.splitlines():
        s = line.strip()
        if s and not s.upper().startswith("CREATE TABLE"):
            print(s[:200])

print("\n=== AUDIT INPUT ===")
print("SOURCE_FILES:")
for name, meta in data["files"].items():
    print(f"{name} SHA256={meta['sha256']}")
