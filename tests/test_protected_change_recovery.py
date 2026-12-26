import tempfile
import unittest
from pathlib import Path

from app.critical_protection import ProtectionManager
from app.protected_change_service import (
    ProtectedChangeError,
    execute_approved_change,
    inspect_target,
)


class FaultInjectingManager:
    def __init__(self, root, fail_rollback=False):
        self.inner = ProtectionManager(root=root)
        self.root = self.inner.root
        self.fail_rollback = fail_rollback

    def write_text(self, relative, content, **kwargs):
        result = self.inner.write_text(relative, content, **kwargs)
        target = self.root / relative
        # Simulate corruption after the manager's successful atomic write.
        target.write_text("INVALID POST-WRITE CONTENT !!!\n", encoding="utf-8")
        return result

    def rollback(self, relative, backup, **kwargs):
        if self.fail_rollback:
            raise RuntimeError("Injected rollback failure for testing.")
        return self.inner.rollback(relative, backup, **kwargs)

    def _record(self, record):
        return self.inner._record(record)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.target = self.root / "sample.py"
        self.original = b"VALUE = 1\n"
        self.target.write_bytes(self.original)

    def tearDown(self):
        self.temp.cleanup()

    def payload(self):
        info = inspect_target(
            "sample.py",
            ProtectionManager(root=self.root),
        )
        return {
            "path": "sample.py",
            "content": "VALUE = 2\n",
            "original_sha256": info["sha256"],
        }

    def test_post_write_corruption_is_rolled_back_and_verified(self):
        manager = FaultInjectingManager(self.root)

        with self.assertRaises(ProtectedChangeError) as caught:
            execute_approved_change(self.payload(), manager)

        self.assertIn("SHA256 was verified", str(caught.exception))
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_rollback_failure_is_reported_truthfully(self):
        manager = FaultInjectingManager(
            self.root,
            fail_rollback=True,
        )

        with self.assertRaises(ProtectedChangeError) as caught:
            execute_approved_change(self.payload(), manager)

        self.assertIn("could not be verified", str(caught.exception))
        self.assertIn("Injected rollback failure", str(caught.exception))
        self.assertNotEqual(self.target.read_bytes(), self.original)

    def test_stale_hash_still_prevents_write(self):
        manager = ProtectionManager(root=self.root)
        payload = self.payload()
        self.target.write_text("VALUE = 99\n", encoding="utf-8")
        changed = self.target.read_bytes()

        with self.assertRaises(ProtectedChangeError):
            execute_approved_change(payload, manager)

        self.assertEqual(self.target.read_bytes(), changed)


if __name__ == "__main__":
    unittest.main()