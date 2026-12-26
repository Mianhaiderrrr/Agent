from __future__ import annotations

import ast
import hashlib
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from tree_sitter import Language, Parser
import tree_sitter_typescript
from contextlib import contextmanager

TEXT_EXTS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".html",
    ".json", ".md", ".txt", ".yml", ".yaml", ".toml",
    ".ps1", ".bat", ".ini", ".cfg", ".sh"
}

SKIP_DIRS = {
    ".git", ".venv", "video_env", "vision_env", "node_modules",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "dist", "build", "coverage", ".next",
    "media", "01_raw_data", "03_edited_videos", "04_shorts",
    "08_archive", "09_archive", "backups",
    "03_ai_models", "models", "adobe premiere pro auto-save"
}

MAX_INDEX_BYTES = 2 * 1024 * 1024
CHUNK_LINES = 45
CHUNK_OVERLAP = 5
INDEX_VERSION = "2"

_thread_lock = threading.Lock()
_index_thread = None

_TS_LANGUAGE = Language(tree_sitter_typescript.language_typescript())
_TSX_LANGUAGE = Language(tree_sitter_typescript.language_tsx())


def utcnow():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect(db_path):
    con = sqlite3.connect(str(db_path), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    try:
        with con:
            yield con
    finally:
        con.close()


def init_index_db(db_path):
    with connect(db_path) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS project_files(
                path TEXT PRIMARY KEY,
                extension TEXT,
                size INTEGER,
                mtime_ns INTEGER,
                sha256 TEXT,
                indexed_at TEXT
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS project_chunks(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                start_line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                content TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_project_chunks_path
            ON project_chunks(path)
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS project_symbols(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                line INTEGER,
                signature TEXT
            )
        """)
        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_project_symbols_name
            ON project_symbols(name)
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS project_imports(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                imported_module TEXT NOT NULL,
                line INTEGER
            )
        """)
        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_project_imports_path
            ON project_imports(path)
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS index_runs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT,
                finished_at TEXT,
                status TEXT,
                files_seen INTEGER DEFAULT 0,
                files_indexed INTEGER DEFAULT 0,
                files_skipped INTEGER DEFAULT 0,
                error TEXT
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS project_junctions(
                path TEXT PRIMARY KEY,
                target TEXT,
                recorded_at TEXT
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS project_index_meta(
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        con.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS project_fts USING fts5(
                path UNINDEXED,
                kind UNINDEXED,
                line UNINDEXED,
                content,
                tokenize='unicode61'
            )
        """)

        version = con.execute(
            "SELECT value FROM project_index_meta WHERE key='version'"
        ).fetchone()

        if not version or version["value"] != INDEX_VERSION:
            # Rebuild only the search index. Existing file/chunk/symbol data
            # is retained.
            con.execute("DELETE FROM project_fts")

            for row in con.execute("""
                SELECT path,start_line,content FROM project_chunks
            """).fetchall():
                con.execute("""
                    INSERT INTO project_fts(path,kind,line,content)
                    VALUES(?,?,?,?)
                """, (
                    row["path"], "chunk",
                    str(row["start_line"]), row["content"]
                ))

            for row in con.execute("""
                SELECT path,kind,name,line,signature FROM project_symbols
            """).fetchall():
                text = " ".join(filter(None, [
                    row["name"], row["signature"], row["kind"]
                ]))
                con.execute("""
                    INSERT INTO project_fts(path,kind,line,content)
                    VALUES(?,?,?,?)
                """, (
                    row["path"], "symbol",
                    str(row["line"] or 1), text
                ))

            con.execute("""
                INSERT OR REPLACE INTO project_index_meta(key,value)
                VALUES('version',?)
            """, (INDEX_VERSION,))


def is_junction(path):
    try:
        return path.is_symlink() or (
            hasattr(path, "is_junction") and path.is_junction()
        )
    except OSError:
        return True


def ignored_filename(name):
    low = name.casefold()
    return (
        low.endswith((".bak", ".tmp", ".pyc", ".pyo", ".old"))
        or ".backup" in low
        or ".previous" in low
        or "backup_" in low
        or "_backup" in low
    )


def discover_files(project, db_path):
    files = []
    junctions = []
    errors = []

    def onerror(exc):
        errors.append(str(exc))

    for base, dirs, names in os.walk(
        project, topdown=True, followlinks=False, onerror=onerror
    ):
        base_path = Path(base)
        kept = []

        for dirname in dirs:
            child = base_path / dirname

            if dirname.casefold() in SKIP_DIRS:
                continue
            if dirname != ".claude" and dirname.startswith("."):
                continue

            if is_junction(child):
                try:
                    target = os.readlink(str(child))
                except OSError:
                    target = "Junction target not resolved"

                junctions.append((
                    child.relative_to(project).as_posix(), target
                ))
                continue

            kept.append(dirname)

        dirs[:] = kept

        for name in names:
            if ignored_filename(name):
                continue

            path = base_path / name
            if path.suffix.casefold() not in TEXT_EXTS:
                continue

            try:
                if is_junction(path) or not path.is_file():
                    continue
                stat = path.stat()
                if stat.st_size <= 0 or stat.st_size > MAX_INDEX_BYTES:
                    continue
                files.append(path)
            except OSError as exc:
                errors.append(f"{path}: {exc}")

    return files, junctions, errors


def _walk_nodes(node):
    yield node
    for child in node.children:
        yield from _walk_nodes(child)


def _node_text(node, raw):
    return raw[node.start_byte:node.end_byte].decode(
        "utf-8", errors="replace"
    )


def _python_extract(path, content):
    symbols = []
    imports = []

    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return symbols, imports

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            symbols.append(("class", node.name, node.lineno, node.name))

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = []
            for arg in node.args.posonlyargs + node.args.args:
                args.append(arg.arg)
            for arg in node.args.kwonlyargs:
                args.append(arg.arg)
            if node.args.vararg:
                args.append("*" + node.args.vararg.arg)
            if node.args.kwarg:
                args.append("**" + node.args.kwarg.arg)

            signature = f"{node.name}({', '.join(args)})"
            symbols.append(("function", node.name, node.lineno, signature))

            for decorator in node.decorator_list:
                try:
                    text = ast.get_source_segment(content, decorator) or ""
                except Exception:
                    text = ""
                match = re.search(
                    r"""(?:app|router)\.(get|post|put|patch|delete)\s*
                    \(\s*["']([^"']+)""", text, re.I | re.X
                )
                if match:
                    route = f"{match.group(1).upper()} {match.group(2)}"
                    symbols.append(("api_route", route, node.lineno, text[:300]))

        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((alias.name, node.lineno))

        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            imports.append((module, node.lineno))

    return symbols, imports


def _typescript_extract(path, content):
    symbols = []
    imports = []

    raw = content.encode("utf-8", errors="replace")
    language = _TSX_LANGUAGE if path.suffix.casefold() == ".tsx" else _TS_LANGUAGE
    tree = Parser(language).parse(raw)

    declaration_types = {
        "function_declaration": "function",
        "class_declaration": "class",
        "interface_declaration": "interface",
        "type_alias_declaration": "type",
        "enum_declaration": "enum",
        "method_definition": "method"
    }

    seen = set()

    for node in _walk_nodes(tree.root_node):
        if node.type == "import_statement":
            text = _node_text(node, raw)
            match = re.search(r"""from\s*["']([^"']+)["']""", text)
            if not match:
                match = re.search(r"""import\s*["']([^"']+)["']""", text)
            if match:
                imports.append((match.group(1), node.start_point.row + 1))

        kind = declaration_types.get(node.type)
        name_node = node.child_by_field_name("name")

        if node.type == "variable_declarator":
            name_node = node.child_by_field_name("name")
            parent = node.parent
            if (
                parent
                and parent.type in {"lexical_declaration", "variable_declaration"}
                and name_node
                and name_node.type == "identifier"
            ):
                name = _node_text(name_node, raw)
                kind = "component" if name[:1].isupper() else "variable"
            else:
                continue

        if kind and name_node:
            name = _node_text(name_node, raw)
            key = (kind, name, node.start_point.row + 1)
            if key not in seen:
                seen.add(key)
                signature = _node_text(node, raw).splitlines()[0][:300]
                symbols.append((kind, name, node.start_point.row + 1, signature))

    # Capture common Express/FastAPI-style route declarations, including
    # declarations whose arguments span multiple lines.
    route_pattern = re.compile(
        r"""\b(?:app|router)\s*\.\s*
        (get|post|put|patch|delete)\s*
        \(\s*(['"`])([^'"`]+)""",
        re.I | re.X
    )

    for match in route_pattern.finditer(content):
        line = content.count("\n", 0, match.start()) + 1
        route = f"{match.group(1).upper()} {match.group(3)}"
        symbols.append(("api_route", route, line, match.group(0)[:300]))

    return symbols, imports


def extract_symbols(path, content):
    suffix = path.suffix.casefold()

    if suffix == ".py":
        symbols, _ = _python_extract(path, content)
        return symbols

    if suffix in {".ts", ".tsx", ".js", ".jsx"}:
        symbols, _ = _typescript_extract(path, content)
        return symbols

    return []


def extract_imports(path, content):
    suffix = path.suffix.casefold()

    if suffix == ".py":
        _, imports = _python_extract(path, content)
        return imports

    if suffix in {".ts", ".tsx", ".js", ".jsx"}:
        _, imports = _typescript_extract(path, content)
        return imports

    return []


def make_chunks(content):
    lines = content.splitlines()
    if not lines:
        return []

    chunks = []
    start = 0

    while start < len(lines):
        end = min(start + CHUNK_LINES, len(lines))
        text = "\n".join(lines[start:end])

        if text.strip():
            chunks.append((start + 1, end, text))

        if end >= len(lines):
            break

        start = end - CHUNK_OVERLAP

    return chunks


def index_file(con, project, path):
    relative = path.relative_to(project).as_posix()

    try:
        raw = path.read_bytes()
        stat = path.stat()
        digest = hashlib.sha256(raw).hexdigest()
        content = raw.decode("utf-8-sig" if path.suffix.casefold() == ".py" else "utf-8", errors="replace")
    except OSError:
        return False

    old = con.execute(
        "SELECT sha256 FROM project_files WHERE path=?", (relative,)
    ).fetchone()

    if old and old["sha256"] == digest:
        con.execute("""
            UPDATE project_files SET size=?,mtime_ns=? WHERE path=?
        """, (stat.st_size, stat.st_mtime_ns, relative))
        return False

    chunks = make_chunks(content)
    symbols = extract_symbols(path, content)
    imports = extract_imports(path, content)

    # Replace a file's records only after reading and parsing succeeded.
    con.execute("DELETE FROM project_fts WHERE path=?", (relative,))
    con.execute("DELETE FROM project_chunks WHERE path=?", (relative,))
    con.execute("DELETE FROM project_symbols WHERE path=?", (relative,))
    con.execute("DELETE FROM project_imports WHERE path=?", (relative,))

    con.execute("""
        INSERT OR REPLACE INTO project_files
        (path,extension,size,mtime_ns,sha256,indexed_at)
        VALUES(?,?,?,?,?,?)
    """, (
        relative, path.suffix.casefold(), stat.st_size,
        stat.st_mtime_ns, digest, utcnow()
    ))

    for start, end, chunk in chunks:
        cursor = con.execute("""
            INSERT INTO project_chunks(path,start_line,end_line,content)
            VALUES(?,?,?,?)
        """, (relative, start, end, chunk))

        con.execute("""
            INSERT INTO project_fts(path,kind,line,content)
            VALUES(?,?,?,?)
        """, (relative, "chunk", str(start), chunk))

    for kind, name, line, signature in symbols:
        con.execute("""
            INSERT INTO project_symbols(path,kind,name,line,signature)
            VALUES(?,?,?,?,?)
        """, (relative, kind, name, line, signature))

        con.execute("""
            INSERT INTO project_fts(path,kind,line,content)
            VALUES(?,?,?,?)
        """, (
            relative, "symbol", str(line),
            " ".join(filter(None, [name, signature, kind]))
        ))

    con.executemany("""
        INSERT INTO project_imports(path,imported_module,line)
        VALUES(?,?,?)
    """, [
        (relative, module, line) for module, line in imports
    ])

    return True


def run_index(project, db_path, run_id):
    seen = indexed = skipped = 0

    try:
        project = Path(project).resolve()
        files, junctions, scan_errors = discover_files(project, db_path)
        seen = len(files)

        with connect(db_path) as con:
            for relative, target in junctions:
                con.execute("""
                    INSERT OR REPLACE INTO project_junctions
                    (path,target,recorded_at) VALUES(?,?,?)
                """, (relative, target, utcnow()))

            for path in files:
                try:
                    if index_file(con, project, path):
                        indexed += 1
                    else:
                        skipped += 1
                except Exception:
                    skipped += 1

            # Deliberately do not prune records missing from this scan.
            # A later verified cleanup operation can identify deleted files.

            status = "completed_with_warnings" if scan_errors else "completed"
            error = "; ".join(scan_errors[:10])[:2000]

            con.execute("""
                UPDATE index_runs
                SET finished_at=?,status=?,files_seen=?,
                    files_indexed=?,files_skipped=?,error=?
                WHERE id=?
            """, (
                utcnow(), status, seen, indexed, skipped, error, run_id
            ))

    except Exception as exc:
        with connect(db_path) as con:
            con.execute("""
                UPDATE index_runs
                SET finished_at=?,status='failed',
                    files_seen=?,files_indexed=?,files_skipped=?,error=?
                WHERE id=?
            """, (
                utcnow(), seen, indexed, skipped, str(exc)[:2000], run_id
            ))


def start_indexing(project, db_path):
    global _index_thread

    with _thread_lock:
        if _index_thread is not None and _index_thread.is_alive():
            return {"status": "already_running"}

        init_index_db(db_path)

        with connect(db_path) as con:
            row = con.execute("""
                SELECT status FROM index_runs ORDER BY id DESC LIMIT 1
            """).fetchone()

            if row and row["status"] == "running":
                return {"status": "previous_run_needs_recovery"}

            cursor = con.execute("""
                INSERT INTO index_runs(started_at,status)
                VALUES(?,'running')
            """, (utcnow(),))
            run_id = cursor.lastrowid

        _index_thread = threading.Thread(
            target=run_index,
            args=(str(project), str(db_path), run_id),
            daemon=True,
            name="JarvisProjectIndexer"
        )
        _index_thread.start()

        return {"status": "started", "run_id": run_id}


def get_index_status(db_path):
    init_index_db(db_path)

    with connect(db_path) as con:
        run = con.execute("""
            SELECT * FROM index_runs ORDER BY id DESC LIMIT 1
        """).fetchone()

        counts = {
            "files": con.execute(
                "SELECT COUNT(*) FROM project_files"
            ).fetchone()[0],
            "chunks": con.execute(
                "SELECT COUNT(*) FROM project_chunks"
            ).fetchone()[0],
            "symbols": con.execute(
                "SELECT COUNT(*) FROM project_symbols"
            ).fetchone()[0],
            "imports": con.execute(
                "SELECT COUNT(*) FROM project_imports"
            ).fetchone()[0],
            "junctions": con.execute(
                "SELECT COUNT(*) FROM project_junctions"
            ).fetchone()[0],
            "search_entries": con.execute(
                "SELECT COUNT(*) FROM project_fts"
            ).fetchone()[0]
        }

    return {
        "run": dict(run) if run else None,
        "counts": counts
    }


def _search_tokens(term):
    tokens = re.findall(r"[A-Za-z0-9]+", term.casefold())
    if not tokens:
        return ""
    return " AND ".join('"' + token.replace('"', '""') + '"' for token in tokens)


def _path_priority(path):
    low = path.casefold().replace("\\", "/")
    name = low.rsplit("/", 1)[-1]

    if name.startswith(("main_before_", "app_before_", "main_backup")):
        return 8
    if "/frontend_review/" in "/" + low:
        return 7
    if name.endswith((".bak", ".old")):
        return 9
    if low == "main.py":
        return 0
    if low.endswith("/frontend/src/app.tsx"):
        return 0
    if low.endswith("/frontend/src/api.ts"):
        return 1
    if low.endswith((".py", ".ts", ".tsx", ".js", ".jsx")):
        return 2
    if low.endswith((".md", ".txt")):
        return 4
    return 3


def search_index(db_path, term):
    term = term.strip()

    if len(term) < 2:
        return "Please provide at least 2 characters."

    init_index_db(db_path)
    query = _search_tokens(term)

    if not query:
        return "No searchable terms were found."

    with connect(db_path) as con:
        total = con.execute(
            "SELECT COUNT(*) FROM project_files"
        ).fetchone()[0]

        if total == 0:
            return "The project index is empty. Start indexing at /api/index/start."

        rows = con.execute("""
            SELECT path,kind,line,content,bm25(project_fts) AS score
            FROM project_fts
            WHERE project_fts MATCH ?
            ORDER BY score ASC
            LIMIT 300
        """, (query,)).fetchall()

    results = []
    seen = set()
    symbols = []

    for row in rows:
        path = row["path"]
        line_no = int(row["line"] or 1)

        if row["kind"] == "symbol":
            key = (path, line_no, row["content"])
            if key not in seen:
                seen.add(key)
                symbols.append((
                    _path_priority(path), row["score"], path,
                    line_no, row["content"]
                ))
            continue

        for offset, line in enumerate(row["content"].splitlines()):
            if not line.strip():
                continue

            # FTS5 establishes relevance; this second check avoids emitting
            # lines that contain none of the query's actual tokens.
            lower = line.casefold()
            if not any(token in lower for token in re.findall(
                r"[A-Za-z0-9]+", term.casefold()
            )):
                continue

            actual_line = line_no + offset
            key = (path, actual_line, line.strip())

            if key in seen:
                continue

            seen.add(key)
            results.append((
                _path_priority(path), row["score"], path,
                actual_line, line.strip()[:240]
            ))

    results.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    symbols.sort(key=lambda item: (item[0], item[1], item[2], item[3]))

    output = [
        f"{path}:{line}: {text}"
        for _, _, path, line, text in results[:40]
    ]

    if symbols:
        output.append("\nMatching code symbols:")
        output.extend(
            f"{path}:{line}: {text}"
            for _, _, path, line, text in symbols[:40]
        )

    return "\n".join(output) if output else "No matches found in the project index."
