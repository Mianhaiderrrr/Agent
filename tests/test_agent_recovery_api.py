import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agent_task_store import AgentTaskStore
from app.agent_management_api import create_agent_management_router
from app.task_lifecycle import TaskLifecycleManager


class AgentRecoveryApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "agent.sqlite3")
        self.lifecycle = TaskLifecycleManager(self.store)

        self.stale = self.store.create_task("agent-a", "project_search", {})
        self.store.transition(self.stale["task_id"], "queued", "running")
        with self.store._connect() as con:
            con.execute(
                "UPDATE agent_tasks SET claimed_at=1 WHERE task_id=?",
                (self.stale["task_id"],),
            )

        self.recent = self.store.create_task("agent-a", "project_search", {})
        self.store.transition(self.recent["task_id"], "queued", "running")

    def tearDown(self):
        self.tmp.cleanup()

    def client(self, owner=True):
        app = FastAPI()
        app.include_router(create_agent_management_router(
            self.store, self.lifecycle,
            lambda request: "local-owner" if owner else None,
        ))
        return TestClient(app)

    def test_owner_can_recover_stale_tasks_without_replay(self):
        response = self.client().post(
            "/api/agent-management/recovery/agent?max_running_seconds=30"
        )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(result["automatic_retries"], 0)
        self.assertEqual(
            self.store.get_task(self.stale["task_id"])["status"], "failed"
        )
        self.assertEqual(
            self.store.get_task(self.recent["task_id"])["status"], "running"
        )

    def test_recovery_requires_owner(self):
        response = self.client(owner=False).post(
            "/api/agent-management/recovery/agent"
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            self.store.get_task(self.stale["task_id"])["status"], "running"
        )

    def test_invalid_parameters_are_rejected(self):
        client = self.client()
        for query in ("limit=0", "limit=501",
                      "max_running_seconds=0", "max_running_seconds=604801"):
            with self.subTest(query=query):
                response = client.post(
                    "/api/agent-management/recovery/agent?" + query
                )
                self.assertEqual(response.status_code, 422)

    def test_overview_keeps_automatic_recovery_disabled(self):
        response = self.client().get("/api/agent-management/overview")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["automatic_recovery"])


if __name__ == "__main__":
    unittest.main()