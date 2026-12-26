import json, pathlib, sys

report = pathlib.Path(sys.argv[1])
data = json.loads((report/"architecture.json").read_text(encoding="utf-8"))

def names(items):
    return ", ".join(
        x if isinstance(x,str) else x.get("name","?")
        for x in items
    )

lines = ["=== MODULES ==="]
for m in data["modules"]:
    if "parse_error" in m:
        lines.append(f'ERROR {m["file"]}: {m["parse_error"]}')
        continue
    lines.append(f'\n{m["file"]} | {m["lines"]} lines')
    lines.append("  Classes: "+names(m.get("classes",[])))
    lines.append("  Functions: "+names(m.get("functions",[])))

lines.append("\n=== TESTS ===")
for t in data["tests"]:
    lines.append(f'{t["file"]}: {len(t.get("cases",[]))} tests')

lines.append("\n=== IMPLEMENTATION MARKERS ===")
for x in data.get("gaps",[]):
    lines.append(f'{x["file"]}:{x["line"]}: {x["text"]}')

output="\n".join(lines)
(report/"architecture_summary.txt").write_text(output,encoding="utf-8")
print(output)
