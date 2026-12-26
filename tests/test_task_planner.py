import unittest
from app.task_planner import create_plan

class TaskPlannerTests(unittest.TestCase):
    def test_creates_development_plan(self):
        self.assertEqual(create_plan("Build a new audio module")["category"], "development")

    def test_file_changes_require_protected_approval(self):
        p = create_plan("Modify the audio processing module")
        self.assertEqual(p["category"], "file_change")
        self.assertTrue(p["requires_user_approval"])
        self.assertTrue(p["requires_protected_change_approval"])

    def test_analysis_plan(self):
        self.assertEqual(create_plan("Analyze project dependencies")["category"], "project_analysis")

    def test_testing_plan(self):
        self.assertEqual(create_plan("Run regression tests")["category"], "testing")

    def test_search_plan(self):
        self.assertEqual(create_plan("Find the subtitle module")["category"], "project_search")

    def test_search_priority_with_development_keyword(self):
        self.assertEqual(create_plan("Find the module to build")["category"], "project_search")

    def test_unknown_request_is_general(self):
        self.assertEqual(create_plan("Prepare something useful")["category"], "general")

    def test_empty_request_rejected(self):
        with self.assertRaises(ValueError):
            create_plan(" ")

    def test_oversized_request_rejected(self):
        with self.assertRaises(ValueError):
            create_plan("a" * 5001)

    def test_non_text_rejected(self):
        with self.assertRaises(ValueError):
            create_plan(None)

    def test_planner_never_executes(self):
        p = create_plan("Create a new Python module")
        self.assertFalse(p["execution"]["performed"])
        self.assertFalse(p["execution"]["commands_executed"])
        self.assertFalse(p["execution"]["files_modified"])

if __name__ == "__main__":
    unittest.main()