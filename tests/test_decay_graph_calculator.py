from core.data_loader import Nuclide
from core.decay_logic import build_decay_tree
from core.decay_calculator import calculate_decay_masses


def _nuclide(name, z, a, *, stable=False, half_life="", decays=(), branches=()):
    return Nuclide(
        name=name, Z=z, A=a, stable=stable, half_life=half_life,
        half_life_seconds=half_life, decays=list(decays), branches=list(branches),
    )


def test_shared_daughter_is_one_graph_node():
    nuclides = {
        "Po-218": _nuclide("Po-218", 84, 218,
            decays=[("A", "Pb-214"), ("B-", "At-218")],
            branches=[
                {"mode": "A", "daughter": "Pb-214", "branching_pct": "99"},
                {"mode": "B-", "daughter": "At-218", "branching_pct": "1"},
            ]),
        "Pb-214": _nuclide("Pb-214", 82, 214,
            decays=[("B-", "Bi-214")],
            branches=[{"mode": "B-", "daughter": "Bi-214", "branching_pct": "100"}]),
        "At-218": _nuclide("At-218", 85, 218,
            decays=[("A", "Bi-214"), ("B-", "Rn-218")],
            branches=[
                {"mode": "A", "daughter": "Bi-214", "branching_pct": "99"},
                {"mode": "B-", "daughter": "Rn-218", "branching_pct": "1"},
            ]),
        "Bi-214": _nuclide("Bi-214", 83, 214, stable=True),
        "Rn-218": _nuclide("Rn-218", 86, 218, stable=True),
    }
    graph = build_decay_tree(nuclides, "Po-218", "All decay modes")
    names = [node["name"] for node in graph["nodes"]]
    assert names.count("Bi-214") == 1
    bi_edges = [edge for edge in graph["edges"] if edge["target"] == "Bi-214"]
    assert {edge["source"] for edge in bi_edges} == {"Pb-214", "At-218"}
    assert any(edge["source"] == "At-218" and edge["target"] == "Rn-218" for edge in graph["edges"])


def test_bateman_calculation_for_single_decay_half_life():
    parent = _nuclide(
        "C-14", 6, 14, half_life="10",
        decays=[("B-", "N-14")],
        branches=[{"mode": "B-", "daughter": "N-14", "branching_pct": "100"}],
    )
    daughter = _nuclide("N-14", 7, 14, stable=True)
    result = calculate_decay_masses(
        {"C-14": parent, "N-14": daughter}, "C-14", 1.0, "g", 10.0, "s"
    )
    masses = {row["nuclide"]: row["mass_g"] for row in result["results"]}
    assert abs(masses["C-14"] - 0.5) < 1e-9
    assert abs(masses["N-14"] - 0.5) < 1e-9
    assert abs(result["tracked_mass_g"] - 1.0) < 1e-9


def test_calculator_rejects_missing_branching_percentage():
    parent = _nuclide(
        "C-14", 6, 14, half_life="10",
        decays=[("B-", "N-14")],
        branches=[{"mode": "B-", "daughter": "N-14", "branching_pct": ""}],
    )
    daughter = _nuclide("N-14", 7, 14, stable=True)
    try:
        calculate_decay_masses({"C-14": parent, "N-14": daughter}, "C-14", 1, "g", 10, "s")
    except ValueError as exc:
        assert "branching percentage" in str(exc)
    else:
        raise AssertionError("Missing branching percentages must not be guessed.")

def test_unreported_branch_fraction_is_not_renormalised():
    parent = _nuclide(
        "C-14", 6, 14, half_life="10",
        decays=[("B-", "N-14")],
        branches=[{"mode": "B-", "daughter": "N-14", "branching_pct": "90"}],
    )
    daughter = _nuclide("N-14", 7, 14, stable=True)
    result = calculate_decay_masses(
        {"C-14": parent, "N-14": daughter}, "C-14", 1.0, "g", 10.0, "s"
    )
    masses = {row["nuclide"]: row["mass_g"] for row in result["results"]}
    assert abs(masses["C-14"] - 0.5) < 1e-9
    assert abs(masses["N-14"] - 0.45) < 1e-9
    assert abs(result["untracked_mass_g"] - 0.05) < 1e-9



def test_small_branching_rounding_excess_is_normalised_and_reported():
    parent = _nuclide(
        "Pu-241", 94, 241, half_life="10",
        decays=[("B-", "Am-241"), ("A", "U-237")],
        branches=[
            {"mode": "B-", "daughter": "Am-241", "branching_pct": "100"},
            {"mode": "A", "daughter": "U-237", "branching_pct": "0.00245"},
        ],
    )
    americium = _nuclide("Am-241", 95, 241, stable=True)
    uranium = _nuclide("U-237", 92, 237, stable=True)
    result = calculate_decay_masses(
        {"Pu-241": parent, "Am-241": americium, "U-237": uranium},
        "Pu-241", 1.0, "g", 10.0, "s",
    )
    atoms = {row["nuclide"]: row["atoms"] for row in result["results"]}
    daughter_atoms = atoms["Am-241"] + atoms["U-237"]
    assert abs(atoms["Am-241"] / daughter_atoms - 100.0 / 100.00245) < 1e-10
    assert abs(atoms["U-237"] / daughter_atoms - 0.00245 / 100.00245) < 1e-10
    assert len(result["normalised_branching"]) == 1
    assert result["normalised_branching"][0]["nuclide"] == "Pu-241"
    assert abs(result["normalised_branching"][0]["reported_total_pct"] - 100.00245) < 1e-9


def test_large_branching_excess_is_rejected_as_bad_data():
    parent = _nuclide(
        "C-14", 6, 14, half_life="10",
        decays=[("B-", "N-14"), ("A", "C-10")],
        branches=[
            {"mode": "B-", "daughter": "N-14", "branching_pct": "100"},
            {"mode": "A", "daughter": "C-10", "branching_pct": "5"},
        ],
    )
    daughter_n = _nuclide("N-14", 7, 14, stable=True)
    daughter_c = _nuclide("C-10", 6, 10, stable=True)
    try:
        calculate_decay_masses(
            {"C-14": parent, "N-14": daughter_n, "C-10": daughter_c},
            "C-14", 1.0, "g", 10.0, "s",
        )
    except ValueError as exc:
        assert "too far above 100%" in str(exc)
    else:
        raise AssertionError("Large branching inconsistencies must not be normalized.")
