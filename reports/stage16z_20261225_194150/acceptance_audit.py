import ast
import hashlib
import json
from pathlib import Path

root = Path.cwd()
manifest = Path(__file__).with_name("source_files.json")
files = json.loads(manifest.read_text(encoding="utf-8-sig"))

results = []
for name in files:
    path = root / name
    if not path.is_file():
        raise FileNotFoundError(name)
    source = path.read_text(encoding="utf-8-sig")
    ast.parse(source, filename=name)
    results.append({
        "file": name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "syntax": "PASS"
    })

print("APPLICATION_AST_AND_HASH=PASS")
print(json.dumps(results, indent=2))
