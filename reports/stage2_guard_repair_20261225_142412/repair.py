from pathlib import Path
import sys
import ast

p = Path(sys.argv[1])
s = p.read_text(encoding="utf-8")

old = "    return target, target.relative_to(root).as_posix()\n"

new = """    relative = target.relative_to(root).as_posix()

    if relative.lower() == "tests" or relative.lower().startswith("tests/"):
        raise ProtectedChangeError(
            "Protected changes to the tests directory are not allowed."
        )

    return target, relative
"""

if s.count(old) != 1:
    raise SystemExit("Expected unique insertion point not found.")

if "if relative.lower() == \"tests\"" in s:
    raise SystemExit("Unexpected existing guard; refusing duplicate patch.")

s = s.replace(old, new, 1)
ast.parse(s)
p.write_text(s, encoding="utf-8", newline="\n")
print("GUARD_PATCH=PASS")
