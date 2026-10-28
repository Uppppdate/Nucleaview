"""Download and cache evaluated nuclide ground-state data from the IAEA LiveChart API.

Only the Python standard library is used. The downloaded CSV is normalized into
a local SQLite database so the application can work offline after first sync.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SOURCE_URLS = (
    "https://nds.iaea.org/relnsd/v1/data?fields=ground_states&nuclides=all",
    "https://www-nds.iaea.org/relnsd/v1/data?fields=ground_states&nuclides=all",
)
USER_AGENT = "Livechart/1.0"
MIN_EXPECTED_NUCLIDES = 1000


class DataImportError(RuntimeError):
    """Raised when the upstream data cannot be downloaded or validated."""


def user_data_dir() -> Path:
    """Return a writable per-user application-data directory on each OS."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        return Path(base) / "Nucleaview" if base else Path.home() / "AppData/Local/Nucleaview"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Nucleaview"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "Nucleaview"


def default_database_path() -> Path:
    return user_data_dir() / "nuclides.sqlite3"


def bundled_database_path() -> Path | None:
    """Locate a database shipped by a PyInstaller build, if one is present."""
    roots = []
    if getattr(sys, "_MEIPASS", None):
        roots.append(Path(sys._MEIPASS))
    roots.append(Path(__file__).resolve().parents[1])
    for root in roots:
        candidate = root / "data" / "nuclides.sqlite3"
        if candidate.is_file():
            return candidate
    return None


def parse_livechart_csv(csv_text: str) -> list[dict[str, str]]:
    """Parse LiveChart CSV while preserving source values as strings."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise DataImportError("IAEA returned an empty CSV response.")

    fieldnames = [name.strip().lower() if name else "" for name in reader.fieldnames]
    if not {"z", "n", "symbol"}.issubset(set(fieldnames)):
        preview = csv_text[:160].replace("\n", " ")
        raise DataImportError(
            "The IAEA response does not look like ground_states CSV. "
            f"Received: {preview!r}"
        )

    rows: list[dict[str, str]] = []
    for source_row in reader:
        row = {
            (key.strip().lower() if key else ""): (value.strip() if value is not None else "")
            for key, value in source_row.items()
            if key is not None
        }
        try:
            z, n = int(row["z"]), int(row["n"])
        except (KeyError, ValueError):
            continue
        if z < 1 or n < 0 or not row.get("symbol"):
            continue
        symbol = row["symbol"].strip()
        symbol = symbol[:1].upper() + symbol[1:].lower()
        row["symbol"] = symbol
        row["z"], row["n"] = str(z), str(n)
        row["a"] = str(z + n)
        row["nuclide_name"] = f"{symbol}-{z + n}"
        rows.append(row)

    if not rows:
        raise DataImportError("No valid nuclide records were found in the IAEA CSV.")
    return rows


def download_livechart_csv(timeout: int = 60) -> tuple[str, str, str]:
    """Download all ground states. Returns (CSV text, source URL, SHA-256)."""
    errors: list[str] = []
    for url in SOURCE_URLS:
        request = Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/csv,text/plain,*/*"},
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = response.read()
            text = payload.decode("utf-8-sig")
            rows = parse_livechart_csv(text)
            if len(rows) < MIN_EXPECTED_NUCLIDES:
                raise DataImportError(
                    f"IAEA returned only {len(rows)} records; refusing to replace a full database."
                )
            return text, url, hashlib.sha256(payload).hexdigest()
        except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, DataImportError) as exc:
            errors.append(f"{url}: {exc}")
    raise DataImportError(
        "Could not download the IAEA LiveChart nuclide table. "
        "Check your internet connection, proxy, or firewall. Details: " + " | ".join(errors)
    )


def import_csv_to_sqlite(
    csv_text: str,
    database_path: str | Path,
    *,
    source_url: str = "local CSV import",
    sha256: str | None = None,
) -> int:
    """Create/replace an SQLite database from a LiveChart ground_states CSV.

    The new DB is assembled beside the target and atomically moved into place.
    A failed import therefore leaves an existing database untouched.
    """
    target = Path(database_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    rows = parse_livechart_csv(csv_text)
    if len(rows) < MIN_EXPECTED_NUCLIDES and source_url != "local CSV import":
        raise DataImportError(f"Refusing incomplete dataset with only {len(rows)} records.")

    digest = sha256 or hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
    temporary = target.with_name(target.name + ".tmp")
    if temporary.exists():
        temporary.unlink()

    schema = """
        CREATE TABLE ground_states (
            z INTEGER NOT NULL,
            n INTEGER NOT NULL,
            a INTEGER NOT NULL,
            symbol TEXT NOT NULL,
            nuclide_name TEXT NOT NULL,
            half_life TEXT NOT NULL DEFAULT '',
            unit_hl TEXT NOT NULL DEFAULT '',
            half_life_sec TEXT NOT NULL DEFAULT '',
            stable INTEGER NOT NULL DEFAULT 0,
            decay_1 TEXT NOT NULL DEFAULT '',
            decay_1_pct TEXT NOT NULL DEFAULT '',
            decay_2 TEXT NOT NULL DEFAULT '',
            decay_2_pct TEXT NOT NULL DEFAULT '',
            decay_3 TEXT NOT NULL DEFAULT '',
            decay_3_pct TEXT NOT NULL DEFAULT '',
            raw_json TEXT NOT NULL,
            PRIMARY KEY (z, n, symbol)
        );
        CREATE INDEX idx_ground_states_name ON ground_states(nuclide_name);
        CREATE INDEX idx_ground_states_za ON ground_states(z, a);
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """
    insert_sql = """
        INSERT OR REPLACE INTO ground_states (
            z, n, a, symbol, nuclide_name, half_life, unit_hl, half_life_sec, stable,
            decay_1, decay_1_pct, decay_2, decay_2_pct, decay_3, decay_3_pct, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    try:
        with sqlite3.connect(temporary) as connection:
            connection.executescript(schema)
            for row in rows:
                z, n, a = int(row["z"]), int(row["n"]), int(row["a"])
                half_life = row.get("half_life", "").strip()
                modes = [row.get(f"decay_{index}", "").strip().upper() for index in (1, 2, 3)]
                stable = int(half_life.upper() == "STABLE" or "S" in modes)
                values = (
                    z, n, a, row["symbol"], row["nuclide_name"],
                    half_life, row.get("unit_hl", ""), row.get("half_life_sec", ""),
                    stable,
                    modes[0], row.get("decay_1_%", row.get("decay_1_pct", "")),
                    modes[1], row.get("decay_2_%", row.get("decay_2_pct", "")),
                    modes[2], row.get("decay_3_%", row.get("decay_3_pct", "")),
                    json.dumps(row, ensure_ascii=False, sort_keys=True),
                )
                connection.execute(insert_sql, values)

            metadata = {
                "source": "IAEA LiveChart of Nuclides - ground_states",
                "source_url": source_url,
                "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
                "sha256": digest,
                "record_count": str(len(rows)),
                "schema_version": "1",
            }
            connection.executemany(
                "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                metadata.items(),
            )
            connection.commit()
        connection.close()
        temporary.replace(target)
    except Exception:
        if 'connection' in locals():
            connection.close()
        if temporary.exists():
            temporary.unlink()
        raise
    return len(rows)


def refresh_livechart_database(database_path: str | Path | None = None) -> tuple[Path, int]:
    """Download the latest source table and atomically replace the local cache."""
    target = Path(database_path) if database_path else default_database_path()
    csv_text, source_url, digest = download_livechart_csv()
    count = import_csv_to_sqlite(csv_text, target, source_url=source_url, sha256=digest)
    return target, count


def read_metadata(database_path: str | Path) -> dict[str, str]:
    with sqlite3.connect(database_path) as connection:
        return dict(connection.execute("SELECT key, value FROM metadata").fetchall())
