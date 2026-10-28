"""Refresh Nucleaview's local IAEA LiveChart cache."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.iaea_importer import (
    DataImportError,
    default_database_path,
    read_metadata,
    refresh_livechart_database,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download all IAEA LiveChart ground-state nuclides into a local SQLite database."
    )
    parser.add_argument("--output", type=Path, help="Optional database output path.")
    args = parser.parse_args()
    target = args.output or default_database_path()
    try:
        path, count = refresh_livechart_database(target)
        metadata = read_metadata(path)
    except (DataImportError, OSError, ValueError) as exc:
        print(f"Database update failed: {exc}", file=sys.stderr)
        return 1

    print(f"Database ready: {path}")
    print(f"Nuclides imported: {count}")
    print(f"Source: {metadata.get('source_url', 'unknown')}")
    print(f"Extracted at (UTC): {metadata.get('downloaded_at_utc', 'unknown')}")
    print(f"SHA-256: {metadata.get('sha256', 'unknown')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
