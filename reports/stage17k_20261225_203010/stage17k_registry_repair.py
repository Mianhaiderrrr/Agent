from pathlib import Path
import ast

p = Path(r"C:\CreatorStudioAI\agent\reports\stage17k_20261225_203010\stage17k_audit.py")
s = p.read_text(encoding="utf-8-sig")

old = '''                "execute_testing(" in body,
                f"{name} has no visible authorization/executor handoff"
'''

new = '''                "execute_testing(" in body or
                "execute_testing_task(" in body or
                "execute_file_change_task(" in body,
                f"{name} has no visible authorization/executor handoff"
'''

if old not in s:
    raise SystemExit("Expected assertion tail not found; unchanged.")

updated = s.replace(old, new, 1)
ast.parse(updated)
p.write_text(updated, encoding="utf-8")
print("PASS: REGISTRY_HANDOFF_ASSERTION_UPDATED")