from __future__ import annotations

import sqlite3

from core.data_loader import load_nuclides, resolve_nuclide
from core.iaea_importer import import_csv_to_sqlite, parse_livechart_csv
from core.decay_logic import build_decay_tree


SAMPLE_CSV = """z,n,symbol,half_life,unit_hl,half_life_sec,decay_1,decay_1_%,decay_2,decay_2_%,decay_3,decay_3_%
1,0,H,STABLE,, ,S,100,,,,
2,2,He,STABLE,, ,S,100,,,,
3,4,Li,0.84,s,0.84,B-,100,,,,
4,5,Be,1.0,s,1.0,A,100,,,,
"""


def test_csv_parser_builds_names_and_coordinates():
    rows = parse_livechart_csv(SAMPLE_CSV)
    assert any(row["nuclide_name"] == "H-1" for row in rows)
    assert any(row["nuclide_name"] == "Li-7" for row in rows)


def test_database_import_and_loader_preserve_stability(tmp_path):
    database = tmp_path / "nuclides.sqlite3"
    count = import_csv_to_sqlite(SAMPLE_CSV, database)
    assert count == 4
    nuclides = load_nuclides(database)
    assert resolve_nuclide(nuclides, "h 1").stable is True
    assert resolve_nuclide(nuclides, "Li-7") is not None
    with sqlite3.connect(database) as connection:
        metadata = dict(connection.execute("SELECT key, value FROM metadata"))
    assert metadata["record_count"] == "4"
    assert len(metadata["sha256"]) == 64


def test_beta_first_mode_does_not_invent_a_missing_daughter(tmp_path):
    database = tmp_path / "nuclides.sqlite3"
    import_csv_to_sqlite(SAMPLE_CSV, database)
    nuclides = load_nuclides(database)
    graph = build_decay_tree(nuclides, "Li-7", "Beta")
    assert graph["format"] == "nucleaview-graph-v2"
    assert graph["root"] == "Li-7"
    assert graph["edges"] == []
    assert graph["nodes"][0]["status"] == "no_supported_decay_data"


def test_alpha_branch_resolves_daughter_from_z_n(tmp_path):
    alpha_csv = """z,n,symbol,half_life,unit_hl,half_life_sec,decay_1,decay_1_%,decay_2,decay_2_%,decay_3,decay_3_%
90,144,Th,24.1,d,2082240,B-,100,,,,
92,146,U,4.468e9,Y,1.409e17,A,100,,,,
"""
    database = tmp_path / "alpha.sqlite3"
    import_csv_to_sqlite(alpha_csv, database)
    nuclides = load_nuclides(database)
    graph = build_decay_tree(nuclides, "U-238", "Alpha")
    assert [node["name"] for node in graph["nodes"]] == ["U-238", "Th-234"]
    assert graph["edges"][0]["target"] == "Th-234"
    assert graph["edges"][0]["mode"] == "A"
    assert graph["edges"][0]["branching_pct"] == "100"


def test_beta_plus_first_mode_resolves_daughter_from_z_n(tmp_path):
    beta_plus_csv = """z,n,symbol,half_life,unit_hl,half_life_sec,decay_1,decay_1_%,decay_2,decay_2_%,decay_3,decay_3_%
2,5,He,stable,, ,S,100,,,,
3,4,Li,0.84,s,0.84,B+,100,,,,
"""
    database = tmp_path / "beta_plus.sqlite3"
    import_csv_to_sqlite(beta_plus_csv, database)
    nuclides = load_nuclides(database)
    graph = build_decay_tree(nuclides, "Li-7", "Beta+")
    assert len(graph["nodes"]) == 2
    assert graph["edges"][0]["target"] == "He-7"
    assert graph["edges"][0]["mode"] == "B+"
