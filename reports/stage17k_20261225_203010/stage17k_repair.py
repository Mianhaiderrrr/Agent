from pathlib import Path
import ast

p = Path(r"C:\CreatorStudioAI\agent\reports\stage17k_20261225_203010\stage17k_audit.py")
s = p.read_text(encoding="utf-8-sig")

old = '''                "execute_project_search(" in body or
                "execute_project_analysis(" in body or
                "execute_testing(" in body,
                f"{name} has no visible authorization/executor handoff"
            )'''

new = '''                "execute_project_search(" in body or
                "execute_project_analysis(" in body or
                "execute_testing(" in body or
                "execute_testing_task(DB_PATH, task_id)" in body,
                f"{name} has no visible authorization/executor handoff"
            )'''

if old not in s:
    raise SystemExit("Assertion block not found; audit unchanged.")

updated = s.replace(old, new, 1)
ast.parse(updated)
p.write_text(updated, encoding="utf-8")
print("PASS: AUDIT_PATCHED")