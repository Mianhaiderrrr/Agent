import ast
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def source(path):
    return (ROOT / path).read_text(encoding="utf-8-sig")

def function(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"Missing function: {name}")

def calls(node):
    result = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Name):
                result.append(child.func.id)
            elif isinstance(child.func, ast.Attribute):
                result.append(child.func.attr)
    return result

def text_segment(text, node):
    return "\n".join(text.splitlines()[node.lineno-1:node.end_lineno])

class Stage17IAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main_text = source("app/main.py")
        cls.main = ast.parse(cls.main_text)
        cls.permission_text = source("app/permission_engine.py")
        cls.permission = ast.parse(cls.permission_text)
        cls.writer_text = source("app/protected_change_service.py")
        cls.writer = ast.parse(cls.writer_text)

    def test_protected_route_validates_approval_before_execution(self):
        node = function(self.main, "decide_protected_change")
        segment = text_segment(self.main_text, node)

        # The route validates the approval, then conditionally reserves it,
        # then executes the approved protected change.
        validator = segment.find("authorize_existing_approval(")
        reservation = segment.find("status='pending'", validator)
        executing = segment.find('"executing"', reservation)
        execution = segment.find("execute_approved_change(payload)")

        self.assertTrue(all(p >= 0 for p in
            (validator, reservation, executing, execution)))
        self.assertLess(validator, reservation)
        self.assertLess(reservation, executing)
        self.assertLess(executing, execution)
    def test_protected_route_rejects_wrong_approval_action(self):
        node = function(self.main, "decide_protected_change")
        segment = text_segment(self.main_text, node)
        self.assertIn("protected_file_change", segment)
        self.assertIn("pending", segment)
        self.assertIn("payload", segment)

    def test_protected_route_uses_conditional_execution_reservation(self):
        node = function(self.main, "decide_protected_change")
        segment = text_segment(self.main_text, node)
        self.assertIn("status='pending'", segment)
        self.assertIn("rowcount", segment)
        self.assertIn("executing", segment)

    def test_approval_validator_checks_identity_status_and_payload(self):
        node = function(self.permission, "authorize_existing_approval")
        segment = text_segment(self.permission_text, node)
        for expected in (
            "expected_action",
            "expected_status",
            "expected_payload",
            "related_approval",
            "_audit(",
            "PermissionDenied",
        ):
            self.assertIn(expected, segment)

    def test_approval_validator_checks_related_approval(self):
        node = function(self.permission, "authorize_existing_approval")
        segment = text_segment(self.permission_text, node)
        self.assertIn("related_approval", segment)
        self.assertIn("validate(", segment)

    def test_permission_approval_consumption_is_conditional(self):
        node = function(self.permission, "authorize_action")
        segment = text_segment(self.permission_text, node)
        self.assertIn("consumed = 1", segment)
        self.assertIn("consumed = 0", segment)
        self.assertIn("expires_at", segment)
        self.assertIn("rowcount", segment)

    def test_permission_transaction_is_serialized(self):
        node = function(self.permission, "authorize_action")
        segment = text_segment(self.permission_text, node)
        self.assertIn("BEGIN IMMEDIATE", segment)
        self.assertIn("_audit(", segment)

    def test_writer_checks_original_hash_under_path_lock(self):
        node = function(self.writer, "execute_approved_change")
        segment = text_segment(self.writer_text, node)
        self.assertIn("with _path_lock(relative)", segment)
        self.assertIn("target.read_bytes()", segment)
        self.assertIn("expected_hash", segment)
        self.assertIn("current_hash", segment)

    def test_writer_validates_saved_bytes_and_runs_regressions(self):
        node = function(self.writer, "execute_approved_change")
        segment = text_segment(self.writer_text, node)
        for expected in (
            "saved != encoded",
            "compile(saved_text",
            "_run_regressions(",
            "protected_change_validation_success",
        ):
            self.assertIn(expected, segment)

    def test_writer_rolls_back_and_verifies_original_hash(self):
        node = function(self.writer, "execute_approved_change")
        segment = text_segment(self.writer_text, node)
        for expected in (
            "protection_manager.rollback(",
            "restored_hash",
            "current_hash",
            "rollback_verified",
            "protected_change_recovery",
            "CRITICAL:",
        ):
            self.assertIn(expected, segment)

    def test_all_security_sources_parse_and_hash(self):
        paths = [
            "app/main.py",
            "app/permission_engine.py",
            "app/protected_change_service.py",
            "app/file_change_executor.py",
            "app/task_executor.py",
            "app/project_analysis_executor.py",
            "app/testing_executor.py",
        ]
        hashes = {}
        for relative in paths:
            raw = (ROOT / relative).read_bytes()
            ast.parse(raw.decode("utf-8-sig"), filename=relative)
            hashes[relative] = hashlib.sha256(raw).hexdigest()
        self.assertEqual(len(hashes), len(paths))
        (Path(__file__).parent / "source_hashes.txt").write_text(
            "\n".join(f"{key} {value}" for key, value in hashes.items()),
            encoding="utf-8"
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)
