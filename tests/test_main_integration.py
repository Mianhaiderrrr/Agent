import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.local_auth import (
    LocalAuthenticationMiddleware, init_auth,
    setup_account, create_session
)
from app.local_security import LocalBrowserSecurityMiddleware


class MainMiddlewareIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "auth.sqlite3"
        self.key = Path(self.tmp.name) / "setup.key"
        init_auth(self.db, self.key)
        self.password = "Integration-Test-Password-123!"
        setup_account(self.db, self.key, self.key.read_text().strip(), self.password)

        app = FastAPI()
        app.add_middleware(LocalAuthenticationMiddleware, db_path=self.db)
        app.add_middleware(LocalBrowserSecurityMiddleware)

        @app.get("/api/status")
        def status():
            return {"status": "ok"}

        @app.post("/api/change")
        def change():
            return {"status": "accepted"}

        self.client = TestClient(
            app,
            base_url="http://127.0.0.1",
        )
        self.token = create_session(self.db, self.password)

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def headers(self, mutation=False):
        result = {"Origin": "http://127.0.0.1"}
        if mutation:
            result["X-Jarvis-Request"] = "1"
        return result

    def test_api_denies_missing_session(self):
        response = self.client.get(
            "/api/status", headers=self.headers()
        )
        self.assertEqual(response.status_code, 401)

    def test_api_accepts_valid_session(self):
        response = self.client.get(
            "/api/status",
            cookies={"jarvis_session": self.token},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)

    def test_mutation_requires_request_header(self):
        response = self.client.post(
            "/api/change",
            cookies={"jarvis_session": self.token},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 403)

    def test_mutation_accepts_valid_local_request(self):
        response = self.client.post(
            "/api/change",
            cookies={"jarvis_session": self.token},
            headers=self.headers(True),
        )
        self.assertEqual(response.status_code, 200)

    def test_external_origin_is_rejected(self):
        response = self.client.get(
            "/api/status",
            cookies={"jarvis_session": self.token},
            headers={"Origin": "https://example.com"},
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()

class ActualMainRouteTests(unittest.TestCase):
    def setUp(self):
        import sqlite3
        from contextlib import contextmanager
        from unittest.mock import patch
        import app.main as main
        from app.local_auth import init_auth, setup_account, create_session
        from app.conversation_memory import ConversationStore

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.db = Path(self.tmp.name) / "isolated.sqlite3"
        self.key = Path(self.tmp.name) / "setup.key"
        init_auth(self.db, self.key)
        password = "Integration-Test-Password-123!"
        setup_account(self.db, self.key, self.key.read_text().strip(), password)

        con = sqlite3.connect(self.db)
        try:
            con.executescript("""
                CREATE TABLE tasks(id TEXT PRIMARY KEY, created_at TEXT,
                    status TEXT, title TEXT, detail TEXT, result TEXT);
                CREATE TABLE approvals(id TEXT PRIMARY KEY, created_at TEXT,
                    status TEXT, action TEXT, payload TEXT, note TEXT);
                CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT, level TEXT, message TEXT);
                INSERT INTO tasks VALUES('t1','2026-01-01','completed',
                    'Test','Detail','{}');
                INSERT INTO approvals VALUES('a1','2026-01-01','pending',
                    'test','{}','');
                INSERT INTO events(created_at,level,message)
                    VALUES('2026-01-01','info','test event');
            """)
            con.commit()
        finally:
            con.close()

        @contextmanager
        def isolated_db():
            connection = sqlite3.connect(self.db)
            connection.row_factory = sqlite3.Row
            try:
                yield connection
            finally:
                connection.close()

        self.db_patch = patch.object(main, "db", isolated_db)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.memory_patch = patch.object(main, "CONVERSATION_STORE", ConversationStore(self.db))
        self.memory_patch.start()
        self.addCleanup(self.memory_patch.stop)

        app = FastAPI()
        app.router.routes.extend([
            route for route in main.app.routes
            if getattr(route, "path", "").startswith("/api/")
        ])
        app.add_middleware(
            LocalAuthenticationMiddleware, db_path=self.db
        )
        app.add_middleware(LocalBrowserSecurityMiddleware)

        self.client = TestClient(
            app, base_url="http://127.0.0.1:8765"
        )
        self.addCleanup(self.client.close)

        token = create_session(self.db, password)
        self.client.cookies.set("jarvis_session", token)
        self.headers = {
            "Host": "127.0.0.1:8765",
            "Origin": "http://127.0.0.1:8765",
        }

    def test_real_status_route(self):
        r = self.client.get("/api/status", headers=self.headers)
        self.assertEqual(r.status_code, 200)

    def test_real_conversation_history_route(self):
        import app.main as main
        main.CONVERSATION_STORE.append_exchange("integration", "Hello", "Hi")
        r = self.client.get("/api/conversations/integration", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["messages"], [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi"},
        ])

    def test_real_conversation_delete_requires_local_mutation_header(self):
        import app.main as main
        main.CONVERSATION_STORE.append_exchange("integration", "Hello", "Hi")
        denied = self.client.delete("/api/conversations/integration", headers=self.headers)
        self.assertEqual(denied.status_code, 403)
        allowed = self.client.delete(
            "/api/conversations/integration",
            headers={**self.headers, "X-Jarvis-Request": "1"},
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()["deleted_messages"], 2)


    def test_real_tasks_route(self):
        r = self.client.get("/api/tasks", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]["id"], "t1")

    def test_real_approvals_route(self):
        r = self.client.get("/api/approvals", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]["payload"], {})

    def test_real_events_route(self):
        r = self.client.get("/api/events", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]["message"], "test event")

    def test_real_search_rejects_oversized_query(self):
        r = self.client.get(
            "/api/index/search", params={"q": "x" * 201},
            headers=self.headers,
        )
        self.assertEqual(r.status_code, 400)

    def test_real_plan_rejects_missing_message(self):
        r = self.client.post(
            "/api/plans", json={},
            headers={**self.headers, "X-Jarvis-Request": "1"},
        )
        self.assertEqual(r.status_code, 400)

    def test_real_dependency_route_delegates(self):
        from unittest.mock import patch
        import app.main as main
        with patch.object(main, "build_report", return_value={"test": True}) as mocked:
            r = self.client.get("/api/dependencies", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"test": True})
        mocked.assert_called_once()

    def test_real_intelligence_route_delegates(self):
        from unittest.mock import patch
        import app.main as main
        with patch.object(main, "intelligence_report", return_value={"available": True}):
            r = self.client.get("/api/intelligence", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"available": True})
