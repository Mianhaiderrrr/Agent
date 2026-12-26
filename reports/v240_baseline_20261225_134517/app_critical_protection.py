"""Local-first protected file modification service."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Callable


CRITICAL_PATHS = {
    "app/main.py",
    "app/dependency_intelligence.py",
    "app/dependency_graph.py",
    "app/project_index.py",
    "app/asr_worker.py",
    "tests/safety_checks.py",
}


class ProtectionError(RuntimeError):
    pass


class ProtectionManager:
    def __init__(self, root=None, critical_paths=None):
        self.root = Path(root or Path(__file__).resolve().parents[1]).resolve()
        self.backup_root = self.root / "reports" / "critical_protection_backups"
        self.audit_path = self.root / "reports" / "critical_protection_audit.jsonl"
        self.critical_paths = set(
            critical_paths if critical_paths is not None else CRITICAL_PATHS
        )

    def _resolve(self, relative_path):
        candidate = Path(relative_path)
        if candidate.is_absolute():
            raise ProtectionError("Absolute paths are not accepted.")

        target = (self.root / candidate).resolve()
        if not target.is_relative_to(self.root):
            raise ProtectionError("Path escapes the protected project root.")

        return target, target.relative_to(self.root).as_posix()

    @staticmethod
    def _hash(data):
        return hashlib.sha256(data).hexdigest()

    def _record(self, event):
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, sort_keys=True) + "\n")

    def _backup(self, target, relative):
        original = target.read_bytes()
        backup = self.backup_root / str(time.time_ns()) / relative
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup)

        if self._hash(backup.read_bytes()) != self._hash(original):
            raise ProtectionError("Backup checksum verification failed.")

        return backup, self._hash(original)

    @staticmethod
    def _atomic_bytes(target, data):
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            prefix=".jarvis_protected_", dir=str(target.parent)
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _restore(self, target, backup, existed):
        if existed:
            self._atomic_bytes(target, backup.read_bytes())
        elif target.exists():
            target.unlink()

    def write_text(
        self,
        relative_path,
        content,
        *,
        approved=False,
        validator: Callable[[Path], bool] | None = None,
    ):
        target, relative = self._resolve(relative_path)

        if relative in self.critical_paths and not approved:
            raise ProtectionError(
                f"Critical module requires explicit approval: {relative}"
            )

        if not isinstance(content, str):
            raise ProtectionError("Content must be text.")

        existed = target.is_file()
        backup = None
        original_hash = None
        changed = False

        try:
            if existed:
                backup, original_hash = self._backup(target, relative)

            self._atomic_bytes(target, content.encode("utf-8"))
            changed = True

            if validator is not None and validator(target) is not True:
                raise ProtectionError("Post-write validation failed.")

            result = {
                "status": "success",
                "path": relative,
                "backup": str(backup.relative_to(self.root)) if backup else None,
                "original_sha256": original_hash,
                "new_sha256": self._hash(target.read_bytes()),
            }

            self._record({
                "event": "write_success",
                "timestamp_ns": time.time_ns(),
                **result,
            })
            return result

        except Exception as exc:
            if changed:
                self._restore(target, backup, existed)

            self._record({
                "event": "write_rollback" if changed else "write_rejected",
                "timestamp_ns": time.time_ns(),
                "path": relative,
                "reason": str(exc),
            })
            raise

    def rollback(self, relative_path, backup_path, *, approved=False):
        target, relative = self._resolve(relative_path)
        backup = Path(backup_path).resolve()

        if not backup.is_relative_to(self.backup_root.resolve()):
            raise ProtectionError("Backup is outside the managed backup directory.")
        if not backup.is_file():
            raise ProtectionError("Backup file does not exist.")
        if relative in self.critical_paths and not approved:
            raise ProtectionError("Critical module rollback requires approval.")

        self._atomic_bytes(target, backup.read_bytes())
        self._record({
            "event": "manual_rollback",
            "timestamp_ns": time.time_ns(),
            "path": relative,
            "backup": str(backup.relative_to(self.root)),
            "restored_sha256": self._hash(target.read_bytes()),
        })
        return {"status": "success", "path": relative}


manager = ProtectionManager()