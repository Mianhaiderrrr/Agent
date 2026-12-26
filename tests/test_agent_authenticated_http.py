import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agent_api import create_agent_router
from app.agent_task_store import AgentTaskStore
from app.local_auth import (
    COOKIE_NAME,
    LocalAuthenticationMiddleware,
    create_session,
    init_auth,
    setup_account,
    verify_session,
)
from app.local_security import LocalBrowserSecurityMiddleware
from app.agent_orchestrator import AgentOrchestrator


class AuthenticatedAgentHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.auth_db = root / "auth.sqlite3"
        self.task_db = root / "agent_tasks.sqlite3"
        self.key = root / "setup.key"
        self.password = "Agent-HTTP-Integration-Password-123!"

        init_auth(self.auth_db, self.key)
        setup_account(
            self.auth_db,
            self.key,
            self.key.read_text().strip(),
            self.password,
        )
        self.token = create_session(self.auth_db, self.password)

        self.store = AgentTaskStore(self.task_db)
        self.executed = []
        self.orchestrator = AgentOrchestrator(
            self.store,
            executor=lambda category, payload: (
                self.executed.append(category) or {"status": "completed"}
            ),
            approval_validator=lambda task, actor, approval: True,
            approval_rejector=lambda task, actor, approval: True,
        )

        app = FastAPI()

        def actor_resolver(request):
            token = request.cookies.get(COOKIE_NAME)
            return "creator-agent" if verify_session(self.auth_db, token) else None

        def approver_resolver(request):
            token = request.cookies.get(COOKIE_NAME)
            return "local-owner" if verify_session(self.auth_db, token) else None

        app.include_router(create_agent_router(
            self.orchestrator,
            actor_resolver=actor_resolver,
            approver_resolver=approver_resolver,
        ))
        app.add_middleware(
            LocalAuthenticationMiddleware,
            db_path=self.auth_db,
        )
        app.add_middleware(LocalBrowserSecurityMiddleware)

        self.client = TestClient(
            app,
            base_url="http://127.0.0.1:8765",
            headers={"Host": "127.0.0.1:8765"},
        )
        self.client.cookies.set(COOKIE_NAME, self.token)

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def headers(self, mutation=False, origin="http://127.0.0.1:8765"):
        result = {"Origin": origin}
        if mutation:
            result["X-Jarvis-Request"] = "1"
        return result

    def test_missing_session_is_denied(self):
        self.client.cookies.clear()
        response = self.client.get(
            "/api/agent/tasks",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 401)

    def test_valid_session_can_list_tasks(self):
        response = self.client.get(
            "/api/agent/tasks",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_authenticated_submit_uses_trusted_actor(self):
        response = self.client.post(
            "/api/agent/tasks",
            headers=self.headers(mutation=True),
            json={
                "agent_id": "untrusted-client-value",
                "category": "project_search",
                "payload": {"query": "integration test"},
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["agent_id"], "creator-agent")

    def test_task_ownership_is_enforced_over_http(self):
        other = self.store.create_task(
            "different-agent",
            "project_search",
            {"query": "private"},
        )
        response = self.client.get(
            f"/api/agent/tasks/{other['task_id']}",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 404)

    def test_mutation_without_request_header_is_rejected(self):
        before = self.store.list_tasks(agent_id="creator-agent")
        response = self.client.post(
            "/api/agent/tasks",
            headers=self.headers(mutation=False),
            json={
                "category": "project_search",
                "payload": {"query": "must not be created"},
            },
        )
        self.assertNotEqual(response.status_code, 201)
        after = self.store.list_tasks(agent_id="creator-agent")
        self.assertEqual(len(after), len(before))

    def test_external_origin_is_rejected(self):
        before = self.store.list_tasks(agent_id="creator-agent")
        response = self.client.post(
            "/api/agent/tasks",
            headers=self.headers(
                mutation=True,
                origin="https://untrusted.example",
            ),
            json={
                "category": "project_search",
                "payload": {"query": "must not be created"},
            },
        )
        self.assertNotEqual(response.status_code, 201)
        after = self.store.list_tasks(agent_id="creator-agent")
        self.assertEqual(len(after), len(before))


if __name__ == "__main__":
    unittest.main()
