from collections import defaultdict, deque
from pathlib import PurePosixPath

from app.dependency_intelligence import _load, impact_report


def _graph(db_path):
    files, edges, _, _, _, _ = _load(db_path)
    nodes = sorted(files)
    valid = set(nodes)

    clean_edges = [
        e for e in edges
        if e["source"] in valid and e["target"] in valid
    ]

    return nodes, clean_edges


def graph_report(db_path):
    nodes, edges = _graph(db_path)

    incoming = defaultdict(int)
    outgoing = defaultdict(int)

    for edge in edges:
        outgoing[edge["source"]] += 1
        incoming[edge["target"]] += 1

    node_data = [
        {
            "id": path,
            "incoming": incoming[path],
            "outgoing": outgoing[path],
            "total_connections": incoming[path] + outgoing[path]
        }
        for path in nodes
    ]

    return {
        "status": "ok",
        "version": 2,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": node_data,
        "edges": edges,
        "confidence": "confirmed_static_imports_only",
        "limitations": [
            "Dynamic imports and runtime plugin loading may be missed.",
            "Only active indexed files are included."
        ]
    }


def cycle_report(db_path):
    nodes, edges = _graph(db_path)

    adjacency = defaultdict(list)
    for edge in edges:
        adjacency[edge["source"]].append(edge["target"])

    # Tarjan strongly connected components algorithm.
    index = 0
    stack = []
    on_stack = set()
    indices = {}
    lowlink = {}
    components = []

    def visit(node):
        nonlocal index

        indices[node] = index
        lowlink[node] = index
        index += 1

        stack.append(node)
        on_stack.add(node)

        for target in sorted(adjacency[node]):
            if target not in indices:
                visit(target)
                lowlink[node] = min(lowlink[node], lowlink[target])
            elif target in on_stack:
                lowlink[node] = min(lowlink[node], indices[target])

        if lowlink[node] == indices[node]:
            component = []

            while stack:
                item = stack.pop()
                on_stack.remove(item)
                component.append(item)

                if item == node:
                    break

            if len(component) > 1:
                components.append(sorted(component))
            elif component and component[0] in adjacency[component[0]]:
                components.append(component)

    for node in nodes:
        if node not in indices:
            visit(node)

    components.sort(key=lambda c: (len(c), c))

    return {
        "status": "ok",
        "cycle_count": len(components),
        "cycles": components,
        "confidence": "confirmed_static_imports_only"
    }


def risk_report(db_path, path):
    impact = impact_report(db_path, path)

    if impact["status"] != "ok":
        return impact

    nodes, edges = _graph(db_path)

    incoming = sum(1 for e in edges if e["target"] == path)
    outgoing = sum(1 for e in edges if e["source"] == path)

    cycles = cycle_report(db_path)["cycles"]
    in_cycle = any(path in cycle for cycle in cycles)

    direct = len(impact["direct_dependents"])
    transitive = len(impact["transitive_dependents"])

    score = min(
        100,
        direct * 12 +
        transitive * 5 +
        incoming * 8 +
        outgoing * 3 +
        (25 if in_cycle else 0)
    )

    if score >= 70:
        level = "critical"
    elif score >= 45:
        level = "high"
    elif score >= 20:
        level = "medium"
    else:
        level = "low"

    return {
        "status": "ok",
        "path": path,
        "risk_score": score,
        "risk_level": level,
        "direct_dependents": direct,
        "transitive_dependents": transitive,
        "incoming_dependencies": incoming,
        "outgoing_dependencies": outgoing,
        "in_circular_dependency": in_cycle,
        "recommendation": (
            "Review all dependents and run regression tests before editing."
            if score >= 45
            else "Review affected files and run relevant regression tests."
        ),
        "limitations": [
            "Risk is a static-graph estimate, not a guarantee.",
            "Dynamic imports and runtime dependencies may be missed."
        ]
    }
