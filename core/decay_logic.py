"""Bounded decay-tree construction from reported evaluated decay branches."""
from __future__ import annotations

from typing import Any

from core.data_loader import Nuclide, resolve_nuclide


def _mode_filter(value: str) -> set[str]:
    selected = value.strip().upper().replace("−", "-")
    if selected in {"A", "ALPHA"}:
        return {"A", "ALPHA"}
    if selected in {"B", "BETA", "BETA DECAY", "BETA (ALL MODES)", "ALL BETA MODES"}:
        return {
            "B-", "BETA-", "BETA_MINUS",
            "B+", "BETA+", "BETA_PLUS",
            "EC", "E.C.",
        }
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
    """Build the reported supported branches; beta includes B-, B+, and EC.

    Only the first transition is filtered by first_mode. Unknown daughters,
    unstable nuclides without supported modes, cycles, and limits get explicit
    statuses instead of being silently declared stable.
    """
    root = resolve_nuclide(nuclides, start)
    if root is None:
        raise ValueError(f"Nuclide '{start}' was not found in the local dataset.")
    selected_modes = {mode.replace("−", "-") for mode in _mode_filter(first_mode)}
    counter = 0

    def recurse(name: str, path: tuple[str, ...], depth: int) -> dict[str, Any]:
        nonlocal counter
        counter += 1
        node: dict[str, Any] = {
            "name": name,
            "children": [],
            "status": "unknown",
            "nuclide_info": {},
            "_id": counter,
        }
        nuclide = resolve_nuclide(nuclides, name)
        if nuclide is None:
            node["status"] = "daughter_not_in_dataset"
            return node

        node["nuclide_info"] = {
            "Z": nuclide.Z,
            "N": nuclide.N,
            "A": nuclide.A,
            "stable": nuclide.stable,
            "half_life": nuclide.half_life,
            "half_life_unit": nuclide.half_life_unit,
            "half_life_seconds": nuclide.half_life_seconds,
        }
        if nuclide.stable:
            node["status"] = "stable"
            return node
        if name in path:
            node["status"] = "cycle"
            return node
        if depth >= max_depth:
            node["status"] = "depth_limit"
            return node
        if counter >= max_nodes:
            node["status"] = "node_limit"
            return node

        transitions = nuclide.decays
        if depth == 0:
            transitions = [
                (mode, child)
                for mode, child in transitions
                if mode.strip().upper().replace("−", "-") in selected_modes
            ]
        for mode, child_name in transitions:
            if counter >= max_nodes:
                node["status"] = "node_limit"
                break
            child = recurse(child_name, path + (name,), depth + 1)
            child["mode"] = mode
            branch = next(
                (
                    item for item in nuclide.branches
                    if item.get("mode") == mode and item.get("daughter") == child_name
                ),
                None,
            )
            if branch is not None:
                child["branching_pct"] = branch.get("branching_pct", "")
            node["children"].append(child)

        if node["children"]:
            node["status"] = "branching" if len(node["children"]) > 1 else "decaying"
        else:
            node["status"] = "no_supported_decay_data"
        return node

    return recurse(root.name, (), 0)
