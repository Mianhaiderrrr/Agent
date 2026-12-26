import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))

from app.agent_task_store import AgentTaskStore

with tempfile.TemporaryDirectory(prefix="creatorstudio_task_store_smoke_") as temp:
    db = Path(temp) / "smoke.sqlite3"
    store = AgentTaskStore(db)

    created = store.create_task(
        agent_id="smoke-agent",
        category="general",
        payload={"purpose": "installation-smoke"},
    )

    task_id = created["task_id"]
    loaded = store.get_task(task_id)

    assert loaded["task_id"] == task_id
    assert loaded["agent_id"] == "smoke-agent"
    assert loaded["category"] == "general"
    assert loaded["payload"] == {"purpose": "installation-smoke"}
    assert loaded["status"] == "queued"

    listed = store.list_tasks(agent_id="smoke-agent", status="queued")
    assert any(item["task_id"] == task_id for item in listed)

print("IMPORT=PASS")
print("CREATE_READ=PASS")
print("LIST_FILTER=PASS")