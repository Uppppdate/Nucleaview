"""Continuous-time radioactive decay calculation on the reported nuclide network.

Uses the matrix-exponential solution of the coupled Bateman equations. SciPy's
sparse expm_multiply avoids path-by-path double counting when branches rejoin.
"""
from __future__ import annotations

import math
from collections import deque

from scipy.sparse import lil_matrix
from scipy.sparse.linalg import expm_multiply

AVOGADRO = 6.02214076e23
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
    """IAEA LiveChart atomic_mass is reported in micro-u; fall back to A."""
    raw = getattr(nuclide, "raw", {}) or {}
    value = raw.get("atomic_mass", "")
    try:
        mass_u = float(value) / 1_000_000.0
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
    """Calculate nuclide masses after elapsed_time using all reported branches.

    Mass conversion uses A u per atom (mass-number approximation). Missing
    half-lives or branching percentages are rejected rather than guessed.
    Unreported branch remainder is treated as an untracked sink.
    """
    from core.data_loader import resolve_nuclide

    initial_mass = _positive_float(initial_mass, "Initial mass")
    elapsed_time = float(elapsed_time)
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

    # Collect each reachable nuclide exactly once; retain all evaluated branches.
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
    sink_index = count\n    generator = lil_matrix((count + 1, count + 1), dtype=float)
    decay_constants = {}

    for parent in ordered:
        j = index[parent.name]
        if parent.stable:
            decay_constants[parent.name] = 0.0
            continue
        try:
            half_life = float(parent.half_life_seconds)
        except (TypeError, ValueError):
            raise ValueError(
                f"Cannot calculate {parent.name}: its half-life in seconds is missing or unknown."
            ) from None
        if not math.isfinite(half_life) or half_life <= 0:
            raise ValueError(f"Cannot calculate {parent.name}: invalid half-life.")
        lam = math.log(2.0) / half_life
        decay_constants[parent.name] = lam

        branches = [b for b in parent.branches if b.get("daughter") in index]
        if not branches:
            raise ValueError(
                f"Cannot calculate {parent.name}: no supported daughter branch is available."
            )
        percentages = []
        for branch in branches:
            try:
                pct = float(str(branch.get("branching_pct", "")).replace(",", "."))
            except (TypeError, ValueError):
                raise ValueError(
                    f"Cannot calculate {parent.name}: branching percentage for "
                    f"{branch.get('daughter', 'a daughter')} is missing."
                ) from None
            if not math.isfinite(pct) or pct < 0 or pct > 100:
                raise ValueError(f"Invalid branching percentage for {parent.name}.")
            percentages.append((branch, pct / 100.0))
        if sum(p for _, p in percentages) > 1.000001:
            raise ValueError(f"Reported branching percentages exceed 100% for {parent.name}.")

        generator[j, j] = -lam
        for branch, probability in percentages:
            i = index[branch["daughter"]]
            generator[i, j] += lam * probability

    seconds = elapsed_time * TIME_UNITS_SECONDS[time_key]
    initial_grams = initial_mass * mass_units[mass_key]
    initial_atoms = initial_grams / (_atomic_mass_u(root) * ATOMIC_MASS_UNIT_G)
    initial_vector = [0.0] * (count + 1)
    initial_vector[index[root.name]] = initial_atoms

    if seconds == 0:
        final_atoms = initial_vector
    else:
        final_atoms = expm_multiply(generator.tocsr() * seconds, initial_vector)

    results = []
    for item, atoms in zip(ordered, final_atoms):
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
        "untracked_mass_g": max(0.0, initial_grams - tracked_mass),
        "model": "coupled Bateman equations; sparse matrix exponential; mass number A approximation",
    }
