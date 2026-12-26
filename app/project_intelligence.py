from __future__ import annotations

from app.project_index import get_index_status
from app.dependency_intelligence import build_report
from app.dependency_graph import graph_report, cycle_report


def intelligence_report(db_path):
    """Combine existing project-index and dependency intelligence."""
    index = get_index_status(db_path)
    dependencies = build_report(db_path)
    graph = graph_report(db_path)
    cycles = cycle_report(db_path)

    counts = index.get("counts", {})
    files = int(counts.get("files", 0))
    chunks = int(counts.get("chunks", 0))
    symbols = int(counts.get("symbols", 0))
    imports = int(counts.get("imports", 0))

    ready = (
        files > 0
        and dependencies.get("status") == "ok"
        and graph.get("status") == "ok"
        and cycles.get("status") == "ok"
    )

    return {
        "status": "ready" if ready else "needs_attention",
        "version": 1,
        "summary": {
            "indexed_files": files,
            "code_chunks": chunks,
            "symbols": symbols,
            "import_records": imports,
            "dependency_edges": int(
                dependencies.get("confirmed_static_import_edges", 0)
            ),
            "dependency_cycles": int(cycles.get("cycle_count", 0)),
            "graph_nodes": int(graph.get("node_count", 0)),
        },
        "index": index,
        "dependencies": dependencies,
        "graph": graph,
        "cycles": cycles,
        "limitations": [
            "Dependency relationships are based on confirmed static imports.",
            "Dynamic imports and runtime plugin loading may be missed.",
            "Only active indexed project files are included.",
        ],
    }