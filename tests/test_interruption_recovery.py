import tempfile
import unittest
from pathlib import Path

from app.agent_orchestrator import AgentOrchestrator, AgentOrchestratorError
from app.agent_task_store import AgentTaskStore
from app.file_change_executor import execute_file_change, FileChangeExecutionError
from tests.test_file_change_executor import FileChangeExecutorTests


class InterruptionRecoveryTests(unittest.TestCase):

    def test_agent_running_task_is_not_reexecuted_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "agent.sqlite3"
            store = AgentTaskStore(db)
            task = store.create_task(
                "agent-a", "project_search", {"marker": "interrupted"}
            )
            store.transition(task["task_id"], "queued", "running")

            restarted_store = AgentTaskStore(db)
            calls = []
            orchestrator = AgentOrchestrator(
                restarted_store,
                executor=lambda category, payload: (
                    calls.append(payload) or {"status": "completed"}
                ),
            )

            self.assertEqual(
                restarted_store.get_task(task["task_id"])["status"],
                "running",
            )
            with self.assertRaises(AgentOrchestratorError):
                orchestrator.run_task(task["task_id"])
            self.assertEqual(calls, [])

    def test_interrupted_file_reservation_is_not_reexecuted(self):
        fixture = FileChangeExecutorTests()
        fixture.setUp()
        try:
            def simulate_process_interruption(payload, **kwargs):
                raise KeyboardInterrupt("simulated process interruption")

            with self.assertRaises(KeyboardInterrupt):
                execute_file_change(
                    fixture.db,
                    fixture.task_id,
                    protection_manager=fixture.manager,
                    change_fn=simulate_process_interruption,
                )

            self.assertEqual(
                fixture.read("SELECT status FROM tasks")[0],
                "executing",
            )
            self.assertEqual(
                fixture.read(
                    "SELECT status FROM approvals WHERE id='protected-1'"
                )[0],
                "executing",
            )
            self.assertEqual(
                fixture.read(
                    "SELECT status FROM approvals WHERE id='task-approval-1'"
                )[0],
                "consumed",
            )

            with self.assertRaises(FileChangeExecutionError):
                execute_file_change(
                    fixture.db,
                    fixture.task_id,
                    protection_manager=fixture.manager,
                )

            self.assertEqual(
                fixture.read("SELECT status FROM tasks")[0],
                "executing",
            )
        finally:
            fixture.tearDown()


    def test_legacy_recovery_inspector_reports_reserved_work_read_only(self):
        from app.execution_recovery import inspect_legacy_execution_recovery
        fixture = FileChangeExecutorTests()
        fixture.setUp()
        try:
            def interrupt(payload, **kwargs):
                raise KeyboardInterrupt("simulated interruption")
            with self.assertRaises(KeyboardInterrupt):
                execute_file_change(fixture.db, fixture.task_id,
                    protection_manager=fixture.manager, change_fn=interrupt)
            before = (
                fixture.read("SELECT status FROM tasks")[0],
                fixture.read("SELECT status FROM approvals WHERE id='protected-1'")[0],
                fixture.read("SELECT status FROM approvals WHERE id='task-approval-1'")[0],
            )
            report = inspect_legacy_execution_recovery(fixture.db)
            self.assertTrue(report["read_only"])
            self.assertEqual(report["automatic_retries"], 0)
            self.assertEqual(report["examined"], 1)
            record = report["records"][0]
            self.assertEqual(record["task_id"], fixture.task_id)
            self.assertEqual(record["task_approval_status"], "consumed")
            self.assertEqual(record["protected_approval_status"], "executing")
            self.assertTrue(record["requires_manual_reconciliation"])
            after = (
                fixture.read("SELECT status FROM tasks")[0],
                fixture.read("SELECT status FROM approvals WHERE id='protected-1'")[0],
                fixture.read("SELECT status FROM approvals WHERE id='task-approval-1'")[0],
            )
            self.assertEqual(before, after)
        finally:
            fixture.tearDown()


    def test_legacy_recovery_endpoint_requires_owner_and_reports_read_only(self):
        import tempfile
        from pathlib import Path
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.agent_management_api import create_agent_management_router
        from app.agent_task_store import AgentTaskStore
        from app.task_lifecycle import TaskLifecycleManager

        fixture = FileChangeExecutorTests()
        fixture.setUp()
        try:
            def interrupt(payload, **kwargs):
                raise KeyboardInterrupt("simulated interruption")

            with self.assertRaises(KeyboardInterrupt):
                execute_file_change(fixture.db, fixture.task_id,
                    protection_manager=fixture.manager, change_fn=interrupt)

            with tempfile.TemporaryDirectory() as temp:
                store = AgentTaskStore(Path(temp) / "agent.sqlite3")
                lifecycle = TaskLifecycleManager(store)
                app = FastAPI()
                app.include_router(create_agent_management_router(
                    store, lifecycle, lambda request: "local-owner",
                    legacy_db_path=fixture.db))
                response = TestClient(app).get(
                    "/api/agent-management/recovery/legacy")
                self.assertEqual(response.status_code, 200)
                report = response.json()
                self.assertTrue(report["read_only"])
                self.assertEqual(report["automatic_retries"], 0)
                self.assertEqual(report["examined"], 1)
                self.assertEqual(report["records"][0]["category"], "file_change")
                self.assertEqual(report["records"][0]["task_id"], fixture.task_id)

                denied = FastAPI()
                denied.include_router(create_agent_management_router(
                    store, lifecycle, lambda request: None,
                    legacy_db_path=fixture.db))
                self.assertEqual(TestClient(denied).get(
                    "/api/agent-management/recovery/legacy").status_code, 401)
        finally:
            fixture.tearDown()

    def test_legacy_recovery_inspector_rejects_invalid_limit(self):
        from app.execution_recovery import inspect_legacy_execution_recovery
        for limit in (0, 501, True, 1.5):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    inspect_legacy_execution_recovery("unused.db", limit=limit)


if __name__ == "__main__":
    unittest.main()