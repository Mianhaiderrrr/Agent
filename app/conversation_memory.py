from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
import threading
from pathlib import Path
from typing import Any


class ConversationMemoryError(ValueError):
    pass


class ConversationStore:
    """Bounded, local SQLite conversation history for the single-owner desktop app."""

    MAX_MESSAGES = 12
    MAX_MESSAGE_CHARS = 12000
    ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        self._lock = threading.RLock()
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_conversation_messages
                ON conversation_messages(conversation_id, id)
            """)

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.database_path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=10000")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @classmethod
    def validate_id(cls, conversation_id: str) -> str:
        if not isinstance(conversation_id, str) or not cls.ID_PATTERN.fullmatch(conversation_id):
            raise ConversationMemoryError("Invalid conversation identifier.")
        return conversation_id

    def history(self, conversation_id: str, limit: int = MAX_MESSAGES) -> list[dict[str, str]]:
        cid = self.validate_id(conversation_id)
        if not isinstance(limit, int) or limit < 1 or limit > self.MAX_MESSAGES:
            raise ConversationMemoryError("Invalid conversation history limit.")
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT role, content FROM conversation_messages "
                "WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
                (cid, limit),
            ).fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]

    def append_exchange(self, conversation_id: str, user_message: str, assistant_message: str) -> None:
        cid = self.validate_id(conversation_id)
        if not isinstance(user_message, str) or not isinstance(assistant_message, str):
            raise ConversationMemoryError("Conversation messages must be text.")
        user_message = user_message.strip()
        assistant_message = assistant_message.strip()
        if not user_message or not assistant_message:
            raise ConversationMemoryError("Conversation messages cannot be empty.")
        if len(user_message) > self.MAX_MESSAGE_CHARS or len(assistant_message) > self.MAX_MESSAGE_CHARS:
            raise ConversationMemoryError("Conversation message exceeds the storage limit.")
        with self._lock, self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.executemany(
                "INSERT INTO conversation_messages(conversation_id, role, content) VALUES(?,?,?)",
                [(cid, "user", user_message), (cid, "assistant", assistant_message)],
            )
            con.execute("""
                DELETE FROM conversation_messages
                WHERE conversation_id=? AND id NOT IN (
                    SELECT id FROM conversation_messages
                    WHERE conversation_id=? ORDER BY id DESC LIMIT ?
                )
            """, (cid, cid, self.MAX_MESSAGES))
            con.commit()

    def clear(self, conversation_id: str) -> int:
        cid = self.validate_id(conversation_id)
        with self._lock, self._connect() as con:
            cursor = con.execute(
                "DELETE FROM conversation_messages WHERE conversation_id=?", (cid,)
            )
            return cursor.rowcount
