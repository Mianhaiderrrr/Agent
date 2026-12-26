from __future__ import annotations
import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

class TestingExecutionError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code

TEST_MODULES = (
    "tests.test_critical_protection",
    "tests.test_executor_registry",
    "tests.test_project_analysis_executor",
    "tests.test_project_intelligence",
    "tests.test_protected_change_recovery",
    "tests.test_protected_change_regression",
    "tests.test_protected_change_service",
    "tests.test_task_executor",
    "tests.test_task_governance",
    "tests.test_task_planner",
)
ACTION = "testing_execution_authorization"
APPROVED = "approved_for_test_execution"

def _root(db_path):
    root = Path(db_path).resolve().parent
    if not (root / "app").is_dir() or not (root / "tests").is_dir():
        raise TestingExecutionError(500, "Invalid project root.")
    return root

def execute_testing(db_path, task_id, runner=None):
    root = _root(db_path)
    for module in TEST_MODULES:
        path = (root / Path(*module.split(".")).with_suffix(".py")).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            raise TestingExecutionError(500, "Invalid test module path.")
        if not path.is_file():
            raise TestingExecutionError(500, f"Missing approved module: {module}")

    if runner is None:
        runner = subprocess.run

    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN IMMEDIATE")
        task = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if task is None:
            raise TestingExecutionError(404, "Task not found.")
        if task["status"] != "ready_for_execution":
            raise TestingExecutionError(409, "Task is not ready or already executed.")

        from app.task_governance import validate_plan_detail, GovernanceError
        try:
            plan = validate_plan_detail(task["detail"])
        except GovernanceError as exc:
            raise TestingExecutionError(422, str(exc))
        if plan.get("category") != "testing":
            raise TestingExecutionError(403, "Only testing tasks are permitted.")

        digest = hashlib.sha256(task["detail"].encode()).hexdigest()
        rows = con.execute("SELECT * FROM approvals WHERE action=?", (ACTION,)).fetchall()
        approval = None
        for item in rows:
            try:
                payload = json.loads(item["payload"])
            except Exception:
                continue
            if payload.get("task_id") == task_id:
                approval = item
                break

        if approval is None or approval["status"] != APPROVED:
            raise TestingExecutionError(403, "Explicit test approval required.")
        payload = json.loads(approval["payload"])
        if (payload.get("plan_sha256") != digest
                or payload.get("category") != "testing"
                or payload.get("scope") != "approved_unittest_allowlist"):
            raise TestingExecutionError(409, "Approval does not match plan.")


        from app.permission_engine import authorize_existing_approval
        authorize_existing_approval(
            con, "execute_testing", "local_write", payload,
            approval["id"], ACTION, APPROVED,
            {"task_id": task_id, "plan_sha256": digest,
             "category": "testing",
             "scope": "approved_unittest_allowlist"}
        )
        claimed = con.execute(
            "UPDATE tasks SET status='executing',result=? WHERE id=? AND status='ready_for_execution'",
            ("Approved tests claimed.", task_id))
        if claimed.rowcount != 1:
            raise TestingExecutionError(409, "Task already claimed.")
        consumed = con.execute(
            "UPDATE approvals SET status='consumed',note=? WHERE id=? AND status=?",
            ("Consumed by approved test execution.", approval["id"], APPROVED))
        if consumed.rowcount != 1:
            raise TestingExecutionError(409, "Approval already consumed.")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    command = [sys.executable, "-m", "unittest", *TEST_MODULES]
    try:
        result = runner(command, cwd=str(root), capture_output=True,
                        text=True, timeout=180, check=False)
        code = int(result.returncode)
        response = {
            "task_id": task_id,
            "status": "completed" if code == 0 else "failed",
            "category": "testing",
            "return_code": code,
            "timed_out": False,
            "modules": list(TEST_MODULES),
            "stdout": str(result.stdout or "")[-2000:],
            "stderr": str(result.stderr or "")[-2000:],
            "execution": {"performed": True, "files_modified": False,
                          "commands_executed": True,
                          "scope": "fixed_approved_unittest_allowlist"}
        }
    except subprocess.TimeoutExpired as exc:
        response = {
            "task_id": task_id, "status": "failed", "category": "testing",
            "return_code": None, "timed_out": True,
            "modules": list(TEST_MODULES),
            "stdout": str(exc.stdout or "")[-1500:],
            "stderr": str(exc.stderr or "")[-1500:],
            "execution": {"performed": True, "files_modified": False,
                          "commands_executed": True,
                          "scope": "fixed_approved_unittest_allowlist"}
        }
    except Exception as exc:
        response = {
            "task_id": task_id, "status": "failed", "category": "testing",
            "error": f"{type(exc).__name__}: {exc}"[:500],
            "execution": {"performed": True, "files_modified": False,
                          "commands_executed": True,
                          "scope": "fixed_approved_unittest_allowlist"}
        }

    stored = json.dumps(response, ensure_ascii=False, default=str)[:3900]
    with closing(sqlite3.connect(str(db_path), timeout=15)) as out:
        updated = out.execute(
            "UPDATE tasks SET status=?,result=? WHERE id=? AND status='executing'",
            (response["status"], stored, task_id))
        if updated.rowcount != 1:
            raise TestingExecutionError(409, "Test result persistence failed.")
        out.commit()
    return response
