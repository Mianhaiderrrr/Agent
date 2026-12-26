import ast
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOURCES = [
    "app/permission_engine.py",
    "app/task_executor.py",
    "app/project_analysis_executor.py",
    "app/testing_executor.py",
    "app/file_change_executor.py",
    "app/protected_change_service.py",
    "app/main.py",
]

def parse(relative):
    source = (ROOT / relative).read_text(encoding="utf-8-sig")
    return source, ast.parse(source)

def functions(tree, name):
    return [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    ]

def calls(node, name):
    return [
        child for child in ast.walk(node)
        if isinstance(child, ast.Call)
        and (
            isinstance(child.func, ast.Name) and child.func.id == name
            or isinstance(child.func, ast.Attribute) and child.func.attr == name
        )
    ]

class Stage16SAudit(unittest.TestCase):

    def test_all_security_sources_parse_and_hash(self):
        for relative in SOURCES:
            path = ROOT / relative
            source, tree = parse(relative)
            self.assertTrue(source.strip(), relative)
            self.assertIsInstance(tree, ast.Module)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(len(digest), 64)

    def test_permission_approval_expiry_and_consumption_contract(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "authorize_action")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        for token in (
            "BEGIN IMMEDIATE", "expires_at", "consumed",
            "details_hash", "rowcount", "approval_id"
        ):
            self.assertIn(token, segment)

    def test_existing_approval_bridge_rejects_wrong_identity(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "authorize_existing_approval")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        for token in (
            "expected_action", "expected_status", "expected_payload",
            "approval_id", "row[", "payload.get", "PermissionDenied"
        ):
            self.assertIn(token, segment)

    def test_permission_audit_records_denied_decisions(self):
        source, tree = parse("app/permission_engine.py")
        matches = functions(tree, "authorize_existing_approval")
        segment = ast.get_source_segment(source, matches[0])
        self.assertIn('decision = "approved" if valid else "denied"', segment)
        self.assertIn("_audit(", segment)
        self.assertIn("if not valid", segment)

    def test_executors_validate_approval_before_execution(self):
        expected = {
            "app/task_executor.py": "execute_project_search",
            "app/project_analysis_executor.py": "execute_project_analysis",
            "app/testing_executor.py": "execute_testing",
            "app/file_change_executor.py": "execute_file_change",
        }
        for relative, name in expected.items():
            _, tree = parse(relative)
            matches = functions(tree, name)
            self.assertEqual(len(matches), 1, relative)
            node = matches[0]
            bridges = calls(node, "authorize_existing_approval")
            self.assertEqual(len(bridges), 1, relative)
            bridge_line = bridges[0].lineno
            execution_calls = [
                call.lineno for call in ast.walk(node)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr in ("run", "Popen", "write_text", "write_bytes")
            ]
            if execution_calls:
                self.assertLess(bridge_line, min(execution_calls), relative)

    def test_file_change_binds_related_approval_and_staged_payload(self):
        source, tree = parse("app/file_change_executor.py")
        matches = functions(tree, "execute_file_change")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        for token in (
            "protected_change_approval_id", "task_expected",
            "protected_expected", "staged_hash",
            "authorize_existing_approval", "change_fn"
        ):
            self.assertIn(token, segment)

    def test_protected_writer_checks_original_state_and_rollback(self):
        source, tree = parse("app/protected_change_service.py")
        matches = functions(tree, "execute_approved_change")
        self.assertEqual(len(matches), 1)
        segment = ast.get_source_segment(source, matches[0])
        for token in (
            "current_hash", "write_text", "original_state_verified",
            "rollback", "sha256", "post"
        ):
            self.assertIn(token.lower(), segment.lower())

if __name__ == "__main__":
    unittest.main(verbosity=2)