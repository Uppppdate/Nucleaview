"""Build a deduplicated directed graph of reported ground-state decay branches."""
from __future__ import annotations

from typing import Any

from core.data_loader import Nuclide, resolve_nuclide


def _mode_filter(value: str) -> set[str]:
    selected = value.strip().upper().replace("−", "-")
    if selected in {"ALL MODES", "ALL DECAY MODES", "ALL"}:
        return {"A", "ALPHA", "B-", "BETA-", "BETA_MINUS", "B+", "BETA+", "BETA_PLUS", "EC", "E.C."}
    if selected in {"A", "ALPHA"}:
        return {"A", "ALPHA"}
    if selected in {"B", "BETA", "BETA DECAY", "BETA (ALL MODES)", "ALL BETA MODES"}:
        return {"B-", "BETA-", "BETA_MINUS", "B+", "BETA+", "BETA_PLUS", "EC", "E.C."}
    if selected in {"B-", "BETA-", "BETA_MINUS", "BETA MINUS"}:
        return {"B-", "BETA-", "BETA_MINUS"}
    if selected in {"B+", "BETA+", "BETA_PLUS", "BETA PLUS"}:
        return {"B+", "BETA+", "BETA_PLUS"}
    if selected in {"EC", "E.C.", "ELECTRON CAPTURE"}:
        return {"EC", "E.C."}
    return {selected}


def build_decay_tree(
    nuclides: dict[str, Nuclide],
    start: str,
    first_mode: str,
    *,
    max_depth: int = 80,
    max_nodes: int = 5000,
) -> dict[str, Any]:
    """Return a graph document: one node per nuclide and one item per decay edge.

    The selected mode filters only the initial nuclide's transitions. Shared
    daughters are represented by one node and multiple incoming edges.
    """
    root = resolve_nuclide(nuclides, start)
    if root is None:
        raise ValueError(f"Nuclide '{start}' was not found in the local dataset.")

    selected_modes = {mode.replace("−", "-") for mode in _mode_filter(first_mode)}
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    expanded: set[str] = set()
    max_reached_depth = 0

    def visit(nuclide: Nuclide, depth: int, ancestry: tuple[str, ...]) -> None:
        nonlocal max_reached_depth
        max_reached_depth = max(max_reached_depth, depth)
        if nuclide.name not in nodes:
            if len(nodes) >= max_nodes:
                return
            nodes[nuclide.name] = {
                "id": nuclide.name,
                "name": nuclide.name,
                "status": "stable" if nuclide.stable else "unknown",
                "nuclide_info": {
                    "Z": nuclide.Z, "N": nuclide.N, "A": nuclide.A,
                    "stable": nuclide.stable, "half_life": nuclide.half_life,
                    "half_life_unit": nuclide.half_life_unit,
                    "half_life_seconds": nuclide.half_life_seconds,
                },
                "depth": depth,
            }
        else:
            nodes[nuclide.name]["depth"] = max(nodes[nuclide.name]["depth"], depth)

        if nuclide.stable:
            nodes[nuclide.name]["status"] = "stable"
            return
        if nuclide.name in ancestry:
            nodes[nuclide.name]["status"] = "cycle"
            return
        if depth >= max_depth:
            nodes[nuclide.name]["status"] = "depth_limit"
            return
        if nuclide.name in expanded:
            return
        expanded.add(nuclide.name)

        transitions = nuclide.decays
        if depth == 0:
            transitions = [
                pair for pair in transitions
                if pair[0].strip().upper().replace("−", "-") in selected_modes
            ]
        for mode, child_name in transitions:
            child_nuclide = resolve_nuclide(nuclides, child_name)
            if child_nuclide is None:
                continue
            branch = next(
                (item for item in nuclide.branches
                 if item.get("mode") == mode and item.get("daughter") == child_name),
                None,
            )
            edge = {
                "source": nuclide.name,
                "target": child_nuclide.name,
                "mode": mode,
                "branching_pct": branch.get("branching_pct", "") if branch else "",
            }
            # Do not add a back-edge if malformed source data form a cycle.
            if child_nuclide.name not in ancestry + (nuclide.name,) and edge not in edges:
                edges.append(edge)
            visit(child_nuclide, depth + 1, ancestry + (nuclide.name,))

    visit(root, 0, ())
    for node in nodes.values():
        if node["status"] == "unknown":
            outgoing = sum(edge["source"] == node["id"] for edge in edges)
            node["status"] = (
                "branching" if outgoing > 1 else "decaying"
            ) if outgoing else "no_supported_decay_data"

    return {
        "format": "nucleaview-graph-v2",
        "root": root.name,
        "nodes": list(nodes.values()),
        "edges": edges,
        "max_depth": max_reached_depth,
    }
