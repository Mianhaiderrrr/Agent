from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class AgentEventError(ValueError):
    pass


class AgentEventStore:
    MAX_EVENT_BYTES = 16384
    MAX_METADATA_BYTES = 8192
    MAX_LIST_LIMIT = 500

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.database_path, timeout=10, isolation_level=None)
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA busy_timeout=10000")
            con.execute("PRAGMA foreign_keys=ON")
            yield con
        finally:
            con.close()

    def _initialize(self):
        with self._connect() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS agent_events (
                    event_id TEXT PRIMARY KEY,
                    task_id TEXT,
                    agent_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                )
            """)
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_agent_events_task
                ON agent_events(task_id, created_at)
            """)
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_agent_events_agent
                ON agent_events(agent_id, created_at)
            """)

    @staticmethod
    def _required(value: str, field: str, maximum: int) -> str:
        if not isinstance(value, str):
            raise AgentEventError(f"{field} must be text.")
        value = value.strip()
        if not value or len(value.encode("utf-8")) > maximum:
            raise AgentEventError(f"{field} is empty or too large.")
        return value

    @staticmethod
    def _json(value: dict[str, Any]) -> str:
        if not isinstance(value, dict):
            raise AgentEventError("Metadata must be a dictionary.")
        try:
            encoded = json.dumps(
                value, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False
            )
        except (TypeError, ValueError) as exc:
            raise AgentEventError("Metadata must contain JSON-safe values.") from exc
        if len(encoded.encode("utf-8")) > AgentEventStore.MAX_METADATA_BYTES:
            raise AgentEventError("Metadata exceeds the size limit.")
        return encoded

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["metadata"] = json.loads(item.pop("metadata_json"))
        return item

    def append(
        self, agent_id: str, event_type: str, message: str, *,
        task_id: str | None = None, level: str = "info",
        metadata: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        agent_id = self._required(agent_id, "agent_id", 256)
        event_type = self._required(event_type, "event_type", 128)
        message = self._required(message, "message", self.MAX_EVENT_BYTES)
        level = self._required(level, "level", 32).lower()

        if level not in {"debug", "info", "warning", "error", "critical"}:
            raise AgentEventError("Invalid event level.")
        if task_id is not None:
            task_id = self._required(task_id, "task_id", 256)

        metadata_json = self._json(metadata or {})
        event_id = str(uuid.uuid4())

        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                con.execute("""
                    INSERT INTO agent_events (
                        event_id, task_id, agent_id, event_type,
                        level, message, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    event_id, task_id, agent_id, event_type,
                    level, message, metadata_json
                ))
                row = con.execute(
                    "SELECT * FROM agent_events WHERE event_id=?",
                    (event_id,)
                ).fetchone()
                result = self._decode(row)
                con.commit()
                return result
            except Exception:
                con.rollback()
                raise

    def list_events(
        self, *, task_id: str | None = None,
        agent_id: str | None = None, level: str | None = None,
        limit: int = 100
    ) -> list[dict[str, Any]]:
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise AgentEventError("Limit must be an integer.")
        if not 1 <= limit <= self.MAX_LIST_LIMIT:
            raise AgentEventError("Limit is outside the allowed range.")

        clauses = []
        values: list[Any] = []
        for column, value in (
            ("task_id", task_id), ("agent_id", agent_id), ("level", level)
        ):
            if value is not None:
                maximum = 32 if column == "level" else 256
                value = self._required(value, column, maximum)
                clauses.append(f"{column}=?")
                values.append(value.lower() if column == "level" else value)

        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        values.append(limit)

        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM agent_events" + where +
                " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                values
            ).fetchall()
            return [self._decode(row) for row in rows]
