# Nucleaview

Cross-platform desktop exploration of radioactive decay pathways. The GUI is built with PyQt5; the nuclide-data pipeline uses only the Python standard library.

## Nuclide source and offline cache

The app imports the official IAEA LiveChart of Nuclides API (ground_states group):
- API guide: https://www-nds.iaea.org/relnsd/vcharthtml/api_v0_guide.html
- All ground states: https://nds.iaea.org/relnsd/v1/data?fields=ground_states&nuclides=all

During development, the first launch downloads the CSV and stores the normalized records in a per-user SQLite database. Later starts use that cache without network access. The Update Data button refreshes it. Native desktop builds download the current dataset during packaging and bundle the SQLite database inside the app, so end users can launch and work offline without Python, pip, or a first-run dataset download. You can refresh your development cache with:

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

Run tests with python -m pytest. To create a native package locally (requires network access to retrieve the latest dataset and PyInstaller installed in the development environment), run python scripts/build_app.py.

## Interactive graph controls

The graph canvas has a right-hand Graph Settings panel:
- Link length controls horizontal spacing between decay generations.
- Link thickness controls the rendered edge width.
- Node size changes each nuclide circle and its centred label.
- Mouse wheel zooms around the pointer in gentle 5% steps; holding the left mouse button and dragging pans the graph.
- Hovering over a node opens a selectable information card. Move the pointer into the card to select text or click Copy information to place the complete card text on the clipboard.
- Decay mode and branching-percentage labels are hidden by default and appear above the corresponding link only while the pointer is over that link.
- Build animates the graph generation by generation: each connecting line grows from its parent, then the child node appears.
- Animation speed controls the reveal duration per generation (100–1500 ms).
- Save GIF exports the same reveal animation as a looping animated GIF. Frames are rendered at 1920×1280 with antialiasing and high-quality 256-colour palette quantization to preserve round nodes and readable labels.

Graph layout settings apply to the active session. Changing layout settings redraws the current graph and fits it to the viewport. GIF export uses the current graph layout and animation speed.

## Interactive nuclide chart

The Nuclide Chart button opens a map of every nuclide in the locally loaded IAEA LiveChart `ground_states` table. The map uses a light background, fine 5% zoom steps, and screen-sized proton/neutron axis labels that remain readable at the initial full-map view. Squares are positioned by neutron number N and proton number Z, colored by the first reported decay mode, and expose half-life and decay-branch details on selection. Use the search field to jump to an isotope, filter the map by decay category, or send a selected nuclide to the decay-tree builder.

This first chart covers the current ground-state table, not every excited or metastable nuclear level shown by the full IAEA LiveChart. Those levels require additional API queries and a broader data model. Data source: [IAEA LiveChart of Nuclides](https://nds.iaea.org/relnsd/vcharthtml/VChartHTML.html); Nucleaview is not endorsed by the IAEA.

## Desktop distribution and alpha releases

GitHub Actions builds native packages on Windows and macOS, runs the test suite on both systems, and bundles the current IAEA ground-state database so the app works offline immediately after installation.

- **Windows:** `Nucleaview.exe` is a single self-contained executable. It includes the Python runtime, app dependencies, and the nuclide database.
- **macOS:** `Nucleaview-macos.zip` contains `Nucleaview.app`, the standard macOS application bundle. Unzip it and move the app to Applications. macOS builds are currently unsigned and not notarized, so Gatekeeper may show a security warning on first launch.
- **Integrity:** alpha releases include `SHA256SUMS.txt` to verify the downloaded files.

Open a pull request into `dev` or `main` to run tests and native builds. Pushing a version tag such as `v0.1.0-alpha.1` runs the same checks and creates a GitHub prerelease containing the Windows executable, macOS app archive, and checksums. Platform packages are different binaries; the Windows executable will not run on macOS.

For a clean Git history, the built binaries are published as GitHub Release assets rather than committed into the source tree. They are still attached to this repository's release page for users to download.

## Scientific scope

The LiveChart ground-state table exposes the three listed decay modes with branching percentages where evaluated. The first-decay selector can independently choose alpha (A), beta-minus (B-), beta-plus (B+), or electron capture (EC); the compatibility option “Beta (all modes)” includes all beta-minus, beta-plus, and electron-capture branches. The current graph derives daughters only for straightforward ground-state alpha (A), beta-minus (B-), beta-plus (B+) and electron-capture (EC) transitions. It does not guess daughters for unsupported channels, and an unknown half-life is not classified as stable. Because this table reports up to three modes, the result must be described as the graph of reported supported branches rather than a guarantee that every physically possible branch has been included. For high-consequence scientific work, check the underlying evaluations and documentation.


## Merged decay networks

Decay pathways are represented as a directed graph rather than a path-by-path tree. Each ground-state nuclide is a single node; every reported decay branch is a separate directed edge with its own mode and branching percentage. If two parent nuclides feed the same daughter, their edges converge on the same daughter node. Select **All decay modes** to include the reported alpha, beta-minus, beta-plus, and electron-capture branches from the initial nuclide. The existing individual first-decay filters remain available.

## Decay mass calculator

Choose **Calculate Mass**, enter the initial nuclide, sample mass, and elapsed time. Mass units are kg, g, mg, and µg; time units are seconds, minutes, hours, days, and years (1 year = 365.25 days). The result table lists the calculated mass of every reachable nuclide after the specified interval.

The calculation solves the coupled Bateman decay equations for the entire reachable network using a sparse matrix exponential. In rate-matrix form, each radioactive parent loses nuclei at its decay constant, while each daughter receives the parent's decay rate multiplied by the evaluated branching probability. This treats feeding and merged paths simultaneously, so a daughter reached through two parents is counted once in the population balance. Stable nuclides have zero decay constant. The calculation uses IAEA LiveChart atomic masses (atomic_mass, converted from micro-u to u) where available; if a mass is unavailable it falls back to mass number A. The solver requires a usable half-life and branching percentage for every unstable nuclide it reaches. A reported branching remainder below 100% is routed to an explicit unreported-channel sink rather than being silently renormalized. If rounding makes the reported total slightly exceed 100% (up to 101%), the listed branches are scaled proportionally to 100% and the calculator displays the adjusted nuclide and original total. Larger excesses are rejected as inconsistent source data rather than guessed.

**Scientific scope and limitations:** the model assumes constant evaluated half-lives and branching fractions in a fixed environment. It does not model ionisation-dependent electron-capture changes, chemical or material effects, daughter excited/metastable levels and their isomeric transitions, unsupported decay channels, or uncertainty propagation. The local database currently contains IAEA LiveChart ground-state records and only the supported alpha, beta-minus, beta-plus, and electron-capture daughter mappings. Results are therefore a ground-state network estimate, not a substitute for a full evaluated decay-scheme calculation. For scientific or safety-critical work, verify the source evaluations and their uncertainties.

The calculator uses SciPy sparse matrix exponential (expm_multiply) to solve the coupled linear system. SciPy is installed automatically with the normal requirements.
