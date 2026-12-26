
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.critical_protection import ProtectionManager
from app.protected_change_service import (
    ProtectedChangeError,
    _REGRESSION_POLICIES,
    _REGRESSION_TEST_MODULES,
    execute_approved_change,
    inspect_target,
)


class RegressionGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.target = self.root / "sample.py"
        self.original = b"VALUE = 1\n"
        self.target.write_bytes(self.original)
        self.manager = ProtectionManager(root=self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_critical_policies_use_fixed_test_modules(self):
        for path in (
            "app/critical_protection.py",
            "app/protected_change_service.py",
            "app/main.py",
        ):
            self.assertEqual(
                _REGRESSION_POLICIES[path],
                _REGRESSION_TEST_MODULES,
            )

    def test_regression_failure_restores_original_file(self):
        info = inspect_target("sample.py", self.manager)
        payload = {
            "path": "sample.py",
            "content": "VALUE = 2\n",
            "original_sha256": info["sha256"],
        }

        with patch.dict(
            _REGRESSION_POLICIES,
            {"sample.py": _REGRESSION_TEST_MODULES},
        ):
            with patch(
                "app.protected_change_service._run_regressions",
                side_effect=RuntimeError("Injected regression failure."),
            ):
                with self.assertRaises(ProtectedChangeError):
                    execute_approved_change(payload, self.manager)

        self.assertEqual(self.target.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
