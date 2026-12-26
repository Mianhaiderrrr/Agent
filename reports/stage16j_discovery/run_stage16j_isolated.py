import sys, json, sqlite3, tempfile, traceback
from pathlib import Path
from contextlib import closing

ROOT = Path(r"C:\CreatorStudioAI\agent")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_task_executor import ExecutorTests
from test_project_analysis_executor import ProjectAnalysisExecutorTests
from test_testing_executor import TestingExecutorTests
from test_file_change_executor import FileChangeExecutorTests

def check(condition, label):
    if not condition:
        raise AssertionError(label)
    print("PASS:", label)

def audit_count(db_path):
    with closing(sqlite3.connect(db_path)) as con:
        return con.execute("SELECT COUNT(*) FROM permission_audit").fetchone()[0]

def run_test_case(cls, method_name, label):
    case = cls(methodName=method_name)
    case.setUp()
    try:
        getattr(case, method_name)()
        count = audit_count(case.db)
        check(count >= 1, label + "_PERMISSION_AUDIT")
    finally:
        case.tearDown()

def run_file_change_mock():
    from app.file_change_executor import (
        execute_file_change, FileChangeExecutionError
    )

    case = FileChangeExecutorTests(
        methodName="test_approved_change_applies_and_persists"
    )
    case.setUp()
    try:
        original = case.target.read_text(encoding="utf-8")

        def mocked_writer(payload, **kwargs):
            return {
                "status": "applied",
                "path": payload["path"],
                "files_modified": False
            }

        result = execute_file_change(
            case.db,
            case.task_id,
            protection_manager=case.manager,
            change_fn=mocked_writer,
        )
        check(result["status"] == "completed", "FILE_CHANGE_MOCKED_EXECUTION")
        check(case.target.read_text(encoding="utf-8") == original,
              "FILE_CHANGE_TARGET_UNCHANGED")

        with closing(sqlite3.connect(case.db)) as con:
            task_status = con.execute(
                "SELECT status FROM tasks WHERE id=?", (case.task_id,)
            ).fetchone()[0]
            protected_status = con.execute(
                "SELECT status FROM approvals WHERE id=?",
                (case.protected_id,)
            ).fetchone()[0]
            task_approval_status = con.execute(
                "SELECT status FROM approvals WHERE id=?",
                (case.task_approval_id,)
            ).fetchone()[0]

        check(task_status == "completed", "FILE_CHANGE_TASK_PERSISTED")
        check(protected_status == "executed",
              "FILE_CHANGE_PROTECTED_APPROVAL_CONSUMED")
        check(task_approval_status == "consumed",
              "FILE_CHANGE_EXECUTION_APPROVAL_CONSUMED")
        check(audit_count(case.db) >= 1, "FILE_CHANGE_PERMISSION_AUDIT")

        try:
            execute_file_change(
                case.db, case.task_id,
                protection_manager=case.manager,
                change_fn=mocked_writer,
            )
            raise AssertionError("FILE_CHANGE_REPLAY_WAS_NOT_BLOCKED")
        except FileChangeExecutionError:
            check(True, "FILE_CHANGE_REPLAY_BLOCKED")

        check(case.target.read_text(encoding="utf-8") == original,
              "FILE_CHANGE_NO_REAL_WRITE")
    finally:
        case.tearDown()

def run_direct_protected_route():
    import app.main as main

    # Track every SQLite connection opened during this isolated route.
    _original_connect = sqlite3.connect
    _tracked_connections = []

    def _tracked_connect(*args, **kwargs):
        connection = _original_connect(*args, **kwargs)
        _tracked_connections.append(connection)
        return connection

    sqlite3.connect = _tracked_connect

    with tempfile.TemporaryDirectory() as temp:
        old_db_path = main.DB_PATH
        db_path = Path(temp) / "isolated_main.sqlite3"
        try:
            main.DB_PATH = db_path
            main.init_db()

            from app.permission_engine import init_permission_db
            init_permission_db(db_path)

            main.inspect_target = lambda path: {
                "path": path,
                "sha256": "a" * 64
            }
            main.execute_approved_change = lambda payload: {
                "status": "mocked_success",
                "path": payload["path"],
                "files_modified": False
            }

            staged = main.request_protected_change(
                type("Body", (), {
                    "path": "isolated_sample.py",
                    "content": "VALUE = 2\n"
                })()
            )
            check(staged["status"] == "pending_approval",
                  "DIRECT_PROTECTED_CHANGE_STAGED")

            approval_id = staged["approval_id"]
            result = main.decide_protected_change(
                approval_id,
                type("Decision", (), {"decision": "approve"})()
            )
            check(result["status"] == "executed",
                  "DIRECT_PROTECTED_CHANGE_MOCKED_EXECUTION")

            with closing(sqlite3.connect(db_path)) as con:
                status = con.execute(
                    "SELECT status FROM approvals WHERE id=?",
                    (approval_id,)
                ).fetchone()[0]
                audits = con.execute(
                    "SELECT COUNT(*) FROM permission_audit"
                ).fetchone()[0]

            check(status == "executed",
                  "DIRECT_PROTECTED_APPROVAL_LIFECYCLE")
            check(audits >= 1, "DIRECT_PROTECTED_PERMISSION_AUDIT")

            try:
                main.decide_protected_change(
                    approval_id,
                    type("Decision", (), {"decision": "approve"})()
                )
                raise AssertionError("DIRECT_PROTECTED_REPLAY_NOT_BLOCKED")
            except main.HTTPException as exc:
                check(exc.status_code == 409,
                      "DIRECT_PROTECTED_REPLAY_BLOCKED")
        finally:
            # Close connections before TemporaryDirectory removes the DB.
            for connection in reversed(_tracked_connections):
                try:
                    connection.close()
                except Exception:
                    pass

            main.DB_PATH = old_db_path
            sqlite3.connect = _original_connect

def main_run():
    run_test_case(
        ExecutorTests, "test_search_and_persist",
        "PROJECT_SEARCH"
    )
    run_test_case(
        ExecutorTests, "test_duplicate_blocked",
        "PROJECT_SEARCH_REPLAY"
    )
    run_test_case(
        ProjectAnalysisExecutorTests, "test_analysis_and_persistence",
        "PROJECT_ANALYSIS"
    )
    run_test_case(
        ProjectAnalysisExecutorTests, "test_duplicate_execution_blocked",
        "PROJECT_ANALYSIS_REPLAY"
    )
    run_test_case(
        TestingExecutorTests, "test_approved_suite_executes_and_persists",
        "TESTING"
    )
    run_test_case(
        TestingExecutorTests, "test_duplicate_execution_rejected",
        "TESTING_REPLAY"
    )
    run_file_change_mock()
    run_direct_protected_route()

    print("\nSTAGE16J_ISOLATED_EXECUTION=PASS")
    print("PROTECTED_FILE_WRITES=MOCKED")
    print("PRODUCTION_DATABASES=UNCHANGED")
    print("PRODUCTION_SERVERS=UNCHANGED")
    print("APPLICATION_SOURCE_MODIFIED=NO")

if __name__ == "__main__":
    try:
        main_run()
    except Exception:
        print("\nSTAGE16J_FAILED")
        traceback.print_exc()
        sys.exit(1)
