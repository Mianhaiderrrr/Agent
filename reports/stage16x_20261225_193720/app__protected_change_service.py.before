from __future__ import annotations

import hashlib
import subprocess
import sys
import threading
import time
from pathlib import Path

from app.critical_protection import manager


MAX_CONTENT_BYTES = 300 * 1024

_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}



_REGRESSION_TEST_MODULES = (
    "tests.test_critical_protection",
    "tests.test_protected_change_recovery",
    "tests.test_protected_change_service",
)

_REGRESSION_POLICIES = {
    "app/critical_protection.py": _REGRESSION_TEST_MODULES,
    "app/protected_change_service.py": _REGRESSION_TEST_MODULES,
    "app/main.py": _REGRESSION_TEST_MODULES,
}

REGRESSION_TIMEOUT_SECONDS = 120


def _run_regressions(relative_path: str, project_root: Path) -> dict:
    modules = _REGRESSION_POLICIES.get(relative_path)

    if modules is None:
        return {
            "status": "skipped",
            "reason": "No trusted regression policy applies.",
        }

    try:
        result = subprocess.run(
            [sys.executable, "-m", "unittest", *modules],
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=REGRESSION_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"Trusted regression suite timed out after "
            f"{REGRESSION_TIMEOUT_SECONDS} seconds."
        ) from exc

    if result.returncode != 0:
        output = ((result.stdout or "") + "\n" +
                  (result.stderr or ""))[-5000:]
        raise RuntimeError(
            f"Trusted regression suite failed: {output}"
        )

    return {
        "status": "passed",
        "modules": list(modules),
        "return_code": result.returncode,
    }


def _path_lock(relative_path: str):
    with _LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(relative_path, threading.RLock())


def _audit(protection_manager, record: dict) -> str | None:
    recorder = getattr(protection_manager, "_record", None)
    if not callable(recorder):
        return "Protection manager does not expose its audit recorder."

    try:
        recorder({
            "timestamp_ns": time.time_ns(),
            **record,
        })
        return None
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"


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
        raise ProtectedChangeError(
            "Only existing Python files are allowed in this phase."
        )

    relative = target.relative_to(root).as_posix()

    if relative.lower() == "tests" or relative.lower().startswith("tests/"):
        raise ProtectedChangeError(
            "Protected changes to the tests directory are not allowed."
        )

    return target, relative


class ProtectedChangeError(Exception):
    pass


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

    try:
        compile(content, str(target), "exec")
    except SyntaxError as exc:
        raise ProtectedChangeError(
            f"Python syntax validation failed: {exc}"
        ) from exc

    # Serialize changes to the same file within this process.
    # Recheck the original hash while holding the lock.
    with _path_lock(relative):
        current_hash = hashlib.sha256(target.read_bytes()).hexdigest()

        if current_hash.lower() != expected_hash.lower():
            raise ProtectedChangeError(
                "File changed after approval was requested. Create a new request."
            )

        try:
            result = protection_manager.write_text(
                relative,
                content,
                approved=True,
            )
        except Exception as exc:
            # The protection manager attempts its own rollback on write failure.
            # Verify its actual outcome rather than assuming it succeeded.
            try:
                actual_hash = hashlib.sha256(target.read_bytes()).hexdigest()
                restored = actual_hash.lower() == current_hash.lower()
            except Exception:
                actual_hash = None
                restored = False

            audit_error = _audit(protection_manager, {
                "event": "protected_change_write_failure",
                "path": relative,
                "original_sha256": current_hash,
                "actual_sha256": actual_hash,
                "original_state_verified": restored,
                "reason": str(exc),
            })

            detail = (
                "Original file state verified."
                if restored
                else "WARNING: original file state could NOT be verified."
            )

            if audit_error:
                detail += f" Audit recording failed: {audit_error}"

            raise ProtectedChangeError(
                f"Protected write failed. {detail} Cause: {exc}"
            ) from exc

        backup_value = result.get("backup")
        backup_path = None
        regression_result = None

        try:
            saved = target.read_bytes()

            if saved != encoded:
                raise RuntimeError("Saved bytes do not match approved content.")

            saved_text = saved.decode("utf-8")
            compile(saved_text, str(target), "exec")

            regression_result = _run_regressions(
                relative, Path(protection_manager.root)
            )

            new_hash = hashlib.sha256(saved).hexdigest()

            audit_error = _audit(protection_manager, {
                "event": "protected_change_validation_success",
                "path": relative,
                "original_sha256": current_hash,
                "new_sha256": new_hash,
                "backup": backup_value,
                "byte_match": True,
                "python_compile": True,
                "regression": regression_result,
            })

            if audit_error:
                raise RuntimeError(
                    f"Validation passed, but audit recording failed: {audit_error}"
                )

            return {
                "status": "applied",
                "path": relative,
                "backup": backup_value,
                "original_sha256": current_hash,
                "new_sha256": new_hash,
                "bytes": len(saved),
                "validation": {
                    "byte_match": True,
                    "python_compile": True,
                    "regression": regression_result,
                    "audit_recorded": True,
                },
            }

        except Exception as validation_error:
            rollback_error = None
            restored = False
            restored_hash = None

            try:
                if not backup_value:
                    raise RuntimeError("No verified backup path was returned.")

                backup_path = Path(backup_value)

                if not backup_path.is_absolute():
                    backup_path = (
                        Path(protection_manager.root) / backup_path
                    ).resolve()

                protection_manager.rollback(
                    relative,
                    backup_path,
                    approved=True,
                )

                restored_hash = hashlib.sha256(
                    target.read_bytes()
                ).hexdigest()

                restored = restored_hash.lower() == current_hash.lower()

                if not restored:
                    raise RuntimeError(
                        "Rollback completed but restored SHA256 does not match "
                        "the original SHA256."
                    )

            except Exception as exc:
                rollback_error = str(exc)

            audit_error = _audit(protection_manager, {
                "event": "protected_change_recovery",
                "path": relative,
                "original_sha256": current_hash,
                "restored_sha256": restored_hash,
                "backup": backup_value,
                "validation_error": str(validation_error),
                "rollback_verified": restored,
                "rollback_error": rollback_error,
            })

            if restored:
                message = (
                    "Post-write validation failed. Original file was restored "
                    "and its SHA256 was verified."
                )
            else:
                message = (
                    "CRITICAL: post-write validation failed AND rollback "
                    "could not be verified. Inspect the file immediately."
                )

            if rollback_error:
                message += f" Rollback error: {rollback_error}"

            if audit_error:
                message += f" Audit recording failed: {audit_error}"

            raise ProtectedChangeError(
                f"{message} Validation error: {validation_error}"
            ) from validation_error