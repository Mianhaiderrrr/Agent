import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.agent_api import create_agent_router
from app.agent_orchestrator import AgentOrchestrator
from app.agent_task_store import AgentTaskStore


class AgentApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "agent.sqlite3")
        self.executed = []
        self.orchestrator = AgentOrchestrator(
            self.store,
            executor=lambda category, payload: (
                self.executed.append(payload.get("value"))
                or {"status": "completed"}
            ),
            approval_validator=lambda task, actor, approval: True,
            approval_rejector=lambda task, actor, approval: True,
        )
        self.actor = "principal-a"
        app = FastAPI()
        app.include_router(create_agent_router(
            self.orchestrator, lambda request: self.actor,
            approver_resolver=lambda request: "human-reviewer",
        ))
        self.client = TestClient(app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_submit_uses_authenticated_identity_not_request_identity(self):
        response = self.client.post("/api/agent/tasks", json={
            "agent_id": "attacker",
            "category": "project_search",
            "payload": {"value": "safe"},
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["agent_id"], "principal-a")

    def test_list_and_get_are_scoped_to_authenticated_identity(self):
        owned = self.store.create_task("principal-a", "project_search", {})
        self.store.create_task("principal-b", "project_search", {})
        listed = self.client.get("/api/agent/tasks")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([x["task_id"] for x in listed.json()], [owned["task_id"]])
        self.assertEqual(
            self.client.get(f"/api/agent/tasks/{owned['task_id']}").status_code,
            200,
        )
        other = self.store.list_tasks(agent_id="principal-b")[0]
        self.assertEqual(
            self.client.get(f"/api/agent/tasks/{other['task_id']}").status_code,
            404,
        )

    def test_missing_task_returns_404(self):
        self.assertEqual(
            self.client.get("/api/agent/tasks/not-a-task").status_code, 404
        )

    def test_approval_required_task_cannot_be_submitted_without_reference(self):
        response = self.client.post("/api/agent/tasks", json={
            "category": "testing", "payload": {"value": "x"}
        })
        self.assertEqual(response.status_code, 400)

    def test_approval_then_explicit_run_are_separate_requests(self):
        task = self.store.create_task(
            "principal-a", "testing", {"value": "approved"},
            awaiting_approval=True, approval_id="approval-1",
        )
        approved = self.client.post(
            f"/api/agent/tasks/{task['task_id']}/approve",
            json={"approval_id": "approval-1"},
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], "queued")
        self.assertEqual(self.executed, [])
        executed = self.client.post(f"/api/agent/tasks/{task['task_id']}/run")
        self.assertEqual(executed.status_code, 200)
        self.assertEqual(executed.json()["status"], "succeeded")
        self.assertEqual(self.executed, ["approved"])

    def test_run_before_approval_is_rejected(self):
        task = self.store.create_task(
            "principal-a", "testing", {"value": "blocked"},
            awaiting_approval=True, approval_id="approval-2",
        )
        response = self.client.post(f"/api/agent/tasks/{task['task_id']}/run")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.executed, [])

    def test_rejection_uses_separate_rejector(self):
        task = self.store.create_task(
            "principal-a", "testing", {"value": "reject"},
            awaiting_approval=True, approval_id="approval-3",
        )
        response = self.client.post(
            f"/api/agent/tasks/{task['task_id']}/reject",
            json={"approval_id": "approval-3"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertEqual(self.executed, [])

    def test_unauthenticated_requests_are_denied(self):
        app = FastAPI()
        app.include_router(create_agent_router(
            self.orchestrator, lambda request: None
        ))
        client = TestClient(app)
        response = client.get("/api/agent/tasks")
        self.assertEqual(response.status_code, 401)


    def test_approval_fails_closed_without_separate_reviewer_resolver(self):
        task = self.store.create_task(
            "principal-a", "testing", {}, awaiting_approval=True,
            approval_id="approval-no-reviewer",
        )
        app = FastAPI()
        app.include_router(create_agent_router(
            self.orchestrator, lambda request: "principal-a"
        ))
        response = TestClient(app).post(
            f"/api/agent/tasks/{task['task_id']}/approve",
            json={"approval_id": "approval-no-reviewer"},
        )
        self.assertEqual(response.status_code, 403)

    def test_actor_resolver_exception_fails_closed(self):
        app = FastAPI()
        def broken(request):
            raise RuntimeError("auth backend unavailable")
        app.include_router(create_agent_router(self.orchestrator, broken))
        response = TestClient(app).get("/api/agent/tasks")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
