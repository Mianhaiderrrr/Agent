import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agent_api import create_agent_router
from app.agent_approval_bridge import AgentApprovalBridge
from app.agent_orchestrator import AgentOrchestrator
from app.agent_task_store import AgentTaskStore
from app.agent_events import AgentEventStore
from app.legacy_executor_adapter import LegacyExecutorAdapter
from app.agent_scheduler import AgentScheduler
import app.main as main


EXPECTED = {
    ("POST", "/api/agent/tasks"),
    ("GET", "/api/agent/tasks"),
    ("GET", "/api/agent/tasks/{task_id}"),
    ("POST", "/api/agent/tasks/{task_id}/approve"),
    ("POST", "/api/agent/tasks/{task_id}/reject"),
    ("POST", "/api/agent/tasks/{task_id}/run"),
}


class AgentRuntimeStartupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = main.AGENT_TASK_DB_PATH
        self.old_event_db = main.AGENT_EVENT_DB_PATH
        self.old_management = main.AGENT_MANAGEMENT_ROUTER_REGISTERED
        self.old_runtime = main.AGENT_RUNTIME_ROUTER_REGISTERED
        self.old_routes = list(main.app.router.routes)
        self.old_state = {
            key: getattr(main.app.state, key, None)
            for key in (
                "agent_store", "agent_orchestrator",
                "agent_approval_bridge", "agent_executor_adapter",
                "agent_event_store", "agent_scheduler", "agent_scheduler_worker",
            )
        }
        self.old_present = {
            key: hasattr(main.app.state, key)
            for key in self.old_state
        }

    def tearDown(self):
        worker = getattr(main.app.state, "agent_scheduler_worker", None)
        if worker is not None:
            worker.stop(timeout_seconds=5.0)
        main.AGENT_TASK_DB_PATH = self.old_db
        main.AGENT_EVENT_DB_PATH = self.old_event_db
        main.AGENT_MANAGEMENT_ROUTER_REGISTERED = self.old_management
        main.AGENT_RUNTIME_ROUTER_REGISTERED = self.old_runtime
        main.app.router.routes[:] = self.old_routes

        for key, value in self.old_state.items():
            if self.old_present[key]:
                setattr(main.app.state, key, value)
            elif hasattr(main.app.state, key):
                delattr(main.app.state, key)

        self.tmp.cleanup()

    def start(self):
        main.AGENT_TASK_DB_PATH = Path(self.tmp.name) / "agent_tasks.sqlite3"
        main.AGENT_EVENT_DB_PATH = Path(self.tmp.name) / "agent_events.sqlite3"
        main.AGENT_MANAGEMENT_ROUTER_REGISTERED = False
        main.AGENT_RUNTIME_ROUTER_REGISTERED = False

        with (
            patch.object(main, "init_db"),
            patch.object(main, "init_auth"),
            patch.object(main, "init_permission_db"),
            patch.object(main, "init_index_db"),
            patch.object(main, "event"),
        ):
            main.startup()

    def test_startup_constructs_real_runtime_chain(self):
        self.start()
        store = main.app.state.agent_store
        orchestrator = main.app.state.agent_orchestrator
        bridge = main.app.state.agent_approval_bridge
        adapter = main.app.state.agent_executor_adapter
        events = main.app.state.agent_event_store
        scheduler = main.app.state.agent_scheduler

        self.assertIsInstance(store, AgentTaskStore)
        self.assertIsInstance(events, AgentEventStore)
        self.assertIsInstance(orchestrator, AgentOrchestrator)
        self.assertIsInstance(bridge, AgentApprovalBridge)
        self.assertIsInstance(adapter, LegacyExecutorAdapter)
        self.assertIsInstance(scheduler, AgentScheduler)
        self.assertIs(scheduler.orchestrator, orchestrator)
        self.assertIs(orchestrator.store, store)
        self.assertIs(orchestrator.executor, adapter)
        self.assertIs(orchestrator.event_store, events)
        self.assertIs(orchestrator.approval_validator.__self__, bridge)
        self.assertIs(orchestrator.approval_rejector.__self__, bridge)

    def test_agent_router_exposes_expected_routes(self):
        self.start()
        router = create_agent_router(
            main.app.state.agent_orchestrator,
            actor_resolver=lambda request: "test-agent",
            approver_resolver=lambda request: "test-owner",
        )
        actual = {
            (method, route.path)
            for route in router.routes
            for method in (route.methods or set())
            if method in {"GET", "POST"}
        }
        self.assertEqual(actual, EXPECTED)

    def test_startup_registers_runtime_once(self):
        self.start()
        first_count = len(main.app.router.routes)
        self.assertTrue(main.AGENT_RUNTIME_ROUTER_REGISTERED)
        self.assertIsInstance(main.app.state.agent_orchestrator, AgentOrchestrator)

        main.startup()
        self.assertEqual(len(main.app.router.routes), first_count)


if __name__ == "__main__":
    unittest.main()
