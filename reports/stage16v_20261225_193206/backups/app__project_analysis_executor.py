from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing


class ProjectAnalysisError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def execute_project_analysis(db_path, task_id, report_fn=None):
    if report_fn is None:
        from app.project_intelligence import intelligence_report
        report_fn = intelligence_report

    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN IMMEDIATE")
        task = con.execute(
            "SELECT * FROM tasks WHERE id=?", (task_id,)
        ).fetchone()

        if task is None:
            raise ProjectAnalysisError(404, "Task not found.")
        if task["status"] != "ready_for_execution":
            raise ProjectAnalysisError(409, "Task is not ready or was already executed.")

        from app.task_governance import validate_plan_detail, GovernanceError
        try:
            plan = validate_plan_detail(task["detail"])
        except GovernanceError as exc:
            raise ProjectAnalysisError(422, str(exc))

        if plan.get("category") != "project_analysis":
            raise ProjectAnalysisError(403, "Only project_analysis tasks are supported.")

        plan_hash = hashlib.sha256(task["detail"].encode("utf-8")).hexdigest()
        approvals = con.execute(
            "SELECT * FROM approvals WHERE action=?",
            ("project_analysis_execution_authorization",)
        ).fetchall()

        approval = None
        for item in approvals:
            try:
                payload = json.loads(item["payload"])
            except Exception:
                continue
            if payload.get("task_id") == task_id:
                approval = item
                break

        if approval is None or approval["status"] != "approved_for_read_only_execution":
            raise ProjectAnalysisError(403, "Explicit read-only analysis approval required.")

        payload = json.loads(approval["payload"])
        if (payload.get("plan_sha256") != plan_hash
                or payload.get("category") != "project_analysis"):
            raise ProjectAnalysisError(409, "Approval does not match the current plan.")


        from app.permission_engine import authorize_existing_approval
        authorize_existing_approval(
            con, "execute_project_analysis", "read", payload,
            approval["id"], "project_analysis_execution_authorization",
            "approved_for_read_only_execution",
            {"task_id": task_id, "plan_sha256": plan_hash,
             "category": "project_analysis"}
        )
        claim = con.execute(
            "UPDATE tasks SET status='executing',result=? "
            "WHERE id=? AND status='ready_for_execution'",
            ("Read-only project analysis claimed.", task_id)
        )
        if claim.rowcount != 1:
            raise ProjectAnalysisError(409, "Task already claimed.")

        consume = con.execute(
            "UPDATE approvals SET status='consumed',note=? "
            "WHERE id=? AND status='approved_for_read_only_execution'",
            ("Consumed by one read-only project analysis.", approval["id"])
        )
        if consume.rowcount != 1:
            raise ProjectAnalysisError(409, "Approval already consumed.")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    try:
        report = report_fn(db_path)
        encoded = json.dumps(report, ensure_ascii=False, default=str)
        if len(encoded.encode("utf-8")) > 30000:
            if isinstance(report, dict):
                summary = report.get("summary", {})
                dependencies = report.get("dependencies", {})
                graph = report.get("graph", {})
                cycles = report.get("cycles", {})
                report = {
                    "status": report.get("status", "ready"),
                    "version": report.get("version", 1),
                    "summary": summary if isinstance(summary, dict) else {},
                    "dependencies": {
                        key: dependencies.get(key)
                        for key in ("status", "active_file_count", "active_import_records",
                                    "confirmed_static_import_edges", "unresolved_import_count",
                                    "unresolved_record_count") if key in dependencies
                    } if isinstance(dependencies, dict) else {},
                    "graph": {
                        key: graph.get(key)
                        for key in ("status", "node_count", "edge_count", "confidence")
                        if key in graph
                    } if isinstance(graph, dict) else {},
                    "cycles": {
                        key: cycles.get(key)
                        for key in ("status", "cycle_count", "confidence")
                        if key in cycles
                    } if isinstance(cycles, dict) else {},
                    "limitations": report.get("limitations", [])[:5]
                        if isinstance(report.get("limitations"), list) else [],
                    "detail_omitted": True
                }
            else:
                report = {"status": "compact_report", "detail_omitted": True}
        response = {
            "task_id": task_id,
            "status": "completed",
            "category": "project_analysis",
            "report": report,
            "execution": {
                "performed": True,
                "files_modified": False,
                "commands_executed": False,
                "scope": "read_only_project_index_and_dependency_analysis"
            }
        }
        status = "completed"
    except Exception as exc:
        response = {
            "task_id": task_id,
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}"[:500],
            "execution": {
                "performed": True,
                "files_modified": False,
                "commands_executed": False
            }
        }
        status = "failed"

    stored = json.dumps(response, ensure_ascii=False, default=str)[:3900]
    with closing(sqlite3.connect(str(db_path), timeout=15)) as out:
        updated = out.execute(
            "UPDATE tasks SET status=?,result=? WHERE id=? AND status='executing'",
            (status, stored, task_id)
        )
        if updated.rowcount != 1:
            raise ProjectAnalysisError(409, "Task result could not be persisted.")
        out.commit()
    return response
