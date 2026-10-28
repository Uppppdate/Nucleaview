# Nucleaview

Cross-platform desktop exploration of radioactive decay pathways. The GUI is built with PyQt5; the nuclide-data pipeline uses only the Python standard library.

## Nuclide source and offline cache

The app imports the official IAEA LiveChart of Nuclides API (ground_states group):
- API guide: https://www-nds.iaea.org/relnsd/vcharthtml/api_v0_guide.html
- All ground states: https://nds.iaea.org/relnsd/v1/data?fields=ground_states&nuclides=all

At first launch, Nucleaview downloads the CSV and stores the normalized records in a per-user SQLite database. Later starts use that cache without network access. The cache can be refreshed with Update Data in the app or:

    python scripts/update_nuclide_database.py

The data cache is deliberately not committed to Git: it is reproducible from the upstream service, and every import stores the source URL, UTC retrieval timestamp, record count, and SHA-256 hash. The import checks for a large enough response before replacing an existing database.

## Development in VS Code

Windows PowerShell:

    .\scripts\setup_dev.ps1

macOS/Linux:

    chmod +x scripts/setup_dev.sh
    ./scripts/setup_dev.sh

Then choose the repository .venv interpreter in VS Code and run:

    python main.py

Run tests with python -m pytest.

## Desktop distribution

End users should not need to install Python or pip packages: build a native package for each operating system. The GitHub Actions workflow .github/workflows/build.yml builds a Windows artifact on Windows and a macOS artifact on macOS when manually dispatched or when a v* tag is pushed. Native binaries are OS-specific; a Windows binary is not a macOS binary.

## Scientific scope

The LiveChart ground-state table exposes the three listed decay modes with branching percentages where evaluated. The current graph derives daughters only for straightforward ground-state alpha (A), beta-minus (B-), beta-plus (B+) and electron-capture (EC) transitions. It does not guess daughters for unsupported channels, and an unknown half-life is not classified as stable. Because this table reports up to three modes, the result must be described as the graph of reported supported branches rather than a guarantee that every physically possible branch has been included. For high-consequence scientific work, check the underlying evaluations and documentation.
