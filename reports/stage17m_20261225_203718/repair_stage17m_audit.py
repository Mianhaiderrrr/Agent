from pathlib import Path
import ast
import re

p = Path(r"C:\CreatorStudioAI\agent\reports\stage17m_20261225_203718\stage17m_audit.py")
text = p.read_text(encoding="utf-8-sig")

def replace_method(source, method_name, replacement):
    pattern = rf"(?ms)^    def {re.escape(method_name)}\(self\):.*?(?=^    def |\Z)"
    updated, count = re.subn(pattern, replacement.rstrip() + "\n\n", source, count=1)
    if count != 1:
        raise RuntimeError(f"Could not uniquely replace {method_name}; audit unchanged.")
    return updated

text = replace_method(text, "test_registry_dispatches_are_registered", '''
    def test_registry_dispatches_are_registered(self):
        text = source("app/executor_registry.py")
        tree = ast.parse(text)
        functions = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        expected = {
            "execute_project_search",
            "execute_project_analysis",
            "execute_testing_task",
            "execute_file_change_task",
            "execute_registered",
        }
        self.assertTrue(expected.issubset(functions))

        registry_node = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "_EXECUTORS"
        )
        registry_text = ast.get_source_segment(text, registry_node)
        for category in ("project_search", "project_analysis", "testing", "file_change"):
            self.assertIn(category, registry_text)
''')

text = replace_method(text, "test_executor_permission_bridge_is_present", '''
    def test_executor_permission_bridge_is_present(self):
        registry = source("app/executor_registry.py")
        self.assertIn("execute_registered", registry)
        self.assertIn("_EXECUTORS", registry)
        self.assertIn("ALLOWED_CATEGORIES", registry)

        executor_sources = (
            ("app/task_executor.py", "execute_project_search"),
            ("app/project_analysis_executor.py", "execute_project_analysis"),
            ("app/testing_executor.py", "execute_testing"),
            ("app/file_change_executor.py", "execute_file_change"),
        )
        for relative, function_name in executor_sources:
            text = source(relative)
            tree = ast.parse(text)
            functions = {
                node.name: node
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef)
            }
            self.assertIn(function_name, functions, relative)
''')

compile(text, str(p), "exec")
tmp = p.with_suffix(".py.tmp")
tmp.write_text(text, encoding="utf-8")
tmp.replace(p)
print("PASS: STAGE17M_AUDIT_ASSERTIONS_REPAIRED")
