import hashlib
import tempfile
import unittest
from pathlib import Path

from app.critical_protection import ProtectionManager
from app.protected_change_service import (
    ProtectedChangeError,
    execute_approved_change,
    inspect_target,
)


class ProtectedChangeServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "sample.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.manager = ProtectionManager(root=self.root)

    def tearDown(self):
        self.temp.cleanup()

    def payload(self, content="VALUE = 2\n"):
        info = inspect_target("sample.py", self.manager)
        return {
            "path": "sample.py",
            "content": content,
            "original_sha256": info["sha256"],
        }

    def test_applies_valid_change_and_creates_backup(self):
        result = execute_approved_change(self.payload(), self.manager)
        self.assertEqual(result["status"], "applied")
        self.assertEqual(
            (self.root / "sample.py").read_text(encoding="utf-8"),
            "VALUE = 2\n",
        )
        self.assertTrue(result["backup"])
        self.assertEqual(
            hashlib.sha256((self.root / "sample.py").read_bytes()).hexdigest(),
            result["new_sha256"],
        )

    def test_stale_hash_rejected_without_write(self):
        payload = self.payload()
        (self.root / "sample.py").write_text("VALUE = 99\n", encoding="utf-8")
        with self.assertRaises(ProtectedChangeError):
            execute_approved_change(payload, self.manager)
        self.assertEqual(
            (self.root / "sample.py").read_text(encoding="utf-8"),
            "VALUE = 99\n",
        )

    def test_invalid_python_rejected_without_write(self):
        payload = self.payload("def broken(:\n")
        with self.assertRaises(ProtectedChangeError):
            execute_approved_change(payload, self.manager)
        self.assertEqual(
            (self.root / "sample.py").read_text(encoding="utf-8"),
            "VALUE = 1\n",
        )

    def test_non_python_target_rejected(self):
        (self.root / "notes.txt").write_text("keep", encoding="utf-8")
        with self.assertRaises(ProtectedChangeError):
            inspect_target("notes.txt", self.manager)

    def test_path_traversal_rejected(self):
        with self.assertRaises(Exception):
            inspect_target("../outside.py", self.manager)


if __name__ == "__main__":
    unittest.main()
