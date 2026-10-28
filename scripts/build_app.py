"""Download current IAEA data and create native desktop packages."""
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
    if sys.platform not in {"win32", "darwin", "linux"}:
        raise SystemExit(f"Unsupported packaging platform: {sys.platform}")

    data_dir = ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    database = data_dir / "nuclides.sqlite3"

    print("Downloading the official IAEA LiveChart ground-state table...")
    path, count = refresh_livechart_database(database)
    print(f"Imported {count:,} nuclides into {path}")
    print("Bundling this SQLite database so end users can start offline.")

    separator = os.pathsep  # ';' on Windows, ':' on macOS/Linux
    data_argument = f"{database}{separator}data"

    # Windows gets a single self-contained executable. macOS keeps the
    # standard .app bundle layout; the CI workflow distributes it as a ZIP.
    if sys.platform == "win32":
        packaging_options = ["--onefile", "--windowed"]
    elif sys.platform == "darwin":
        packaging_options = [
            "--onedir",
            "--windowed",
            "--osx-bundle-identifier",
            "com.uppppdate.nucleaview",
        ]
    else:
        packaging_options = ["--onefile"]

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        "Nucleaview",
        "--paths",
        str(ROOT),
        "--add-data",
        data_argument,
        *packaging_options,
        str(ROOT / "main.py"),
    ]
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
