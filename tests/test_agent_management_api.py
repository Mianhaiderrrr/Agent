import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agent_management_api import create_agent_management_router
from app.agent_task_store import AgentTaskStore
from app.task_lifecycle import TaskLifecycleManager


class AgentManagementApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "agent.sqlite3")
        self.lifecycle = TaskLifecycleManager(self.store)
        self.owner = "local-owner"
        app = FastAPI()
        app.include_router(create_agent_management_router(
            self.store, self.lifecycle, lambda request: self.owner
        ))
        self.client = TestClient(app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_manual_scheduler_endpoint_runs_bounded_batch(self):
        class FakeOrchestrator:
            executor = object()
        class FakeScheduler:
            orchestrator = FakeOrchestrator()
            def __init__(self):
                self.calls = []
            def run_once(self, *, batch_size):
                self.calls.append(batch_size)
                return {"considered": 1, "succeeded": 1, "failed": 0, "skipped": 0, "tasks": []}
        scheduler = FakeScheduler()
        app = FastAPI()
        app.include_router(create_agent_management_router(
            self.store, self.lifecycle, lambda request: self.owner, scheduler=scheduler
        ))
        client = TestClient(app)
        response = client.post("/api/agent-management/scheduler/run-once?batch_size=3")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["succeeded"], 1)
        self.assertEqual(scheduler.calls, [3])
        overview = client.get("/api/agent-management/overview").json()
        self.assertTrue(overview["executor_configured"])
        self.assertTrue(overview["scheduler_configured"])
        self.assertFalse(overview["automatic_recovery"])

    def test_manual_scheduler_requires_configuration(self):
        response = self.client.post("/api/agent-management/scheduler/run-once")
        self.assertEqual(response.status_code, 503)

    def test_overview_reports_runtime_capabilities_and_task_counts(self):
        self.store.create_task("agent-a", "project_search", {})
        self.store.create_task("agent-a", "project_analysis", {})
        self.store.create_task("agent-b", "project_search", {}, awaiting_approval=True,
                               approval_id="approval-1")
        response = self.client.get("/api/agent-management/overview")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_tasks"], 3)
        self.assertEqual(data["task_counts"]["queued"], 2)
        self.assertEqual(data["task_counts"]["awaiting_approval"], 1)
        self.assertFalse(data["executor_configured"])
        self.assertFalse(data["scheduler_configured"])
        self.assertFalse(data["automatic_recovery"])

    def test_overview_counts_all_tasks_beyond_list_limit(self):
        for index in range(501):
            self.store.create_task("agent-a", "project_search", {"index": index})
        self.store.create_task(
            "agent-a", "project_search", {}, awaiting_approval=True,
            approval_id="approval-overview-overflow",
        )
        response = self.client.get("/api/agent-management/overview")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_tasks"], 502)
        self.assertEqual(data["task_counts"]["queued"], 501)
        self.assertEqual(data["task_counts"]["awaiting_approval"], 1)

    def test_task_list_can_filter_by_status(self):
        queued = self.store.create_task("agent-a", "project_search", {})
        self.store.create_task("agent-a", "project_search", {}, awaiting_approval=True,
                               approval_id="approval-2")
        response = self.client.get("/api/agent-management/tasks?status=queued")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["task_id"] for item in response.json()], [queued["task_id"]])

    def test_owner_can_cancel_queued_task(self):
        task = self.store.create_task("agent-a", "project_search", {})
        response = self.client.post(
            f"/api/agent-management/tasks/{task['task_id']}/cancel",
            json={"reason": "No longer needed."},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")

    def test_owner_can_cancel_approval_waiting_task(self):
        task = self.store.create_task("agent-a", "testing", {},
                                      awaiting_approval=True, approval_id="approval-3")
        response = self.client.post(
            f"/api/agent-management/tasks/{task['task_id']}/cancel", json={}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")

    def test_running_task_cannot_be_cancelled_from_dashboard(self):
        task = self.store.create_task("agent-a", "project_search", {})
        self.store.transition(task["task_id"], "queued", "running")
        response = self.client.post(
            f"/api/agent-management/tasks/{task['task_id']}/cancel", json={}
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "running")

    def test_missing_owner_is_rejected(self):
        app = FastAPI()
        app.include_router(create_agent_management_router(
            self.store, self.lifecycle, lambda request: None
        ))
        response = TestClient(app).get("/api/agent-management/tasks")
        self.assertEqual(response.status_code, 401)

    def test_unknown_task_returns_not_found(self):
        response = self.client.post(
            "/api/agent-management/tasks/not-real/cancel", json={}
        )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
