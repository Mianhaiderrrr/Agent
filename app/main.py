from __future__ import annotations

from contextlib import contextmanager

import json, os, re, sqlite3, subprocess, tempfile, uuid

from datetime import datetime, timezone

from pathlib import Path

from typing import Optional

import requests

import threading

from app.project_index import init_index_db, start_indexing, get_index_status, search_index

from app.dependency_intelligence import build_report, impact_report

from fastapi import FastAPI, File, HTTPException, UploadFile, Request, Response

from fastapi.responses import HTMLResponse

from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel

from app.protected_change_service import inspect_target, execute_approved_change, ProtectedChangeError

from app.project_intelligence import intelligence_report
from app.local_security import LocalBrowserSecurityMiddleware
from app.local_auth import (LocalAuthenticationMiddleware, init_auth, auth_status, setup_account, create_session, revoke_session, verify_session, COOKIE_NAME)
from app.agent_task_store import AgentTaskStore
from app.agent_events import AgentEventStore
from app.task_lifecycle import TaskLifecycleManager
from app.agent_management_api import create_agent_management_router
from app.agent_approval_bridge import AgentApprovalBridge
from app.agent_orchestrator import AgentOrchestrator
from app.agent_scheduler import AgentScheduler, AgentSchedulerWorker
from app.legacy_executor_adapter import LegacyExecutorAdapter
from app.agent_api import create_agent_router
from app.permission_engine import init_permission_db, authorize_existing_approval, PermissionDenied
from app.local_llm import generate_local_response, LocalLLMError, get_local_model_status
from app.conversation_memory import ConversationStore, ConversationMemoryError



HERE = Path(__file__).resolve().parent

ROOT = HERE.parent

CONFIG_PATH = ROOT / "config" / "settings.json"

CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

PROJECT = Path(CONFIG["project_root"]).resolve()

DB_PATH = ROOT / "jarvis.sqlite3"
AGENT_TASK_DB_PATH = ROOT / "agent_tasks.sqlite3"
AGENT_EVENT_DB_PATH = ROOT / "agent_events.sqlite3"
AGENT_MANAGEMENT_ROUTER_REGISTERED = False
AGENT_RUNTIME_ROUTER_REGISTERED = False
CONVERSATION_STORE: ConversationStore | None = None

STATIC = HERE / "static"

SKIP_DIRS = {".git", ".venv", "video_env", "vision_env", "node_modules",

             "__pycache__", ".pytest_cache", "dist", "build", "media",

             "01_RAW_DATA", "03_EDITED_VIDEOS", "04_SHORTS", "08_ARCHIVE",

             "09_ARCHIVE", "backups"}

TEXT_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".html", ".json",

             ".md", ".txt", ".yml", ".yaml", ".toml", ".ps1", ".bat", ".ini"}

MAX_READ = 300_000



app = FastAPI(title="CreatorStudio Jarvis", version="0.1.0")
app.add_middleware(LocalAuthenticationMiddleware, db_path=DB_PATH)
AUTH_KEY_PATH = ROOT / 'reports' / 'jarvis_setup_key.txt'
app.add_middleware(LocalBrowserSecurityMiddleware)

app.mount("/static", StaticFiles(directory=STATIC), name="static")



def now():

    return datetime.now(timezone.utc).isoformat()



@contextmanager
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()
def init_db():

    with db() as con:

        con.execute("""CREATE TABLE IF NOT EXISTS tasks(

            id TEXT PRIMARY KEY, created_at TEXT, status TEXT, title TEXT,

            detail TEXT, result TEXT)""")

        con.execute("""CREATE TABLE IF NOT EXISTS approvals(

            id TEXT PRIMARY KEY, created_at TEXT, status TEXT, action TEXT,

            payload TEXT, note TEXT)""")

        con.execute("""CREATE TABLE IF NOT EXISTS events(

            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT,

            level TEXT, message TEXT)""")



def event(level, message):

    with db() as con:

        con.execute("INSERT INTO events(created_at,level,message) VALUES(?,?,?)",

                    (now(), level, message[:2000]))



def safe_path(raw: str) -> Path:

    p = (PROJECT / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()

    try:

        p.relative_to(PROJECT)

    except ValueError:

        raise HTTPException(403, "Path is outside the CreatorStudio project.")

    return p



def task(title, detail="", status="queued", result=""):

    tid = str(uuid.uuid4())

    with db() as con:

        con.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?)",

                    (tid, now(), status, title[:200], detail[:4000], result[:4000]))

    event("info", f"Task created: {title}")

    return tid



def approval(action, payload, note):

    aid = str(uuid.uuid4())

    with db() as con:

        con.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?)",

                    (aid, now(), "pending", action, json.dumps(payload), note[:2000]))

    event("warning", f"Approval requested: {action}")

    return aid



class ChatIn(BaseModel):

    message: str
    conversation_id: str = "default"



class ApprovalIn(BaseModel):

    decision: str





class ProtectedChangeIn(BaseModel):

    path: str

    content: str



@app.on_event("startup")

def startup():

    global CONVERSATION_STORE
    init_db()
    CONVERSATION_STORE = ConversationStore(DB_PATH)

    init_auth(DB_PATH, AUTH_KEY_PATH)
    init_permission_db(DB_PATH)

    init_index_db(DB_PATH)

    global AGENT_MANAGEMENT_ROUTER_REGISTERED
    global AGENT_RUNTIME_ROUTER_REGISTERED

    if not AGENT_MANAGEMENT_ROUTER_REGISTERED or not AGENT_RUNTIME_ROUTER_REGISTERED:
        agent_store = AgentTaskStore(AGENT_TASK_DB_PATH)

        if not AGENT_RUNTIME_ROUTER_REGISTERED:
            approval_bridge = AgentApprovalBridge(
                lambda: sqlite3.connect(str(DB_PATH))
            )
            legacy_executor = LegacyExecutorAdapter(DB_PATH)
            agent_event_store = AgentEventStore(AGENT_EVENT_DB_PATH)

            orchestrator = AgentOrchestrator(
                store=agent_store,
                executor=legacy_executor,
                approval_validator=approval_bridge.validate_agent_task_approval,
                approval_rejector=approval_bridge.validate_agent_task_rejection,
                event_store=agent_event_store,
            )
            agent_scheduler = AgentScheduler(orchestrator)

            def local_agent_actor(request: Request):
                token = request.cookies.get(COOKIE_NAME)
                return "creator-agent" if verify_session(DB_PATH, token) else None

            def local_agent_approver(request: Request):
                token = request.cookies.get(COOKIE_NAME)
                return "local-owner" if verify_session(DB_PATH, token) else None

            app.include_router(create_agent_router(
                orchestrator,
                actor_resolver=local_agent_actor,
                approver_resolver=local_agent_approver,
            ))

            app.state.agent_store = agent_store
            app.state.agent_orchestrator = orchestrator
            app.state.agent_approval_bridge = approval_bridge
            app.state.agent_executor_adapter = legacy_executor
            app.state.agent_event_store = agent_event_store
            app.state.agent_scheduler = agent_scheduler
            AGENT_RUNTIME_ROUTER_REGISTERED = True

    scheduler = getattr(app.state, "agent_scheduler", None)
    worker = getattr(app.state, "agent_scheduler_worker", None)
    if scheduler is not None and (worker is None or not worker.is_running):
        worker = AgentSchedulerWorker(scheduler, poll_interval_seconds=1.0, batch_size=10)
        worker.start()
        app.state.agent_scheduler_worker = worker

        if not AGENT_MANAGEMENT_ROUTER_REGISTERED:
            agent_lifecycle = TaskLifecycleManager(agent_store)

            def local_management_owner(request: Request):
                token = request.cookies.get(COOKIE_NAME)
                return "local-owner" if verify_session(DB_PATH, token) else None

            app.include_router(create_agent_management_router(
                agent_store, agent_lifecycle, local_management_owner,
                legacy_db_path=DB_PATH,
                scheduler=getattr(app.state, "agent_scheduler", None),
            ))
            AGENT_MANAGEMENT_ROUTER_REGISTERED = True

    event("info", "Jarvis server started on loopback.")

@app.on_event("shutdown")
def shutdown_agent_scheduler():
    worker = getattr(app.state, "agent_scheduler_worker", None)
    if worker is not None and not worker.stop(timeout_seconds=5.0):
        event("warning", "JARVIS scheduler worker did not stop within the shutdown timeout.")





class AuthSetupIn(BaseModel):
    setup_key: str
    password: str

class AuthLoginIn(BaseModel):
    password: str

@app.get("/api/auth/status")
def get_auth_status():
    return auth_status(DB_PATH, AUTH_KEY_PATH)

@app.post("/api/auth/setup")
def post_auth_setup(body: AuthSetupIn):
    try:
        setup_account(DB_PATH, AUTH_KEY_PATH, body.setup_key, body.password)
        return {"status": "configured"}
    except ValueError as exc:
        raise HTTPException(400, str(exc))

@app.post("/api/auth/login")
def post_auth_login(body: AuthLoginIn, request: Request, response: Response):
    client_key = request.client.host if request.client else "local"
    try:
        token = create_session(DB_PATH, body.password, client_key)
    except ValueError as exc:
        code = 429 if str(exc).startswith("Too many login attempts") else 401
        raise HTTPException(code, str(exc))
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, secure=False,
        samesite="strict", path="/", max_age=12 * 60 * 60
    )
    response.headers["Cache-Control"] = "no-store"
    return {"status": "authenticated"}

@app.post("/api/auth/logout")
def post_auth_logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    revoke_session(DB_PATH, token)
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    return {"status": "logged_out"}


@app.get("/", response_class=HTMLResponse)

def home():

    return (STATIC / "index.html").read_text(encoding="utf-8")



@app.get("/api/status")

def status():

    asr = Path(CONFIG["asr_python"])
    llm_status = get_local_model_status(CONFIG)

    return {

        "name": "CreatorStudio Jarvis",

        "version": "0.1.0",

        "project_exists": PROJECT.exists(),

        "project_root": str(PROJECT),

        "asr_python_exists": asr.exists(),

        "asr_available": asr.exists() and (asr.parent / "python.exe").exists(),

        "asr_model": CONFIG["asr_model"],

        "llm_enabled": CONFIG["llm_enabled"],
        "llm_available": llm_status["available"],
        "llm_model": CONFIG.get("llm_model"),
        "llm_note": llm_status["reason"],

        "safety": "Loopback only; no arbitrary shell execution."

    }



@app.get("/api/creatorstudio/health")
def creatorstudio_health():
    from app.creator_studio import check_creator_studio
    return check_creator_studio()

@app.get("/api/tasks")

def get_tasks():

    with db() as con:

        rows = con.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT 50").fetchall()

    return [dict(r) for r in rows]



@app.get("/api/approvals")

def get_approvals():

    with db() as con:

        rows = con.execute("SELECT * FROM approvals ORDER BY created_at DESC LIMIT 50").fetchall()

    out = []

    for r in rows:

        x = dict(r); x["payload"] = json.loads(x["payload"]); out.append(x)

    return out



@app.get("/api/events")

def get_events():

    with db() as con:

        rows = con.execute("SELECT * FROM events ORDER BY id DESC LIMIT 60").fetchall()

    return [dict(r) for r in rows]



def inspect_project():

    if not PROJECT.exists():

        return "Project root is missing."

    entries = []

    for p in PROJECT.iterdir():

        try:

            entries.append(("DIR " if p.is_dir() else "FILE ") + p.name)

        except OSError:

            pass

    return "Top-level project entries:\n" + "\n".join(entries[:100])



def search_project(term: str):

    return search_index(DB_PATH, term)





def read_project_file(rel: str):

    p = safe_path(rel)

    if not p.is_file(): return "That path is not a file."

    if p.suffix.lower() not in TEXT_EXTS: return "Reading this file type is disabled."

    if p.stat().st_size > MAX_READ: return "File exceeds the safe read limit."

    return p.read_text(encoding="utf-8", errors="replace")[:MAX_READ]



def respond(message: str, conversation_id: str = "default"):

    m = message.strip()

    low = m.casefold()

    if not m: return "I didn't receive a command."

    if any(x in low for x in ["inspect project", "project status", "show project", "project mein kya", "project check"]):

        result = inspect_project()

        tid = task("Inspect CreatorStudio project", m, "completed", result)

        return result + f"\n\nTask recorded: {tid[:8]}"

    match = re.search(r"(?:search|find|dhoondo|talash)\s+(.+)", m, re.I)

    if match:

        term = match.group(1).strip().strip('"\'')

        result = search_project(term)

        task("Search CreatorStudio project", m, "completed", result[:3500])

        return result or "No results."

    match = re.search(r"(?:read|open file|file parho|file kholo)\s+([^\r\n]+)", m, re.I)

    if match:

        rel = match.group(1).strip().strip('"\'')

        result = read_project_file(rel)

        task("Read project file", rel, "completed", result[:3500])

        return result[:7000]

    if any(x in low for x in ["create", "modify", "edit", "delete", "remove", "install", "run command", "fix code", "code change"]):

        aid = approval("manual_review", {"request": m},

                       "This request needs a reviewed implementation plan. No change has been made.")

        return f"I've placed this request in the approval/review queue. No files were changed. Approval reference: {aid}"

    try:
        history = CONVERSATION_STORE.history(conversation_id) if CONVERSATION_STORE else []
        answer = generate_local_response(m, CONFIG, history=history)
    except LocalLLMError as exc:
        event("warning", f"Local model unavailable: {str(exc)[:300]}")
        answer = None

    if answer:
        if CONVERSATION_STORE:
            CONVERSATION_STORE.append_exchange(conversation_id, m, answer)
        tid = task("Local AI conversation", m, "completed", answer[:3500])
        return answer + f"\n\nTask recorded: {tid[:8]}"

    tid = task("Conversation / planning request", m, "needs_planning",
               "Local model is disabled or unavailable. No cloud AI fallback was attempted.")
    return ("The local AI model is not currently available. Your request was saved; "
            "no cloud service or unapproved action was used. "
            f"Task reference: {tid[:8]}")



@app.post("/api/index/start")

def start_project_index():

    return start_indexing(PROJECT, DB_PATH)





@app.get("/api/index/status")

def project_index_status():

    return get_index_status(DB_PATH)





@app.get("/api/index/search")

def project_index_search(q: str):

    if len(q) > 200:

        raise HTTPException(400, "Search query is too long.")

    return {"query": q, "results": search_index(DB_PATH, q)}





@app.get("/api/dependencies")

def dependency_report():

    return build_report(DB_PATH)





@app.get("/api/dependencies/impact")

def dependency_impact(path: str):

    if not path or len(path) > 500:

        raise HTTPException(status_code=400, detail="Invalid project-relative path")

    try:

        return impact_report(DB_PATH, path)

    except ValueError as exc:

        raise HTTPException(status_code=400, detail=str(exc))





@app.post("/api/chat")

def chat(body: ChatIn):

    if len(body.message) > 5000: raise HTTPException(413, "Message too long.")

    try:
        conversation_id = ConversationStore.validate_id(body.conversation_id)
    except ConversationMemoryError as exc:
        raise HTTPException(400, str(exc)) from exc
    answer = respond(body.message, conversation_id)

    event("info", "Chat request processed.")

    return {"answer": answer, "mode": "local-jarvis", "conversation_id": conversation_id}



@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    try:
        cid = ConversationStore.validate_id(conversation_id)
        messages = CONVERSATION_STORE.history(cid) if CONVERSATION_STORE else []
    except ConversationMemoryError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"conversation_id": cid, "messages": messages}


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str):
    try:
        cid = ConversationStore.validate_id(conversation_id)
        deleted = CONVERSATION_STORE.clear(cid) if CONVERSATION_STORE else 0
    except ConversationMemoryError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"conversation_id": cid, "deleted_messages": deleted}


@app.post("/api/voice/transcribe")

async def voice_transcribe(audio: UploadFile = File(...)):

    asr_python = Path(CONFIG["asr_python"])

    worker = HERE / "asr_worker.py"

    if not asr_python.exists():

        raise HTTPException(503, "Existing video_env Python was not found.")

    data = await audio.read()

    limit = int(CONFIG.get("max_upload_mb", 20)) * 1024 * 1024

    if not data or len(data) > limit:

        raise HTTPException(413, "Audio is empty or exceeds upload limit.")

    suffix = Path(audio.filename or "voice.webm").suffix or ".webm"

    tmp = None

    try:

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=ROOT) as f:

            f.write(data); tmp = f.name

        proc = subprocess.run(

            [str(asr_python), str(worker), tmp, CONFIG["asr_model"]],

            capture_output=True, text=True, timeout=300,

            cwd=str(PROJECT)

        )

        if proc.returncode != 0:

            event("error", "ASR failed: " + proc.stderr[-1000:])

            raise HTTPException(500, "Speech recognition failed. Check agent logs.")

        result = json.loads(proc.stdout.strip().splitlines()[-1])

        return result

    except subprocess.TimeoutExpired:

        raise HTTPException(504, "Speech recognition timed out.")

    finally:

        if tmp and os.path.exists(tmp): os.remove(tmp)



@app.post("/api/approvals/{approval_id}")

def decide_approval(approval_id: str, body: ApprovalIn):

    if body.decision not in {"approve_for_manual_work", "reject"}:

        raise HTTPException(400, "Unsupported decision.")

    with db() as con:

        row = con.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()

        if not row: raise HTTPException(404, "Approval not found.")

        if row["status"] != "pending": raise HTTPException(409, "Already reviewed.")

        # Phase 1 approval records consent for planning only; it never runs arbitrary commands.

        con.execute("UPDATE approvals SET status=?, note=? WHERE id=?",

                    ("approved_for_manual_work" if body.decision.startswith("approve") else "rejected",

                     "Reviewed by user. Phase 1 does not execute arbitrary actions.", approval_id))

    event("info", f"Approval reviewed: {approval_id}")

    return {"status": "recorded", "execution": "not_performed_in_phase_1"}





# CREATORSTUDIO_JARVIS_DEPENDENCY_V22

@app.get("/api/dependencies/graph")

def dependency_graph_v22():

    from app.dependency_graph import graph_report

    return graph_report(DB_PATH)





@app.get("/api/dependencies/cycles")

def dependency_cycles_v22():

    from app.dependency_graph import cycle_report

    return cycle_report(DB_PATH)





@app.get("/api/dependencies/risk")

def dependency_risk_v22(path: str):

    from app.dependency_graph import risk_report

    try:

        return risk_report(DB_PATH, path)

    except ValueError as exc:

        raise HTTPException(status_code=400, detail=str(exc))

# END CREATORSTUDIO_JARVIS_DEPENDENCY_V22





@app.post("/api/protected-changes/request")

def request_protected_change(body: ProtectedChangeIn):

    try:

        info = inspect_target(body.path)

        if len(body.content.encode("utf-8")) > 300 * 1024:

            raise ProtectedChangeError("Staged content exceeds the 300 KB limit.")



        payload = {

            "path": info["path"],

            "content": body.content,

            "original_sha256": info["sha256"],

            "requested_at": now(),

        }

        approval_id = approval(

            "protected_file_change",

            payload,

            "Protected Python file change. Explicit approval is required before writing.",

        )

        return {

            "status": "pending_approval",

            "approval_id": approval_id,

            "path": info["path"],

            "original_sha256": info["sha256"],

            "execution": "not_performed",

        }

    except ProtectedChangeError as exc:

        raise HTTPException(400, str(exc))





@app.post("/api/protected-changes/{approval_id}/decision")

def decide_protected_change(approval_id: str, body: ApprovalIn):

    if body.decision not in {"approve", "reject"}:

        raise HTTPException(400, "Decision must be approve or reject.")



    with db() as con:

        row = con.execute(

            "SELECT * FROM approvals WHERE id=?",

            (approval_id,),

        ).fetchone()



        if not row:

            raise HTTPException(404, "Approval not found.")



        if row["action"] != "protected_file_change":

            raise HTTPException(400, "This approval is not a protected file change.")



        if row["status"] != "pending":

            raise HTTPException(409, "Approval has already been reviewed or processed.")



        rejected = body.decision == "reject"

        if rejected:

            con.execute(

                "UPDATE approvals SET status=?, note=? WHERE id=? AND status='pending'",

                ("rejected", "Protected file change rejected by user.", approval_id),

            )

        else:

            # Reserve the approval before writing to prevent duplicate concurrent execution.

            payload = json.loads(row["payload"])

            try:
                authorize_existing_approval(
                    con,
                    "protected_file_change",
                    "protected_write",
                    payload,
                    approval_id,
                    "protected_file_change",
                    "pending",
                    payload,
                )
            except PermissionDenied as exc:
                raise HTTPException(403, str(exc))

            updated = con.execute(

                "UPDATE approvals SET status=?, note=? WHERE id=? AND status='pending'",

                ("executing", "Explicit approval received; protected write in progress.", approval_id),

            )

            if updated.rowcount != 1:

                raise HTTPException(409, "Approval is no longer pending.")




    if rejected:

        # Log only after the approval transaction has closed.

        event("warning", f"Protected file change rejected: {approval_id}")

        return {"status": "rejected", "execution": "not_performed"}





    try:

        result = execute_approved_change(payload)

    except Exception as exc:

        with db() as con:

            con.execute(

                "UPDATE approvals SET status=?, note=? WHERE id=?",

                ("failed", str(exc)[:2000], approval_id),

            )

        event("error", f"Protected file change failed: {approval_id}")

        raise HTTPException(422, f"Protected change was not applied: {exc}")



    with db() as con:

        con.execute(

            "UPDATE approvals SET status=?, note=? WHERE id=?",

            ("executed", json.dumps(result)[:2000], approval_id),

        )



    event("info", f"Protected file change applied: {approval_id}")

    return {"status": "executed", "execution": result}







@app.get("/api/intelligence")

def get_project_intelligence():

    return intelligence_report(DB_PATH)



@app.get("/api/workflows")
def get_project_workflows():
    from app.project_workflow import list_project_workflows
    try:
        return list_project_workflows(DB_PATH, limit=100)
    except (ValueError, sqlite3.Error) as exc:
        raise HTTPException(503, "Project workflow state is unavailable.") from exc


@app.post("/api/plans")

def create_project_plan(body: dict):

    from app.task_planner import create_plan



    if not isinstance(body, dict) or not isinstance(body.get("message"), str):

        raise HTTPException(400, "Provide a task description in the message field.")



    try:

        plan = create_plan(body["message"])

    except ValueError as exc:

        raise HTTPException(400, str(exc))



    task_id = task(

        plan["title"],

        detail=json.dumps(plan, ensure_ascii=False),

        status="queued",

        result="Plan saved; not executed."

    )



    return {

        "task_id": task_id,

        "task_status": "queued",

        "plan": plan,

        "execution_performed": False

    }





@app.post("/api/tasks/{task_id}/execution-approval")

def request_project_search_execution_approval(task_id: str):

    import hashlib

    from app.task_governance import validate_plan_detail, GovernanceError

    with db() as con:

        row = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()

        if not row:

            raise HTTPException(404, "Task not found.")

        if row["status"] != "approved_not_executed":

            raise HTTPException(409, "Task must first receive manual-work approval.")

        try:

            plan = validate_plan_detail(row["detail"])

        except GovernanceError as exc:

            raise HTTPException(422, str(exc))

        if plan.get("category") != "project_search":

            raise HTTPException(403, "Only read-only project_search tasks are supported.")

        for old in con.execute(

            "SELECT status,payload FROM approvals WHERE action=?",

            ("project_search_execution_authorization",)

        ).fetchall():

            try:

                p = json.loads(old["payload"])

            except Exception:

                continue

            if p.get("task_id") == task_id and old["status"] in (

                "pending", "approved_for_read_only_execution", "consumed"

            ):

                raise HTTPException(409, "Execution authorization already exists.")

        aid = str(uuid.uuid4())

        payload = {

            "task_id": task_id,

            "plan_sha256": hashlib.sha256(row["detail"].encode()).hexdigest(),

            "category": "project_search",

            "scope": "read_only_local_project_index",

        }

        con.execute(

            "INSERT INTO approvals VALUES(?,?,?,?,?,?)",

            (aid, now(), "pending", "project_search_execution_authorization",

             json.dumps(payload), "Explicit read-only execution approval required.")

        )

        con.execute(

            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",

            (now(), "warning", f"Read-only execution approval requested: {task_id}")

        )

    return {"task_id": task_id, "approval_id": aid,

            "approval_status": "pending", "execution_performed": False}





@app.post("/api/project-search-approvals/{approval_id}/decision")

def decide_project_search_execution_approval(approval_id: str, body: ApprovalIn):

    if body.decision not in ("approve_read_only_execution", "reject"):

        raise HTTPException(400, "Invalid read-only execution decision.")

    with db() as con:

        row = con.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()

        if not row:

            raise HTTPException(404, "Approval not found.")

        if row["action"] != "project_search_execution_authorization":

            raise HTTPException(400, "Not a project-search execution approval.")

        if row["status"] != "pending":

            raise HTTPException(409, "Approval already reviewed.")

        try:

            payload = json.loads(row["payload"])

        except Exception:

            raise HTTPException(422, "Approval payload invalid.")

        tid = payload.get("task_id")

        taskrow = con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()

        if not taskrow or taskrow["status"] != "approved_not_executed":

            raise HTTPException(409, "Task is not eligible.")

        import hashlib

        if hashlib.sha256(taskrow["detail"].encode()).hexdigest() != payload.get("plan_sha256"):

            raise HTTPException(409, "Task plan changed.")

        from app.task_governance import validate_plan_detail

        try:

            plan = validate_plan_detail(taskrow["detail"])

        except Exception as exc:

            raise HTTPException(422, str(exc))

        if plan.get("category") != "project_search":

            raise HTTPException(403, "Only project_search is permitted.")

        yes = body.decision == "approve_read_only_execution"

        astat = "approved_for_read_only_execution" if yes else "rejected"

        tstat = "ready_for_execution" if yes else "rejected"

        a = con.execute(

            "UPDATE approvals SET status=?,note=? WHERE id=? AND status='pending'",

            (astat, "Explicit read-only execution decision.", approval_id))

        t = con.execute(

            "UPDATE tasks SET status=?,result=? WHERE id=? AND status='approved_not_executed'",

            (tstat, "Read-only execution authorized; not yet run." if yes

             else "Execution authorization rejected.", tid))

        if a.rowcount != 1 or t.rowcount != 1:

            raise HTTPException(409, "Concurrent approval change.")

        con.execute(

            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",

            (now(), "info", f"Read-only execution decision: {tid} ({tstat})"))

    return {"task_id": tid, "task_status": tstat,

            "approval_status": astat, "execution_performed": False}





@app.post("/api/tasks/{task_id}/execute")

def execute_approved_project_search(task_id: str):

    from app.executor_registry import execute_project_search
    from app.task_executor import TaskExecutionError

    try:

        return execute_project_search(DB_PATH, task_id)

    except TaskExecutionError as exc:

        raise HTTPException(exc.status_code, str(exc))







@app.post('/api/tasks/{task_id}/validate')
def validate_task_for_governance(task_id: str):

    import hashlib

    from app.task_governance import validate_plan_detail, GovernanceError



    with db() as con:

        row = con.execute(

            "SELECT * FROM tasks WHERE id=?", (task_id,)

        ).fetchone()



        if not row:

            raise HTTPException(404, "Task not found.")



        if row["status"] != "queued":

            raise HTTPException(409, "Task is not queued or was already reviewed.")



        try:

            plan = validate_plan_detail(row["detail"])

        except GovernanceError as exc:

            raise HTTPException(422, str(exc))



        plan_hash = hashlib.sha256(row["detail"].encode("utf-8")).hexdigest()

        approval_id = str(uuid.uuid4())

        payload = {

            "task_id": task_id,

            "plan_sha256": plan_hash,

            "category": plan["category"],

            "authorization_only": True,

        }



        updated = con.execute(

            "UPDATE tasks SET status=?, result=? WHERE id=? AND status='queued'",

            ("awaiting_approval", "Validated; awaiting user approval. Not executed.", task_id),

        )



        if updated.rowcount != 1:

            raise HTTPException(409, "Task state changed; retry with current task.")



        con.execute(

            "INSERT INTO approvals VALUES(?,?,?,?,?,?)",

            (

                approval_id,

                now(),

                "pending",

                "task_execution_authorization",

                json.dumps(payload),

                "Approval authorizes manual work only; no automatic execution.",

            ),

        )



        con.execute(

            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",

            (now(), "warning", f"Task governance approval requested: {task_id}"),

        )



    return {

        "task_id": task_id,

        "task_status": "awaiting_approval",

        "approval_id": approval_id,

        "approval_status": "pending",

        "execution_performed": False,

    }





@app.post("/api/task-approvals/{approval_id}/decision")

def decide_task_governance_approval(approval_id: str, body: ApprovalIn):

    from app.task_governance import task_status_after_decision, GovernanceError



    try:

        next_status = task_status_after_decision(body.decision)

    except GovernanceError as exc:

        raise HTTPException(400, str(exc))



    with db() as con:

        row = con.execute(

            "SELECT * FROM approvals WHERE id=?", (approval_id,)

        ).fetchone()



        if not row:

            raise HTTPException(404, "Approval not found.")



        if row["action"] != "task_execution_authorization":

            raise HTTPException(400, "Not a task governance approval.")



        if row["status"] != "pending":

            raise HTTPException(409, "Approval has already been reviewed.")



        try:

            payload = json.loads(row["payload"])

        except (ValueError, TypeError):

            raise HTTPException(422, "Approval payload is invalid.")



        task_id = payload.get("task_id")

        task_row = con.execute(

            "SELECT * FROM tasks WHERE id=?", (task_id,)

        ).fetchone()



        if not task_row or task_row["status"] != "awaiting_approval":

            raise HTTPException(409, "Task is no longer awaiting approval.")



        import hashlib

        current_hash = hashlib.sha256(

            task_row["detail"].encode("utf-8")

        ).hexdigest()



        if current_hash != payload.get("plan_sha256"):

            raise HTTPException(409, "Task plan changed after approval was requested.")



        approval_status = (

            "approved_for_manual_work"

            if body.decision == "approve_for_manual_work"

            else "rejected"

        )



        updated_approval = con.execute(

            "UPDATE approvals SET status=?, note=? WHERE id=? AND status='pending'",

            (

                approval_status,

                "Reviewed by user. No automatic task execution performed.",

                approval_id,

            ),

        )



        updated_task = con.execute(

            "UPDATE tasks SET status=?, result=? WHERE id=? AND status='awaiting_approval'",

            (

                next_status,

                "Manual work authorized; no actions executed."

                if next_status == "approved_not_executed"

                else "Task approval rejected; no actions executed.",

                task_id,

            ),

        )



        if updated_approval.rowcount != 1 or updated_task.rowcount != 1:

            raise HTTPException(409, "Concurrent approval change detected.")



        con.execute(

            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",

            (now(), "info", f"Task approval reviewed: {task_id} ({next_status})"),

        )



    return {

        "task_id": task_id,

        "task_status": next_status,

        "approval_status": approval_status,

        "execution_performed": False,

    }



@app.post("/api/tasks/{task_id}/analysis-execution-approval")
def request_project_analysis_execution_approval(task_id: str):
    import hashlib
    from app.task_governance import validate_plan_detail, GovernanceError

    with db() as con:
        row = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Task not found.")
        if row["status"] != "approved_not_executed":
            raise HTTPException(409, "Task must first receive manual-work approval.")
        try:
            plan = validate_plan_detail(row["detail"])
        except GovernanceError as exc:
            raise HTTPException(422, str(exc))
        if plan.get("category") != "project_analysis":
            raise HTTPException(403, "Only project_analysis tasks are supported.")

        old_rows = con.execute(
            "SELECT status,payload FROM approvals WHERE action=?",
            ("project_analysis_execution_authorization",)
        ).fetchall()
        for old in old_rows:
            try:
                old_payload = json.loads(old["payload"])
            except Exception:
                continue
            if old_payload.get("task_id") == task_id and old["status"] in (
                "pending", "approved_for_read_only_execution", "consumed"
            ):
                raise HTTPException(409, "Analysis authorization already exists.")

        aid = str(uuid.uuid4())
        payload = {
            "task_id": task_id,
            "plan_sha256": hashlib.sha256(row["detail"].encode()).hexdigest(),
            "category": "project_analysis",
            "scope": "read_only_project_intelligence"
        }
        con.execute(
            "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
            (aid, now(), "pending", "project_analysis_execution_authorization",
             json.dumps(payload), "Explicit read-only project analysis approval required.")
        )
        con.execute(
            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",
            (now(), "warning", f"Project analysis approval requested: {task_id}")
        )
    return {"task_id": task_id, "approval_id": aid,
            "approval_status": "pending", "execution_performed": False}


@app.post("/api/project-analysis-approvals/{approval_id}/decision")
def decide_project_analysis_execution_approval(approval_id: str, body: ApprovalIn):
    import hashlib
    if body.decision not in ("approve_read_only_execution", "reject"):
        raise HTTPException(400, "Invalid analysis execution decision.")

    with db() as con:
        row = con.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Approval not found.")
        if row["action"] != "project_analysis_execution_authorization":
            raise HTTPException(400, "Not a project-analysis approval.")
        if row["status"] != "pending":
            raise HTTPException(409, "Approval already reviewed.")

        try:
            payload = json.loads(row["payload"])
        except Exception:
            raise HTTPException(422, "Approval payload invalid.")

        tid = payload.get("task_id")
        taskrow = con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        if not taskrow or taskrow["status"] != "approved_not_executed":
            raise HTTPException(409, "Task is not eligible.")
        if hashlib.sha256(taskrow["detail"].encode()).hexdigest() != payload.get("plan_sha256"):
            raise HTTPException(409, "Task plan changed.")

        from app.task_governance import validate_plan_detail
        try:
            plan = validate_plan_detail(taskrow["detail"])
        except Exception as exc:
            raise HTTPException(422, str(exc))
        if plan.get("category") != "project_analysis":
            raise HTTPException(403, "Only project_analysis is permitted.")

        yes = body.decision == "approve_read_only_execution"
        approval_status = "approved_for_read_only_execution" if yes else "rejected"
        task_status = "ready_for_execution" if yes else "rejected"

        a = con.execute(
            "UPDATE approvals SET status=?,note=? WHERE id=? AND status='pending'",
            (approval_status, "Project analysis approval decision.", approval_id)
        )
        t = con.execute(
            "UPDATE tasks SET status=?,result=? WHERE id=? AND status='approved_not_executed'",
            (task_status,
             "Read-only project analysis authorized; not yet run." if yes
             else "Project analysis rejected.", tid)
        )
        if a.rowcount != 1 or t.rowcount != 1:
            raise HTTPException(409, "Concurrent approval change.")
        con.execute(
            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",
            (now(), "info", f"Project analysis decision: {tid} ({task_status})")
        )

    return {"task_id": tid, "task_status": task_status,
            "approval_status": approval_status, "execution_performed": False}


@app.post("/api/tasks/{task_id}/execute-analysis")
def execute_approved_project_analysis(task_id: str):
    from app.executor_registry import execute_project_analysis, ProjectAnalysisError
    try:
        return execute_project_analysis(DB_PATH, task_id)
    except ProjectAnalysisError as exc:
        raise HTTPException(exc.status_code, str(exc))

@app.post("/api/tasks/{task_id}/testing-execution-approval")
def request_testing_execution_approval(task_id: str):
    import hashlib
    from app.task_governance import validate_plan_detail, GovernanceError
    with db() as con:
        row = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Task not found.")
        if row["status"] != "approved_not_executed":
            raise HTTPException(409, "Manual-work approval required.")
        try:
            plan = validate_plan_detail(row["detail"])
        except GovernanceError as exc:
            raise HTTPException(422, str(exc))
        if plan.get("category") != "testing":
            raise HTTPException(403, "Only testing tasks are supported.")
        old_rows = con.execute(
            "SELECT status,payload FROM approvals WHERE action=?",
            ("testing_execution_authorization",)
        ).fetchall()
        for old in old_rows:
            try:
                p = json.loads(old["payload"])
            except Exception:
                continue
            if p.get("task_id") == task_id and old["status"] in (
                "pending", "approved_for_test_execution", "consumed"
            ):
                raise HTTPException(409, "Testing authorization already exists.")
        aid = str(uuid.uuid4())
        payload = {
            "task_id": task_id,
            "plan_sha256": hashlib.sha256(row["detail"].encode()).hexdigest(),
            "category": "testing",
            "scope": "approved_unittest_allowlist"
        }
        con.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?)",
            (aid, now(), "pending", "testing_execution_authorization",
             json.dumps(payload), "Explicit test execution approval required."))
        con.execute("INSERT INTO events(created_at,level,message) VALUES(?,?,?)",
            (now(), "warning", f"Testing approval requested: {task_id}"))
    return {"task_id": task_id, "approval_id": aid,
            "approval_status": "pending", "execution_performed": False}


@app.post("/api/testing-approvals/{approval_id}/decision")
def decide_testing_execution_approval(approval_id: str, body: ApprovalIn):
    import hashlib
    if body.decision not in ("approve_test_execution", "reject"):
        raise HTTPException(400, "Invalid testing decision.")
    with db() as con:
        row = con.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Approval not found.")
        if row["action"] != "testing_execution_authorization":
            raise HTTPException(400, "Not a testing approval.")
        if row["status"] != "pending":
            raise HTTPException(409, "Approval already reviewed.")
        try:
            payload = json.loads(row["payload"])
        except Exception:
            raise HTTPException(422, "Approval payload invalid.")
        tid = payload.get("task_id")
        taskrow = con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        if not taskrow or taskrow["status"] != "approved_not_executed":
            raise HTTPException(409, "Task is not eligible.")
        if hashlib.sha256(taskrow["detail"].encode()).hexdigest() != payload.get("plan_sha256"):
            raise HTTPException(409, "Task plan changed.")
        from app.task_governance import validate_plan_detail
        try:
            plan = validate_plan_detail(taskrow["detail"])
        except Exception as exc:
            raise HTTPException(422, str(exc))
        if plan.get("category") != "testing":
            raise HTTPException(403, "Only testing is permitted.")
        yes = body.decision == "approve_test_execution"
        ast = "approved_for_test_execution" if yes else "rejected"
        tst = "ready_for_execution" if yes else "rejected"
        a = con.execute("UPDATE approvals SET status=?,note=? WHERE id=? AND status='pending'",
            (ast, "Testing execution decision.", approval_id))
        t = con.execute("UPDATE tasks SET status=?,result=? WHERE id=? AND status='approved_not_executed'",
            (tst, "Approved test suite; not yet executed." if yes else "Testing rejected.", tid))
        if a.rowcount != 1 or t.rowcount != 1:
            raise HTTPException(409, "Concurrent approval change.")
        con.execute("INSERT INTO events(created_at,level,message) VALUES(?,?,?)",
            (now(), "info", f"Testing decision: {tid} ({tst})"))
    return {"task_id": tid, "task_status": tst,
            "approval_status": ast, "execution_performed": False}


@app.post("/api/tasks/{task_id}/execute-tests")
def execute_approved_tests(task_id: str):
    from app.executor_registry import execute_testing_task, TestingExecutionError
    try:
        return execute_testing_task(DB_PATH, task_id)
    except TestingExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc))

@app.post("/api/tasks/{task_id}/file-change-execution-approval")
def request_file_change_execution_approval(task_id: str, body: dict):
    import hashlib
    from app.task_governance import validate_plan_detail, GovernanceError

    protected_id = body.get("protected_change_approval_id")

    if not isinstance(protected_id, str) or not protected_id:
        raise HTTPException(400, "protected_change_approval_id is required.")

    with db() as con:
        taskrow = con.execute(
            "SELECT * FROM tasks WHERE id=?", (task_id,)
        ).fetchone()

        if not taskrow:
            raise HTTPException(404, "Task not found.")

        if taskrow["status"] != "approved_not_executed":
            raise HTTPException(409, "Manual task approval is required.")

        try:
            plan = validate_plan_detail(taskrow["detail"])
        except GovernanceError as exc:
            raise HTTPException(422, str(exc))

        if plan.get("category") != "file_change":
            raise HTTPException(403, "Task is not a file_change plan.")

        protected = con.execute(
            "SELECT * FROM approvals WHERE id=?", (protected_id,)
        ).fetchone()

        if not protected or protected["action"] != "protected_file_change":
            raise HTTPException(404, "Protected change approval not found.")

        if protected["status"] != "pending":
            raise HTTPException(409, "Protected change is not pending.")

        try:
            staged = json.loads(protected["payload"])
        except Exception:
            raise HTTPException(422, "Protected change payload is invalid.")

        if not isinstance(staged, dict) or not all(
            isinstance(staged.get(k), str)
            for k in ("path", "content", "original_sha256")
        ):
            raise HTTPException(422, "Protected change payload fields are invalid.")

        existing = con.execute(
            "SELECT status,payload FROM approvals WHERE action=?",
            ("file_change_execution_authorization",),
        ).fetchall()

        for old in existing:
            try:
                old_payload = json.loads(old["payload"])
            except Exception:
                continue

            if (
                old_payload.get("task_id") == task_id
                and old["status"] in (
                    "pending",
                    "approved_for_file_change_execution",
                    "consumed",
                )
            ):
                raise HTTPException(409, "File-change execution approval already exists.")

        aid = str(uuid.uuid4())

        payload = {
            "task_id": task_id,
            "plan_sha256": hashlib.sha256(
                taskrow["detail"].encode("utf-8")
            ).hexdigest(),
            "protected_change_approval_id": protected_id,
            "staged_payload_sha256": hashlib.sha256(
                protected["payload"].encode("utf-8")
            ).hexdigest(),
        }

        con.execute(
            "INSERT INTO approvals VALUES(?,?,?,?,?,?)",
            (
                aid, now(), "pending",
                "file_change_execution_authorization",
                json.dumps(payload),
                "Explicit protected file-change execution approval required.",
            ),
        )

        con.execute(
            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",
            (now(), "warning", f"File-change execution approval requested: {task_id}"),
        )

    return {
        "task_id": task_id,
        "approval_id": aid,
        "approval_status": "pending",
        "execution_performed": False,
    }


@app.post("/api/file-change-approvals/{approval_id}/decision")
def decide_file_change_execution_approval(approval_id: str, body: ApprovalIn):
    import hashlib
    from app.task_governance import validate_plan_detail, GovernanceError

    if body.decision not in (
        "approve_file_change_execution",
        "reject",
    ):
        raise HTTPException(400, "Invalid file-change approval decision.")

    with db() as con:
        row = con.execute(
            "SELECT * FROM approvals WHERE id=?", (approval_id,)
        ).fetchone()

        if not row:
            raise HTTPException(404, "Approval not found.")

        if row["action"] != "file_change_execution_authorization":
            raise HTTPException(400, "Not a file-change execution approval.")

        if row["status"] != "pending":
            raise HTTPException(409, "Approval already reviewed.")

        try:
            payload = json.loads(row["payload"])
        except Exception:
            raise HTTPException(422, "Approval payload invalid.")

        task_id = payload.get("task_id")

        taskrow = con.execute(
            "SELECT * FROM tasks WHERE id=?", (task_id,)
        ).fetchone()

        if not taskrow or taskrow["status"] != "approved_not_executed":
            raise HTTPException(409, "Task is not eligible.")

        digest = hashlib.sha256(
            taskrow["detail"].encode("utf-8")
        ).hexdigest()

        if digest != payload.get("plan_sha256"):
            raise HTTPException(409, "Task plan changed.")

        try:
            plan = validate_plan_detail(taskrow["detail"])
        except GovernanceError as exc:
            raise HTTPException(422, str(exc))

        if plan.get("category") != "file_change":
            raise HTTPException(403, "Task is not a file-change plan.")

        protected = con.execute(
            "SELECT * FROM approvals WHERE id=?",
            (payload.get("protected_change_approval_id"),),
        ).fetchone()

        if not protected or protected["status"] != "pending":
            raise HTTPException(409, "Protected change is no longer pending.")

        staged_hash = hashlib.sha256(
            protected["payload"].encode("utf-8")
        ).hexdigest()

        if staged_hash != payload.get("staged_payload_sha256"):
            raise HTTPException(409, "Staged protected change has changed.")

        approved = body.decision == "approve_file_change_execution"

        approval_status = (
            "approved_for_file_change_execution" if approved else "rejected"
        )
        task_status = "ready_for_execution" if approved else "rejected"

        updated_approval = con.execute(
            """UPDATE approvals SET status=?,note=?
               WHERE id=? AND status='pending'""",
            (
                approval_status,
                "File-change execution decision recorded.",
                approval_id,
            ),
        )

        updated_task = con.execute(
            """UPDATE tasks SET status=?,result=?
               WHERE id=? AND status='approved_not_executed'""",
            (
                task_status,
                "Approved protected file change; not yet executed."
                if approved else "File change rejected; no write performed.",
                task_id,
            ),
        )

        if updated_approval.rowcount != 1 or updated_task.rowcount != 1:
            raise HTTPException(409, "Concurrent approval change.")

        if not approved:
            con.execute(
                """UPDATE approvals SET status=?,note=?
                   WHERE id=? AND status='pending'""",
                (
                    "rejected",
                    "Associated task execution was rejected.",
                    payload["protected_change_approval_id"],
                ),
            )

        con.execute(
            "INSERT INTO events(created_at,level,message) VALUES(?,?,?)",
            (now(), "info", f"File-change execution decision: {task_id} ({task_status})"),
        )

    return {
        "task_id": task_id,
        "task_status": task_status,
        "approval_status": approval_status,
        "execution_performed": False,
    }


@app.post("/api/tasks/{task_id}/execute-file-change")
def execute_approved_file_change(task_id: str):
    from app.executor_registry import execute_file_change_task
    from app.file_change_executor import FileChangeExecutionError

    try:
        return execute_file_change_task(DB_PATH, task_id)
    except FileChangeExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc))
