from __future__ import annotations
import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager

RISK_LEVELS = {
    "read": 0, "local_write": 1, "protected_write": 2,
    "external": 3, "system": 4,
}
POLICIES = {
    "read": {"approval": False, "allowed": True},
    "local_write": {"approval": True, "allowed": True},
    "protected_write": {"approval": True, "allowed": True},
    "external": {"approval": True, "allowed": False},
    "system": {"approval": True, "allowed": False},
}

class PermissionDenied(RuntimeError):
    pass

class ApprovalRequired(PermissionDenied):
    pass

@contextmanager
def _connect(db_path):
    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init_permission_db(db_path):
    with _connect(db_path) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS permission_audit (
                id TEXT PRIMARY KEY, action TEXT NOT NULL,
                category TEXT NOT NULL, risk_level INTEGER NOT NULL,
                decision TEXT NOT NULL, approval_id TEXT,
                details_hash TEXT NOT NULL, created_at REAL NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS permission_approvals (
                id TEXT PRIMARY KEY, action TEXT NOT NULL,
                category TEXT NOT NULL, details_hash TEXT NOT NULL,
                created_at REAL NOT NULL, expires_at REAL NOT NULL,
                consumed INTEGER NOT NULL DEFAULT 0
            )
        """)
        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_permission_audit_created
            ON permission_audit(created_at)
        """)

def _details_hash(details):
    if not isinstance(details, dict):
        raise ValueError("Action details must be an object.")
    try:
        encoded = json.dumps(
            details, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("Action details must contain JSON values.") from exc
    return hashlib.sha256(encoded).hexdigest()

def classify_action(category):
    if category not in POLICIES:
        raise PermissionDenied("Unknown action category.")
    return {
        "category": category,
        "risk": RISK_LEVELS[category],
        "approval_required": POLICIES[category]["approval"],
        "allowed": POLICIES[category]["allowed"],
    }

def _audit(con, action, category, policy, decision, approval_id, digest, now):
    con.execute("""
        INSERT INTO permission_audit
        (id, action, category, risk_level, decision,
         approval_id, details_hash, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        str(uuid.uuid4()), action, category, policy["risk"],
        decision, approval_id, digest, now
    ))

def issue_approval(db_path, action, category, details, ttl=300):
    policy = classify_action(category)
    if not policy["allowed"]:
        raise PermissionDenied("This action category is disabled.")
    if not policy["approval_required"]:
        raise PermissionDenied("Approval is unnecessary.")
    if not isinstance(action, str) or not action.strip():
        raise ValueError("Action is required.")
    if not isinstance(ttl, (int, float)) or not 1 <= ttl <= 900:
        raise ValueError("Approval lifetime must be 1–900 seconds.")

    digest = _details_hash(details)
    now = time.time()
    approval_id = str(uuid.uuid4())
    expires = now + ttl

    with _connect(db_path) as con:
        con.execute("""
            INSERT INTO permission_approvals
            (id, action, category, details_hash, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (approval_id, action, category, digest, now, expires))

    return {
        "approval_id": approval_id, "action": action,
        "category": category, "expires_at": expires,
        "details_hash": digest,
    }

def authorize_action(db_path, action, category, details, approval_id=None):
    policy = classify_action(category)
    digest = _details_hash(details)
    now = time.time()
    decision = "denied"

    # A write lock serializes approval consumption across concurrent callers.
    with _connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")

        if not policy["allowed"]:
            decision = "denied"
        elif policy["approval_required"] and not approval_id:
            decision = "approval_required"
        elif policy["approval_required"]:
            row = con.execute("""
                SELECT * FROM permission_approvals WHERE id = ?
            """, (approval_id,)).fetchone()

            if (
                row is not None
                and not row["consumed"]
                and row["expires_at"] > now
                and row["action"] == action
                and row["category"] == category
                and row["details_hash"] == digest
            ):
                changed = con.execute("""
                    UPDATE permission_approvals
                    SET consumed = 1
                    WHERE id = ? AND consumed = 0 AND expires_at > ?
                """, (approval_id, now)).rowcount
                decision = "approved" if changed == 1 else "denied"
        else:
            decision = "approved"

        _audit(
            con, action, category, policy, decision,
            approval_id, digest, now
        )

    if decision == "approval_required":
        raise ApprovalRequired("Explicit approval is required.")
    if decision != "approved":
        raise PermissionDenied("Action authorization denied.")

    return {
        "authorized": True, "action": action,
        "category": category, "decision": decision,
    }


def authorize_existing_approval(
    con, action, category, details, approval_id,
    expected_action, expected_status, expected_payload,
    related_approval=None
):
    """Validate existing execution consent and audit inside its transaction."""
    if not isinstance(action, str) or not action.strip():
        raise PermissionDenied("Invalid permission action.")
    if not isinstance(approval_id, str) or not approval_id:
        raise ApprovalRequired("Existing approval reference is required.")
    if not isinstance(expected_action, str) or not expected_action:
        raise PermissionDenied("Invalid expected approval action.")
    if not isinstance(expected_status, str) or not expected_status:
        raise PermissionDenied("Invalid expected approval status.")
    if not isinstance(expected_payload, dict):
        raise PermissionDenied("Expected approval payload must be an object.")

    policy = classify_action(category)
    digest = _details_hash(details)
    now = time.time()

    def validate(reference, action_name, status_name, fields):
        row = con.execute(
            "SELECT id, action, status, payload FROM approvals WHERE id=?",
            (reference,)
        ).fetchone()
        if row is None or row["action"] != action_name:
            return False
        if row["status"] != status_name:
            return False
        try:
            payload = json.loads(row["payload"])
        except Exception:
            return False
        if not isinstance(payload, dict):
            return False
        return all(payload.get(key) == value for key, value in fields.items())

    valid = policy["allowed"] and validate(
        approval_id, expected_action, expected_status, expected_payload
    )

    if related_approval is not None:
        if not isinstance(related_approval, dict):
            valid = False
        else:
            valid = valid and validate(
                related_approval.get("id"),
                related_approval.get("action"),
                related_approval.get("status"),
                related_approval.get("payload")
            )

    decision = "approved" if valid else "denied"
    _audit(con, action, category, policy, decision, approval_id, digest, now)

    if not valid:
        raise PermissionDenied("Existing execution approval validation failed.")

    return {
        "authorized": True,
        "action": action,
        "category": category,
        "decision": decision,
    }


def audit_history(db_path, limit=100):
    limit = max(1, min(int(limit), 500))
    with _connect(db_path) as con:
        rows = con.execute("""
            SELECT id, action, category, risk_level, decision,
                   approval_id, details_hash, created_at
            FROM permission_audit
            ORDER BY created_at DESC LIMIT ?
        """, (limit,)).fetchall()
    return [dict(row) for row in rows]