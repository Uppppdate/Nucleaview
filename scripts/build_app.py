"""Download current IAEA data and package it inside the native desktop build."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.iaea_importer import refresh_livechart_database


def main() -> int:
    data_dir = ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    database = data_dir / "nuclides.sqlite3"

    print("Downloading the official IAEA LiveChart ground-state table...")
    path, count = refresh_livechart_database(database)
    print(f"Imported {count:,} nuclides into {path}")
    print("Bundling this SQLite database so end users can start offline.")

    separator = os.pathsep  # ';' on Windows, ':' on macOS/Linux
    data_argument = f"{database}{separator}data"
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--name", "Nucleaview",
        "--paths", str(ROOT),
        "--add-data", data_argument,
        str(ROOT / "main.py"),
    ]
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
