import tempfile
import time
import threading
import unittest
from pathlib import Path

from app.agent_orchestrator import AgentOrchestrator
from app.agent_scheduler import AgentScheduler, AgentSchedulerError, AgentSchedulerWorker
from app.agent_task_store import AgentTaskStore


class AgentSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AgentTaskStore(Path(self.tmp.name) / "agent.sqlite3")
        self.executed = []
        self.orchestrator = AgentOrchestrator(
            self.store,
            executor=lambda category, payload: (
                self.executed.append(payload["marker"])
                or {"status": "completed"}
            ),
        )
        self.scheduler = AgentScheduler(self.orchestrator)

    def tearDown(self):
        self.tmp.cleanup()

    def _submit(self, marker, *, approval=False):
        if approval:
            return self.store.create_task(
                "agent-a", "testing", {"marker": marker},
                awaiting_approval=True, approval_id=f"approval-{marker}",
            )
        return self.store.create_task(
            "agent-a", "project_search", {"marker": marker}
        )

    def test_empty_queue_returns_zero_counts(self):
        result = self.scheduler.run_once()
        self.assertEqual(result["considered"], 0)
        self.assertEqual(result["succeeded"], 0)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(result["tasks"], [])

    def test_queued_tasks_are_executed_through_orchestrator(self):
        task = self._submit("one")
        result = self.scheduler.run_once()
        self.assertEqual(result["succeeded"], 1)
        self.assertEqual(self.executed, ["one"])
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "succeeded")

    def test_approval_waiting_tasks_are_never_scheduled(self):
        task = self._submit("pending", approval=True)
        result = self.scheduler.run_once()
        self.assertEqual(result["considered"], 0)
        self.assertEqual(self.executed, [])
        self.assertEqual(
            self.store.get_task(task["task_id"])["status"], "awaiting_approval"
        )

    def test_oldest_queued_tasks_run_first_and_batch_is_bounded(self):
        first = self._submit("first")
        time.sleep(0.01)
        second = self._submit("second")
        time.sleep(0.01)
        third = self._submit("third")
        result = self.scheduler.run_once(batch_size=2)
        self.assertEqual(result["considered"], 2)
        self.assertEqual(result["succeeded"], 2)
        self.assertEqual(self.executed, ["first", "second"])
        self.assertEqual(self.store.get_task(third["task_id"])["status"], "queued")

    def test_oldest_task_is_not_hidden_by_more_than_500_newer_queued_tasks(self):
        oldest = self._submit("oldest")
        for index in range(500):
            self._submit(f"newer-{index}")
        result = self.scheduler.run_once(batch_size=1)
        self.assertEqual(result["considered"], 1)
        self.assertEqual(result["succeeded"], 1)
        self.assertEqual(self.executed, ["oldest"])
        self.assertEqual(self.store.get_task(oldest["task_id"])["status"], "succeeded")

    def test_returned_failed_status_is_counted_as_failure(self):
        task = self._submit("reported-failure")

        def report_failure(task_id):
            return self.store.transition(task_id, "queued", "running") and self.store.transition(
                task_id, "running", "failed", error="reported failure"
            )

        self.orchestrator.run_task = report_failure
        result = self.scheduler.run_once()

        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(result["tasks"][0]["status"], "failed")
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "failed")

    def test_execution_failure_is_reported_and_task_is_failed(self):
        failing = AgentOrchestrator(
            self.store,
            executor=lambda category, payload: (_ for _ in ()).throw(
                RuntimeError("controlled test failure")
            ),
        )
        scheduler = AgentScheduler(failing)
        task = self._submit("failure")
        result = scheduler.run_once()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["tasks"][0]["status"], "failed")
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "failed")

    def test_concurrent_scheduler_race_does_not_execute_task_twice(self):
        task = self._submit("race")
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def execute(category, payload):
            calls.append(payload["marker"])
            entered.set()
            release.wait(2)
            return {"status": "completed"}

        orchestrator = AgentOrchestrator(self.store, executor=execute)
        scheduler = AgentScheduler(orchestrator)
        worker = threading.Thread(target=scheduler.run_once)
        worker.start()
        self.assertTrue(entered.wait(2))
        second_result = scheduler.run_once()
        release.set()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(calls, ["race"])
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "succeeded")
        self.assertEqual(second_result["considered"], 0)
        self.assertEqual(second_result["skipped"], 0)

    def test_non_finite_and_invalid_timestamps_sort_deterministically(self):
        class UntrustedQueue:
            def list_tasks(self, *, status, limit):
                return [
                    {"task_id": "later", "status": "queued", "created_at": 20},
                    {"task_id": "nan", "status": "queued", "created_at": float("nan")},
                    {"task_id": "invalid", "status": "queued", "created_at": "invalid"},
                    {"task_id": "infinite", "status": "queued", "created_at": float("inf")},
                    {"task_id": "earlier", "status": "queued", "created_at": 10},
                ]

            def run_task(self, task_id):
                return {"status": "succeeded"}

            def get_task(self, task_id):
                return None

        result = AgentScheduler(UntrustedQueue()).run_once(batch_size=5)
        self.assertEqual(
            [item["task_id"] for item in result["tasks"]],
            ["infinite", "invalid", "nan", "earlier", "later"],
        )
        self.assertEqual(result["succeeded"], 5)

    def test_background_worker_processes_tasks_and_stops_cleanly(self):
        task = self._submit("background")
        worker = AgentSchedulerWorker(self.scheduler, poll_interval_seconds=0.01, batch_size=2)
        self.assertTrue(worker.start())
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if self.store.get_task(task["task_id"])["status"] == "succeeded":
                break
            time.sleep(0.01)
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "succeeded")
        self.assertFalse(worker.start())
        self.assertTrue(worker.stop(timeout_seconds=2))
        self.assertFalse(worker.is_running)

    def test_background_worker_rejects_invalid_shutdown_timeout(self):
        worker = AgentSchedulerWorker(self.scheduler)
        with self.assertRaises(AgentSchedulerError):
            worker.stop(timeout_seconds=0)
        with self.assertRaises(AgentSchedulerError):
            worker.stop(timeout_seconds=float("inf"))

    def test_invalid_batch_size_is_rejected(self):
        for value in (0, 501, True, 1.5, "5"):
            with self.subTest(value=value):
                with self.assertRaises(AgentSchedulerError):
                    self.scheduler.run_once(batch_size=value)

    def test_polling_stops_when_caller_sets_stop_event(self):
        class StopAfterOneWait:
            def __init__(self):
                self.stopped = False
            def is_set(self):
                return self.stopped
            def wait(self, timeout):
                self.stopped = True
                return True

        self._submit("poll")
        result = self.scheduler.run_forever(
            StopAfterOneWait(), poll_interval_seconds=0.01, batch_size=3
        )
        self.assertEqual(result, {
            "cycles": 1, "succeeded": 1, "failed": 0, "skipped": 0
        })

    def test_invalid_poll_interval_and_stop_event_are_rejected(self):
        for value in (0, -1, float("inf"), 3601, "bad"):
            with self.subTest(value=value):
                with self.assertRaises(AgentSchedulerError):
                    self.scheduler.run_forever(
                        threading.Event(), poll_interval_seconds=value
                    )
        with self.assertRaises(AgentSchedulerError):
            self.scheduler.run_forever(object())


if __name__ == "__main__":
    unittest.main()
