from __future__ import annotations

from collections.abc import Callable
from threading import RLock
from typing import Any

from app.file_change_executor import (
    FileChangeExecutionError,
    execute_file_change as _execute_file_change,
)

from app.task_executor import (
    TaskExecutionError,
    execute_project_search as _execute_project_search,
)


class ExecutorRegistryError(Exception):
    pass


ALLOWED_CATEGORIES = frozenset({
    "project_search",
    "testing",
    "file_change",
    "project_analysis",
    "development",
    "general",
})

_LOCK = RLock()
from app.testing_executor import (
    TestingExecutionError,
    execute_testing as _execute_testing,
)

from app.project_analysis_executor import (
    ProjectAnalysisError,
    execute_project_analysis as _execute_project_analysis,
)

_EXECUTORS: dict[str, Callable[..., Any]] = {
    "project_search": _execute_project_search,
    "project_analysis": _execute_project_analysis,
    "testing": _execute_testing,
    "file_change": _execute_file_change,
}


def register_executor(category: str, handler: Callable[..., Any]) -> None:
    if not isinstance(category, str) or category not in ALLOWED_CATEGORIES:
        raise ExecutorRegistryError("Unsupported executor category.")
    if not callable(handler):
        raise ExecutorRegistryError("Executor handler must be callable.")

    with _LOCK:
        if category in _EXECUTORS:
            raise ExecutorRegistryError("Executor already registered.")
        _EXECUTORS[category] = handler


def registered_executors() -> tuple[str, ...]:
    with _LOCK:
        return tuple(sorted(_EXECUTORS))


def execute_registered(category: str, *args: Any, **kwargs: Any) -> Any:
    if not isinstance(category, str) or category not in ALLOWED_CATEGORIES:
        raise ExecutorRegistryError("Unsupported executor category.")

    with _LOCK:
        handler = _EXECUTORS.get(category)

    if handler is None:
        raise ExecutorRegistryError("No executor registered for this category.")

    return handler(*args, **kwargs)


def execute_project_search(db_path: Any, task_id: str) -> Any:
    return execute_registered("project_search", db_path, task_id)


def execute_project_analysis(db_path: Any, task_id: str) -> Any:
    return execute_registered("project_analysis", db_path, task_id)


def execute_testing_task(db_path: Any, task_id: str) -> Any:
    return execute_registered("testing", db_path, task_id)


def execute_file_change_task(db_path: Any, task_id: str) -> Any:
    return execute_registered("file_change", db_path, task_id)