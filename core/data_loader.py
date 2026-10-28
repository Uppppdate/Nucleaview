"""Local access to the official IAEA LiveChart SQLite cache."""
from __future__ import annotations

import csv
import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.iaea_importer import bundled_database_path, default_database_path, refresh_livechart_database


@dataclass
class Nuclide:
    name: str
    Z: int
    A: int
    decays: list[tuple[str, str]] = field(default_factory=list)
    stable: bool = False
    half_life: str = ""
    half_life_unit: str = ""
    half_life_seconds: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    branches: list[dict[str, Any]] = field(default_factory=list)

    @property
    def N(self) -> int:
        return self.A - self.Z


def _normalise_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def resolve_nuclide(nuclides: dict[str, Nuclide], name: str) -> Nuclide | None:
    """Resolve common spellings, e.g. U-238, u238, or U 238."""
    cleaned = name.strip()
    if cleaned in nuclides:
        return nuclides[cleaned]
    wanted = _normalise_name(cleaned)
    for nuclide in nuclides.values():
        if _normalise_name(nuclide.name) == wanted:
            return nuclide
    return None


def _daughter_coordinates(z: int, n: int, mode: str) -> tuple[int, int] | None:
    """Return daughter (Z,N) only for straightforward ground-state transitions."""
    mode = mode.strip().upper().replace("−", "-")
    if mode in {"A", "ALPHA"}:
        return (z - 2, n - 2) if z >= 2 and n >= 2 else None
    if mode in {"B-", "BETA-", "BETA_MINUS"}:
        return (z + 1, n - 1) if n >= 1 else None
    if mode in {"B+", "BETA+", "BETA_PLUS", "EC", "E.C."}:
        return (z - 1, n + 1) if z >= 2 else None
    return None


def _load_sqlite(database_path: str | Path) -> dict[str, Nuclide]:
    path = Path(database_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Nuclide database does not exist: {path}")

    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT z, n, a, symbol, nuclide_name, half_life, unit_hl,
                   half_life_sec, stable, decay_1, decay_1_pct,
                   decay_2, decay_2_pct, decay_3, decay_3_pct, raw_json
            FROM ground_states ORDER BY z, n
            """
        ).fetchall()

    by_coordinates: dict[tuple[int, int], Nuclide] = {}
    for row in rows:
        raw = json.loads(row["raw_json"] or "{}")
        item = Nuclide(
            name=str(row["nuclide_name"]),
            Z=int(row["z"]),
            A=int(row["a"]),
            stable=bool(row["stable"]),
            half_life=str(row["half_life"] or ""),
            half_life_unit=str(row["unit_hl"] or ""),
            half_life_seconds=str(row["half_life_sec"] or ""),
            raw=raw,
        )
        by_coordinates[(item.Z, int(row["n"]))] = item

    for row in rows:
        parent = by_coordinates[(int(row["z"]), int(row["n"]))]
        if parent.stable:
            continue
        for index in (1, 2, 3):
            mode = str(row[f"decay_{index}"] or "").strip().upper()
            if not mode or mode == "S":
                continue
            coordinates = _daughter_coordinates(parent.Z, parent.N, mode)
            if coordinates is None:
                continue  # Unknown/unsupported daughter rules must not be guessed.
            daughter = by_coordinates.get(coordinates)
            if daughter is None:
                continue  # Do not invent a daughter absent from evaluated data.
            branch = {
                "mode": mode,
                "daughter": daughter.name,
                "branching_pct": str(row[f"decay_{index}_pct"] or "").strip(),
                "source_index": index,
            }
            parent.branches.append(branch)
            parent.decays.append((mode, daughter.name))

    return {item.name: item for item in by_coordinates.values()}


def _load_legacy_csv(file_path: str | Path) -> dict[str, Nuclide]:
    """Backward compatibility for the repository's former custom CSV layout."""
    nuclides: dict[str, Nuclide] = {}
    with open(file_path, newline="", encoding="utf-8-sig") as csvfile:
        for row in csv.DictReader(csvfile):
            name = row["Isotope"].strip()
            z, a = int(row["Z"]), int(row["A"])
            stable = row.get("Stable", "").strip().casefold() == "true"
            decays = []
            for pair in (row.get("DecayModes") or "").split(";"):
                if not pair.strip():
                    continue
                mode, child = pair.split(":", 1)
                decays.append((mode.strip(), child.strip()))
            nuclides[name] = Nuclide(name, z, a, decays, stable)
    return nuclides


def load_nuclides(file_path: str | Path | None = None) -> dict[str, Nuclide]:
    """Read a SQLite cache or old-format CSV; does not access the network."""
    if file_path is None:
        file_path = default_database_path()
        if not Path(file_path).is_file():
            bundled = bundled_database_path()
            if bundled:
                file_path = bundled
            else:
                raise FileNotFoundError(
                    "Nuclide cache is missing. Call ensure_database() to download it."
                )
    path = Path(file_path).expanduser()
    if path.suffix.casefold() in {".sqlite", ".sqlite3", ".db"}:
        return _load_sqlite(path)
    return _load_legacy_csv(path)


def ensure_database(*, force_refresh: bool = False) -> Path:
    """Use the local cache, packaged cache, or download the official data once."""
    cache = default_database_path()
    if cache.is_file() and not force_refresh:
        return cache
    if not cache.is_file() and not force_refresh:
        bundled = bundled_database_path()
        if bundled:
            return bundled
    path, _count = refresh_livechart_database(cache)
    return path
