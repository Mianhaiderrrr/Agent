import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.project_workflow import list_project_workflows, workflow_for_task


class ProjectWorkflowTests(unittest.TestCase):
    def task(self, category, status):
        return {
            "id": "task-123",
            "title": "Example workflow",
            "status": status,
            "detail": json.dumps({"category": category, "title": "Example workflow"}),
        }

    def test_queued_task_requires_manual_review(self):
        result = workflow_for_task(self.task("project_search", "queued"))
        self.assertEqual(result["stage"], "manual_review")
        self.assertIsNone(result["approval_endpoint"])
        self.assertIsNone(result["execute_endpoint"])

    def test_project_search_manual_approval_unlocks_execution_approval_stage(self):
        result = workflow_for_task(self.task("project_search", "approved_not_executed"))
        self.assertEqual(result["stage"], "execution_approval")
        self.assertEqual(result["approval_endpoint"], "/api/tasks/task-123/execution-approval")
        self.assertEqual(result["execution_scope"], "read-only project index search")

    def test_analysis_and_testing_have_distinct_scoped_routes(self):
        analysis = workflow_for_task(self.task("project_analysis", "approved_not_executed"))
        testing = workflow_for_task(self.task("testing", "approved_not_executed"))
        self.assertIn("analysis-execution-approval", analysis["approval_endpoint"])
        self.assertIn("testing-execution-approval", testing["approval_endpoint"])
        self.assertNotEqual(analysis["execution_scope"], testing["execution_scope"])

    def test_file_change_requires_protected_change_setup(self):
        result = workflow_for_task(self.task("file_change", "approved_not_executed"))
        self.assertEqual(result["stage"], "protected_change_setup")
        self.assertIsNone(result["approval_endpoint"])
        self.assertIsNone(result["execute_endpoint"])

    def test_ready_to_execute_requires_separate_approval_and_explicit_run(self):
        result = workflow_for_task(self.task("project_analysis", "ready_for_execution"))
        self.assertEqual(result["stage"], "ready_to_execute")
        self.assertEqual(result["approval_decision"], "approve_read_only_execution")
        self.assertEqual(result["execute_endpoint"], "/api/tasks/task-123/execute-analysis")

    def test_running_task_is_not_offered_for_duplicate_execution(self):
        result = workflow_for_task(self.task("testing", "executing"))
        self.assertEqual(result["stage"], "executing")
        self.assertIsNone(result["execute_endpoint"])

    def test_completed_and_failed_tasks_are_terminal_guidance(self):
        self.assertEqual(workflow_for_task(self.task("testing", "completed"))["stage"], "completed")
        self.assertEqual(workflow_for_task(self.task("testing", "failed"))["stage"], "failed")

    def test_unknown_category_is_blocked(self):
        result = workflow_for_task(self.task("development", "approved_not_executed"))
        self.assertEqual(result["stage"], "blocked")
        self.assertIsNone(result["execute_endpoint"])

    def test_workflow_list_reads_existing_legacy_tasks_without_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "workflow.sqlite3"
            con = sqlite3.connect(path)
            con.execute("""CREATE TABLE tasks(
                id TEXT PRIMARY KEY, created_at TEXT, status TEXT, title TEXT,
                detail TEXT, result TEXT)""")
            con.execute("""CREATE TABLE approvals(
                id TEXT PRIMARY KEY, created_at TEXT, status TEXT, action TEXT,
                payload TEXT, note TEXT)""")
            con.execute(
                "INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                ("task-1", "2026-01-01", "queued", "Search task",
                 json.dumps({"category": "project_search"}), "Plan saved"),
            )
            con.commit()
            con.close()
            workflows = list_project_workflows(str(path))
            self.assertEqual(len(workflows), 1)
            self.assertEqual(workflows[0]["stage"], "manual_review")
            con = sqlite3.connect(path)
            status = con.execute("SELECT status FROM tasks WHERE id='task-1'").fetchone()[0]
            con.close()
            self.assertEqual(status, "queued")

    def test_pending_execution_approval_blocks_duplicate_request_stage(self):
        task = self.task("project_search", "approved_not_executed")
        result = workflow_for_task(task, {
            "id": "approval-123",
            "action": "project_search_execution_authorization",
        })
        self.assertEqual(result["stage"], "awaiting_execution_approval")
        self.assertEqual(result["pending_approval_id"], "approval-123")
        self.assertIsNone(result["approval_endpoint"])

    def test_malformed_category_type_fails_closed(self):
        task = self.task("project_search", "approved_not_executed")
        task["detail"] = json.dumps({"category": ["not", "a", "category"]})
        result = workflow_for_task(task)
        self.assertEqual(result["stage"], "blocked")
        self.assertIsNone(result["execute_endpoint"])

    def test_workflow_list_detects_pending_execution_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "workflow.sqlite3"
            con = sqlite3.connect(path)
            con.execute("""CREATE TABLE tasks(
                id TEXT PRIMARY KEY, created_at TEXT, status TEXT, title TEXT,
                detail TEXT, result TEXT)""")
            con.execute("""CREATE TABLE approvals(
                id TEXT PRIMARY KEY, created_at TEXT, status TEXT, action TEXT,
                payload TEXT, note TEXT)""")
            con.execute(
                "INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                ("task-2", "2026-01-02", "approved_not_executed", "Search task",
                 json.dumps({"category": "project_search"}), "Plan approved"),
            )
            con.execute(
                "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
                ("approval-2", "2026-01-02", "pending",
                 "project_search_execution_authorization",
                 json.dumps({"task_id": "task-2"}), "Awaiting review"),
            )
            con.commit()
            con.close()
            workflow = list_project_workflows(str(path))[0]
            self.assertEqual(workflow["stage"], "awaiting_execution_approval")
            self.assertEqual(workflow["pending_approval_id"], "approval-2")
            self.assertIsNone(workflow["approval_endpoint"])

    def test_invalid_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            list_project_workflows(":memory:", 0)


if __name__ == "__main__":
    unittest.main()
