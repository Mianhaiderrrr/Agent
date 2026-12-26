from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from app.executor_registry import execute_registered


class LegacyExecutorAdapterError(RuntimeError):
    """Raised when an agent task cannot be safely mapped to a legacy executor."""


SUPPORTED_CATEGORIES = frozenset({
    "project_search",
    "project_analysis",
    "testing",
    "file_change",
})


class LegacyExecutorAdapter:
    """Translate agent task payloads into the legacy executor call contract.

    The legacy executors accept (database_path, legacy_task_id). Agent task
    identifiers are deliberately never forwarded to those executors.
    """

    def __init__(
        self,
        database_path: str | Path,
        *,
        dispatch: Callable[..., Any] | None = None,
    ) -> None:
        if not isinstance(database_path, (str, Path)):
            raise LegacyExecutorAdapterError("A valid legacy database path is required.")
        path = str(database_path).strip()
        if not path:
            raise LegacyExecutorAdapterError("A valid legacy database path is required.")
        if dispatch is not None and not callable(dispatch):
            raise LegacyExecutorAdapterError("Executor dispatch must be callable.")
        self.database_path = path
        self._dispatch = execute_registered if dispatch is None else dispatch

    @staticmethod
    def _legacy_task_id(payload: Any) -> str:
        if not isinstance(payload, dict):
            raise LegacyExecutorAdapterError("Agent task payload must be an object.")
        legacy_task_id = payload.get("legacy_task_id")
        if (
            not isinstance(legacy_task_id, str)
            or not legacy_task_id.strip()
            or len(legacy_task_id.strip()) > 128
            or any(ord(char) < 32 for char in legacy_task_id)
        ):
            raise LegacyExecutorAdapterError("A valid legacy_task_id is required.")
        return legacy_task_id.strip()

    def __call__(self, category: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(category, str) or category not in SUPPORTED_CATEGORIES:
            raise LegacyExecutorAdapterError("Unsupported legacy executor category.")

        legacy_task_id = self._legacy_task_id(payload)

        try:
            result = self._dispatch(category, self.database_path, legacy_task_id)
        except Exception as exc:
            raise LegacyExecutorAdapterError(
                f"Legacy {category} execution failed: {type(exc).__name__}"
            ) from exc

        if not isinstance(result, dict):
            raise LegacyExecutorAdapterError("Legacy executor returned an invalid result.")
        if result.get("status") != "completed":
            raise LegacyExecutorAdapterError(
                "Legacy executor did not report successful completion."
            )
        return result
