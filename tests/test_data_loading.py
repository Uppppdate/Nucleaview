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
    tree = build_decay_tree(nuclides, "Li-7", "Beta")
    assert tree["name"] == "Li-7"
    assert tree["children"] == []
    assert tree["status"] == "no_supported_decay_data"
