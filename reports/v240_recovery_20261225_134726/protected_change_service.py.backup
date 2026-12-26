from __future__ import annotations

import hashlib
from pathlib import Path

from app.critical_protection import manager


MAX_CONTENT_BYTES = 300 * 1024


class ProtectedChangeError(Exception):
    pass


def _target(relative_path: str, protection_manager=manager) -> tuple[Path, str]:
    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ProtectedChangeError("A relative file path is required.")

    candidate = Path(relative_path)
    if candidate.is_absolute():
        raise ProtectedChangeError("Absolute paths are not allowed.")

    root = Path(protection_manager.root).resolve()
    target = (root / candidate).resolve(strict=True)

    try:
        target.relative_to(root)
    except ValueError:
        raise ProtectedChangeError("Target is outside the Jarvis directory.")

    if not target.is_file():
        raise ProtectedChangeError("Target must be an existing file.")

    if target.suffix.lower() != ".py":
        raise ProtectedChangeError("Only existing Python files are allowed in this phase.")

    return target, target.relative_to(root).as_posix()


def inspect_target(relative_path: str, protection_manager=manager) -> dict:
    target, relative = _target(relative_path, protection_manager)
    raw = target.read_bytes()
    return {
        "path": relative,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
    }


def execute_approved_change(payload: dict, protection_manager=manager) -> dict:
    if not isinstance(payload, dict):
        raise ProtectedChangeError("Invalid staged change.")

    relative_path = payload.get("path")
    content = payload.get("content")
    expected_hash = payload.get("original_sha256")

    if not isinstance(content, str):
        raise ProtectedChangeError("Staged content must be text.")

    encoded = content.encode("utf-8")
    if len(encoded) > MAX_CONTENT_BYTES:
        raise ProtectedChangeError("Staged content exceeds the 300 KB limit.")

    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise ProtectedChangeError("Original file hash is missing or invalid.")

    target, relative = _target(relative_path, protection_manager)

    current_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    if current_hash.lower() != expected_hash.lower():
        raise ProtectedChangeError("File changed after approval was requested. Create a new request.")

    # Compile staged Python before touching the target.
    try:
        compile(content, str(target), "exec")
    except SyntaxError as exc:
        raise ProtectedChangeError(f"Python syntax validation failed: {exc}")

    result = protection_manager.write_text(
        relative,
        content,
        approved=True,
    )

    # Verify the saved bytes and compile the actual on-disk file.
    try:
        saved = target.read_bytes()
        saved_text = saved.decode("utf-8")
        compile(saved_text, str(target), "exec")
    except Exception as exc:
        backup = result.get("backup")
        if backup:
            protection_manager.rollback(relative, backup, approved=True)
        raise ProtectedChangeError(f"Post-write validation failed; rollback attempted: {exc}")

    return {
        "status": "applied",
        "path": relative,
        "backup": result.get("backup"),
        "original_sha256": current_hash,
        "new_sha256": hashlib.sha256(saved).hexdigest(),
        "bytes": len(saved),
    }
