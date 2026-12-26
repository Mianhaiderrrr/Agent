import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app.protected_change_service as service


class FakeProtectionManager:
    def __init__(self, root):
        self.root = Path(root)
        self.backups = self.root / "backups"
        self.backups.mkdir()
        self.fail_write = False
        self.fail_rollback = False

    def write_text(self, relative, content, approved=False):
        target = self.root / relative
        if self.fail_write:
            raise RuntimeError("injected write failure")
        original = target.read_bytes()
        backup = self.backups / "original.bak"
        backup.write_bytes(original)
        target.write_bytes(content.encode("utf-8"))
        return {"status": "success", "backup": str(backup)}

    def rollback(self, relative, backup, approved=False):
        if self.fail_rollback:
            raise RuntimeError("injected rollback failure")
        (self.root / relative).write_bytes(Path(backup).read_bytes())


class Stage17GRuntimeAudit(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.relative = "app/sample.py"
        self.target = self.root / self.relative
        self.target.parent.mkdir(parents=True)
        self.original = b"value = 'original'\n"
        self.target.write_bytes(self.original)
        self.original_hash = hashlib.sha256(self.original).hexdigest()
        self.manager = FakeProtectionManager(self.root)
        self.payload = {
            "path": self.relative,
            "content": "value = 'updated'\n",
            "original_sha256": self.original_hash,
        }
        self.target_patch = patch.object(
            service, "_target",
            return_value=(self.target, self.relative)
        )
        self.target_patch.start()
        self.audit_patch = patch.object(service, "_audit", return_value=None)
        self.audit_patch.start()
        self.regression_patch = patch.object(
            service, "_run_regressions", return_value={"status": "passed"}
        )
        self.regression_patch.start()

    def tearDown(self):
        self.regression_patch.stop()
        self.audit_patch.stop()
        self.target_patch.stop()
        self.temp.cleanup()

    def execute(self, payload=None):
        return service.execute_approved_change(
            self.payload if payload is None else payload,
            protection_manager=self.manager,
        )

    def test_success_returns_verified_hash_and_validation(self):
        result = self.execute()
        self.assertEqual(result["status"], "applied")
        self.assertEqual(self.target.read_text(encoding="utf-8"), "value = 'updated'\n")
        self.assertEqual(result["original_sha256"], self.original_hash)
        self.assertEqual(
            result["new_sha256"],
            hashlib.sha256(self.target.read_bytes()).hexdigest()
        )
        self.assertTrue(result["validation"]["byte_match"])
        self.assertTrue(result["validation"]["python_compile"])
        self.assertTrue(result["validation"]["audit_recorded"])

    def test_stale_original_hash_rejects_before_write(self):
        self.payload["original_sha256"] = "0" * 64
        with self.assertRaises(service.ProtectedChangeError):
            self.execute()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_invalid_python_rejects_before_write(self):
        self.payload["content"] = "def broken(:\n"
        with self.assertRaises(service.ProtectedChangeError):
            self.execute()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_write_failure_verifies_original_state(self):
        self.manager.fail_write = True
        with self.assertRaisesRegex(
            service.ProtectedChangeError, "Original file state verified"
        ):
            self.execute()
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_regression_failure_rolls_back_and_verifies_hash(self):
        self.regression_patch.stop()
        self.regression_patch = patch.object(
            service, "_run_regressions",
            side_effect=RuntimeError("injected regression failure")
        )
        self.regression_patch.start()

        with self.assertRaisesRegex(
            service.ProtectedChangeError, "Original file was restored"
        ):
            self.execute()

        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(
            hashlib.sha256(self.target.read_bytes()).hexdigest(),
            self.original_hash
        )

    def test_rollback_failure_is_reported_as_critical(self):
        self.manager.fail_rollback = True
        self.regression_patch.stop()
        self.regression_patch = patch.object(
            service, "_run_regressions",
            side_effect=RuntimeError("injected regression failure")
        )
        self.regression_patch.start()

        with self.assertRaisesRegex(
            service.ProtectedChangeError,
            "could NOT be verified|could not be verified"
        ):
            self.execute()

    def test_audit_failure_after_validation_triggers_rollback(self):
        self.audit_patch.stop()
        self.audit_patch = patch.object(
            service, "_audit",
            side_effect=["injected audit failure", None]
        )
        self.audit_patch.start()

        with self.assertRaisesRegex(
            service.ProtectedChangeError, "Original file was restored"
        ):
            self.execute()

        self.assertEqual(self.target.read_bytes(), self.original)

    def test_non_dictionary_payload_rejected(self):
        with self.assertRaises(service.ProtectedChangeError):
            self.execute([])

    def test_missing_hash_rejected(self):
        self.payload["original_sha256"] = None
        with self.assertRaises(service.ProtectedChangeError):
            self.execute()
        self.assertEqual(self.target.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main(verbosity=2)