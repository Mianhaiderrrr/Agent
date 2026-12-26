import tempfile
import unittest
from pathlib import Path
from app.agent_events import AgentEventError, AgentEventStore


class AgentEventTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = AgentEventStore(Path(self.temp.name) / "events.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_append_and_read(self):
        event = self.store.append("agent-a", "task.started", "Task started",
            task_id="task-1", metadata={"source": "orchestrator"})
        self.assertEqual(event["metadata"]["source"], "orchestrator")

    def test_task_filter(self):
        self.store.append("a", "started", "one", task_id="one")
        self.store.append("a", "started", "two", task_id="two")
        self.assertEqual(len(self.store.list_events(task_id="two")), 1)

    def test_agent_filter(self):
        self.store.append("a", "started", "one")
        self.store.append("b", "started", "two")
        self.assertEqual(len(self.store.list_events(agent_id="a")), 1)

    def test_level_filter(self):
        self.store.append("a", "started", "one", level="info")
        self.store.append("a", "failed", "two", level="error")
        self.assertEqual(self.store.list_events(level="error")[0]["message"], "two")

    def test_invalid_level_rejected(self):
        with self.assertRaises(AgentEventError):
            self.store.append("a", "x", "y", level="danger")

    def test_non_json_metadata_rejected(self):
        with self.assertRaises(AgentEventError):
            self.store.append("a", "x", "y", metadata={"bad": object()})

    def test_oversized_message_rejected(self):
        with self.assertRaises(AgentEventError):
            self.store.append("a", "x", "z" * 17000)

    def test_invalid_limit_rejected(self):
        with self.assertRaises(AgentEventError):
            self.store.list_events(limit=10000)

    def test_empty_agent_rejected(self):
        with self.assertRaises(AgentEventError):
            self.store.append("", "x", "y")


if __name__ == "__main__":
    unittest.main()
