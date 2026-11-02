"""Continuous-time decay calculation on the reachable nuclide network.

The population vector is propagated with the matrix exponential of the coupled
Bateman equations. A final sink state records probability flowing into
unreported/unsupported branches without renormalising the evaluated branches.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np
from scipy.sparse import lil_matrix
from scipy.sparse.linalg import expm_multiply

ATOMIC_MASS_UNIT_G = 1.66053906660e-24
TIME_UNITS_SECONDS = {
    "s": 1.0, "sec": 1.0, "second": 1.0, "seconds": 1.0,
    "min": 60.0, "minute": 60.0, "minutes": 60.0,
    "h": 3600.0, "hr": 3600.0, "hour": 3600.0, "hours": 3600.0,
    "d": 86400.0, "day": 86400.0, "days": 86400.0,
    "y": 365.25 * 86400.0, "yr": 365.25 * 86400.0,
    "year": 365.25 * 86400.0, "years": 365.25 * 86400.0,
}


def _positive_float(value, description: str) -> float:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{description} must be a valid number.") from None
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{description} must be greater than zero.")
    return number


def _atomic_mass_u(nuclide) -> float:
    """LiveChart atomic_mass values are in micro-u; fall back to mass number A."""
    raw = getattr(nuclide, "raw", {}) or {}
    try:
        mass_u = float(raw.get("atomic_mass", "")) / 1_000_000.0
    except (TypeError, ValueError):
        mass_u = float(nuclide.A)
    if not math.isfinite(mass_u) or mass_u <= 0:
        mass_u = float(nuclide.A)
    return mass_u


def calculate_decay_masses(
    nuclides: dict,
    start: str,
    initial_mass: float,
    mass_unit: str,
    elapsed_time: float,
    time_unit: str,
) -> dict:
    """Return isotope masses at time t, using all reported supported branches.

    Every unstable nuclide reached must have a positive half-life and a numeric
    branching percentage for every supported daughter branch. Branching
    percentages below 100% are not renormalised: the missing fraction flows to
    an unreported-channel sink.
    """
    from core.data_loader import resolve_nuclide

    initial_mass = _positive_float(initial_mass, "Initial mass")
    try:
        elapsed_time = float(elapsed_time)
    except (TypeError, ValueError):
        raise ValueError("Elapsed time must be a valid number.") from None
    if not math.isfinite(elapsed_time) or elapsed_time < 0:
        raise ValueError("Elapsed time must be zero or greater.")

    mass_units = {"g": 1.0, "mg": 1e-3, "ug": 1e-6, "µg": 1e-6, "kg": 1e3}
    mass_key = mass_unit.strip().lower()
    if mass_key not in mass_units:
        raise ValueError("Mass unit must be kg, g, mg, or µg.")
    time_key = time_unit.strip().lower()
    if time_key not in TIME_UNITS_SECONDS:
        raise ValueError("Unsupported time unit. Use seconds, minutes, hours, days, or years.")

    root = resolve_nuclide(nuclides, start)
    if root is None:
        raise ValueError(f"Nuclide '{start}' was not found in the local dataset.")

    # Traverse the network once. Converging parent paths never duplicate a nuclide.
    ordered = []
    by_name = {}
    queue = deque([root])
    while queue:
        item = queue.popleft()
        if item.name in by_name:
            continue
        by_name[item.name] = item
        ordered.append(item)
        if not item.stable:
            for _mode, daughter_name in item.decays:
                daughter = resolve_nuclide(nuclides, daughter_name)
                if daughter is not None and daughter.name not in by_name:
                    queue.append(daughter)

    index = {item.name: i for i, item in enumerate(ordered)}
    count = len(ordered)
    sink_index = count
    generator = lil_matrix((count + 1, count + 1), dtype=float)
    normalised_branching = []

    for parent in ordered:
        j = index[parent.name]
        if parent.stable:
            continue
        try:
            half_life = float(parent.half_life_seconds)
        except (TypeError, ValueError):
            raise ValueError(
                f"Cannot calculate {parent.name}: its half-life in seconds is missing or unknown."
            ) from None
        if not math.isfinite(half_life) or half_life <= 0:
            raise ValueError(f"Cannot calculate {parent.name}: invalid half-life.")
        decay_constant = math.log(2.0) / half_life

        branches = [b for b in parent.branches if b.get("daughter") in index]
        if not branches:
            raise ValueError(
                f"Cannot calculate {parent.name}: no supported daughter branch is available."
            )
        probabilities = []
        for branch in branches:
            try:
                percentage = float(str(branch.get("branching_pct", "")).replace(",", "."))
            except (TypeError, ValueError):
                raise ValueError(
                    f"Cannot calculate {parent.name}: branching percentage for "
                    f"{branch.get('daughter', 'a daughter')} is missing."
                ) from None
            if not math.isfinite(percentage) or percentage < 0 or percentage > 100:
                raise ValueError(f"Invalid branching percentage for {parent.name}.")
            probabilities.append((branch, percentage / 100.0))
        probability_sum = sum(probability for _, probability in probabilities)
        # Evaluated source tables can round a dominant branch to exactly 100%
        # while still listing a very weak secondary branch (e.g. Pu-241 alpha).
        # A small excess is treated as rounding and the branches are scaled
        # proportionally. A larger excess is a data-quality problem, not rounding.
        MAX_ROUNDING_EXCESS = 1.01
        if probability_sum > MAX_ROUNDING_EXCESS:
            raise ValueError(
                f"Reported branching percentages for {parent.name} sum to "
                f"{probability_sum * 100:.6g}%, which is too far above 100% "
                "to correct safely. Update the local IAEA nuclide database."
            )
        if probability_sum > 1.0:
            reported_total_pct = probability_sum * 100.0
            normalised_branching.append({
                "nuclide": parent.name,
                "reported_total_pct": reported_total_pct,
            })
            probabilities = [(branch, probability / probability_sum) for branch, probability in probabilities]
            probability_sum = 1.0

        generator[j, j] = -decay_constant
        for branch, probability in probabilities:
            daughter_index = index[branch["daughter"]]
            generator[daughter_index, j] += decay_constant * probability

        # The sink state is measured in grams. Its derivative is the rate of
        # nuclei entering unreported channels multiplied by the parent mass.
        missing_probability = max(0.0, 1.0 - probability_sum)
        generator[sink_index, j] = (
            decay_constant * missing_probability
            * _atomic_mass_u(parent) * ATOMIC_MASS_UNIT_G
        )

    seconds = elapsed_time * TIME_UNITS_SECONDS[time_key]
    initial_grams = initial_mass * mass_units[mass_key]
    initial_atoms = initial_grams / (_atomic_mass_u(root) * ATOMIC_MASS_UNIT_G)
    initial_vector = np.zeros(count + 1, dtype=float)
    initial_vector[index[root.name]] = initial_atoms

    if seconds == 0:
        final_state = initial_vector
    else:
        final_state = expm_multiply(generator.tocsr() * seconds, initial_vector)

    results = []
    for item, atoms in zip(ordered, final_state[:count]):
        atoms = max(0.0, float(atoms))
        grams = atoms * _atomic_mass_u(item) * ATOMIC_MASS_UNIT_G
        results.append({
            "nuclide": item.name,
            "atoms": atoms,
            "mass_g": grams,
            "mass_mg": grams * 1000.0,
            "stable": item.stable,
            "half_life_seconds": item.half_life_seconds,
        })
    results.sort(key=lambda row: row["mass_g"], reverse=True)
    tracked_mass = sum(row["mass_g"] for row in results)
    return {
        "initial_nuclide": root.name,
        "initial_mass_g": initial_grams,
        "elapsed_seconds": seconds,
        "results": results,
        "tracked_mass_g": tracked_mass,
        "untracked_mass_g": max(0.0, float(final_state[sink_index])),
        "normalised_branching": normalised_branching,
        "mass_basis": "IAEA LiveChart atomic_mass in micro-u; mass number A fallback",
        "model": "coupled Bateman equations solved by sparse matrix exponential",
    }
