from __future__ import annotations
import re

MAX_REQUEST_LENGTH = 5000

CATEGORIES = {
    "project_search": ("find", "search", "locate", "where", "show"),
    "testing": ("test", "tests", "testing", "verify", "validate", "check", "regression"),
    "file_change": ("edit", "modify", "change", "update", "rewrite", "create", "delete", "remove", "patch"),
    "project_analysis": ("inspect", "analyze", "analysis", "understand", "audit", "investigate", "review"),
    "development": ("build", "develop", "implement", "add", "integrate", "feature", "module"),
}

def _normalise(message: str) -> str:
    if not isinstance(message, str):
        raise ValueError("Task request must be text.")
    message = message.strip()
    if not message:
        raise ValueError("Task request cannot be empty.")
    if len(message) > MAX_REQUEST_LENGTH:
        raise ValueError("Task request exceeds 5000 characters.")
    if "\x00" in message:
        raise ValueError("Task request contains invalid characters.")
    return re.sub(r"\s+", " ", message)

def _classify(message: str) -> str:
    words = set(re.findall(r"[a-z0-9_]+", message.casefold()))
    for category, keywords in CATEGORIES.items():
        if words.intersection(keywords):
            return category
    return "general"

def _steps(category: str) -> list[str]:
    plans = {
        "project_search": [
            "Extract search terms and requested project scope.",
            "Search the existing project index.",
            "Identify relevant files and matching symbols.",
            "Summarize findings with their project paths.",
        ],
        "testing": [
            "Identify relevant source modules and test coverage.",
            "Select existing tests and required additional checks.",
            "Prepare a test execution plan.",
            "Review test results before proposing further changes.",
        ],
        "file_change": [
            "Identify the requested target files.",
            "Inspect dependencies and protected-file policies.",
            "Prepare proposed changes without modifying files.",
            "Require explicit approval through the protected-change workflow.",
            "Run validation and regression checks after approval.",
        ],
        "project_analysis": [
            "Inspect relevant indexed project files.",
            "Review symbols, imports, and dependency relationships.",
            "Identify findings and confidence limitations.",
            "Prepare an evidence-based analysis.",
        ],
    }
    return plans.get(category, [
        "Inspect the request and relevant project context.",
        "Identify existing modules and reusable capabilities.",
        "Prepare a proposed sequence of work.",
        "Review risks, dependencies, and validation requirements.",
        "Present the plan for user review.",
    ])

def create_plan(message: str) -> dict:
    request = _normalise(message)
    category = _classify(request)
    protected = category == "file_change"
    return {
        "version": 1,
        "status": "planned",
        "title": request[:200],
        "request": request,
        "category": category,
        "risk": "high" if protected else "review_required",
        "requires_user_approval": True,
        "requires_protected_change_approval": protected,
        "steps": _steps(category),
        "execution": {
            "performed": False,
            "commands_executed": False,
            "files_modified": False,
        },
        "limitations": [
            "Deterministic local planning; not an autonomous AI agent.",
            "Keyword classification may not understand every request.",
            "No actions are executed by the planner.",
        ],
    }