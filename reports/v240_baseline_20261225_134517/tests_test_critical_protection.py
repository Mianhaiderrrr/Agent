import tempfile
import unittest
from pathlib import Path

from app.critical_protection import ProtectionManager, ProtectionError


class ProtectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manager = ProtectionManager(
            root=self.root,
            critical_paths={"app/main.py"},
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_critical_write_requires_approval(self):
        target = self.root / "app/main.py"
        target.parent.mkdir()
        target.write_text("original", encoding="utf-8")

        with self.assertRaises(ProtectionError):
            self.manager.write_text("app/main.py", "changed")

        self.assertEqual(target.read_text(encoding="utf-8"), "original")

    def test_successful_write_creates_verified_backup(self):
        target = self.root / "app/main.py"
        target.parent.mkdir()
        target.write_text("original", encoding="utf-8")

        result = self.manager.write_text(
            "app/main.py", "updated", approved=True
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(target.read_text(encoding="utf-8"), "updated")
        backup = self.root / result["backup"]
        self.assertEqual(backup.read_text(encoding="utf-8"), "original")
        self.assertEqual(result["original_sha256"],
                         result["new_sha256"] if False else
                         __import__("hashlib").sha256(b"original").hexdigest())

    def test_failed_validation_rolls_back(self):
        target = self.root / "app/main.py"
        target.parent.mkdir()
        target.write_text("original", encoding="utf-8")

        with self.assertRaises(ProtectionError):
            self.manager.write_text(
                "app/main.py",
                "invalid",
                approved=True,
                validator=lambda path: False,
            )

        self.assertEqual(target.read_text(encoding="utf-8"), "original")

    def test_new_file_is_removed_on_validation_failure(self):
        with self.assertRaises(ProtectionError):
            self.manager.write_text(
                "new_file.py",
                "invalid",
                validator=lambda path: False,
            )

        self.assertFalse((self.root / "new_file.py").exists())

    def test_path_traversal_is_rejected(self):
        with self.assertRaises(ProtectionError):
            self.manager.write_text("../outside.txt", "unsafe")

    def test_manual_rollback_restores_backup(self):
        target = self.root / "app/main.py"
        target.parent.mkdir()
        target.write_text("original", encoding="utf-8")

        result = self.manager.write_text(
            "app/main.py", "updated", approved=True
        )
        self.manager.rollback(
            "app/main.py",
            self.root / result["backup"],
            approved=True,
        )

        self.assertEqual(target.read_text(encoding="utf-8"), "original")


if __name__ == "__main__":
    unittest.main()